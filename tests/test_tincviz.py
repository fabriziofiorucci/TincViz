import json
import os
import xml.etree.ElementTree as ET

import pytest

from tincviz import Network, load_config_dir, parse_dump, render_dot, render_html, render_mermaid, render_svg, render_text
from tincviz.cli import main
from tincviz.demo import demo_network
from tincviz.layout import compute_layout

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


def test_parse_dump_11():
    net = parse_dump(read("dump_1_1.txt"))
    assert set(net.nodes) == {"alpha", "beta", "gamma", "delta"}
    assert net.nodes["alpha"].local and net.nodes["alpha"].reachable
    assert net.nodes["beta"].reachable is True
    assert net.nodes["delta"].reachable is False and net.nodes["delta"].address is None
    assert net.nodes["beta"].address == "203.0.113.20" and net.nodes["beta"].port == 655
    assert net.nodes["beta"].rx_bytes == 10240 and net.nodes["beta"].tx_packets == 98
    assert net.nodes["gamma"].nexthop == "beta" and net.nodes["gamma"].distance == 2
    assert net.nodes["beta"].subnets == ["10.0.2.0/24", "fd00:2::/64"]
    assert not any("ff:ff" in s for n in net.nodes.values() for s in n.subnets)


def test_links_directions_and_weights():
    net = parse_dump(read("dump_1_1.txt"))
    assert len(net.links) == 3
    ab = net.links[("alpha", "beta")]
    assert ab.bidirectional and ab.weight == 12 and ab.style == "bidir"
    ag = net.links[("alpha", "gamma")]
    assert not ag.bidirectional and ag.style == "oneway" and ag.a_to_b
    assert net.stats()["oneway"] == 1


def test_parse_syslog_10_with_prefix():
    net = parse_dump(read("syslog_1_0.txt"))
    assert set(net.nodes) == {"gw", "site1", "site2"}
    assert net.nodes["gw"].local
    assert net.nodes["site2"].reachable is False
    assert net.links[("gw", "site1")].bidirectional
    assert net.nodes["site1"].subnets == ["192.168.1.0/24"]


def test_parse_ignores_connection_lines_and_junk():
    text = "alpha at 1.2.3.4 port 655 options 0 socket 5 status 0000\nnonsense line\n\n"
    assert parse_dump(text).nodes == {}


def test_config_dir():
    net = load_config_dir(os.path.join(FIX, "netdir"))
    assert net.name == "netdir" and net.mode == "router"
    assert set(net.nodes) == {"alpha", "beta", "gamma"}  # alpha-up script ignored
    assert net.nodes["alpha"].local and net.nodes["alpha"].port == 656
    assert net.nodes["beta"].port == 700 and net.nodes["beta"].tcponly
    assert net.nodes["beta"].key_types == ["rsa"]
    assert net.nodes["alpha"].key_types == ["ed25519"]
    assert net.nodes["gamma"].indirect
    assert net.nodes["beta"].state == "unknown"
    assert all(l.style == "configured" for l in net.links.values())
    assert set(net.links) == {("alpha", "beta"), ("alpha", "gamma")}


def test_json_roundtrip():
    net = parse_dump(read("dump_1_1.txt"))
    again = Network.from_dict(json.loads(json.dumps(net.to_dict())))
    assert again.to_dict() == net.to_dict()


def test_layout_deterministic_and_in_box():
    net = demo_network()
    box = (50, 60, 1150, 700)
    a = compute_layout(net, "spring", 3, box)
    assert a == compute_layout(net, "spring", 3, box)
    assert set(a) == set(net.nodes)
    for x, y in a.values():
        assert 49 <= x <= 1151 and 59 <= y <= 701
    assert len(compute_layout(net, "circular", 1, box)) == len(net.nodes)


def test_layout_edge_cases():
    assert compute_layout(Network()) == {}
    one = Network()
    one.node("solo")
    assert len(compute_layout(one)) == 1
    many = Network()
    for i in range(5):
        many.node(f"n{i}")  # no links at all
    assert len(compute_layout(many)) == 5


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_svg_is_valid_xml(theme):
    net = demo_network()
    svg = render_svg(net, theme=theme, weights=True)
    assert ET.fromstring(svg.encode("utf-8")).tag.endswith("svg")
    assert "var(--" not in svg  # standalone SVG must not depend on CSS variables
    assert svg.count('data-name="') == len(net.nodes)


def test_html_embeds_data_and_escapes():
    net = parse_dump(read("dump_1_1.txt"))
    net.nodes["alpha"].subnets.append("</script><b>x")
    page = render_html(net, title="<evil>")
    assert "&lt;evil&gt;" in page and "<evil>" not in page
    assert "</script><b>" not in page
    assert 'id="tv-data"' in page and "__SVG__" not in page and "__DATA__" not in page


def test_exporters():
    net = demo_network()
    assert render_dot(net).startswith('graph "acme-mesh"')
    mm = render_mermaid(net)
    assert mm.startswith("graph LR") and "-.->" in mm
    txt = render_text(net)
    assert "fra01 *" in txt and "one direction only" in txt


def test_cli_roundtrip(tmp_path, capsys):
    out = tmp_path / "net.html"
    assert main(["dump", os.path.join(FIX, "dump_1_1.txt"), "-o", str(out)]) == 0
    assert "tv-data" in out.read_text(encoding="utf-8")
    assert main(["config", os.path.join(FIX, "netdir"), "-f", "text", "-o", "-"]) == 0
    assert "alpha" in capsys.readouterr().out
    js = tmp_path / "net.json"
    assert main(["demo", "-o", str(js)]) == 0
    assert main(["json", str(js), "-o", str(tmp_path / "x.svg")]) == 0
    assert (tmp_path / "x.svg").read_text(encoding="utf-8").startswith("<?xml")


def test_cli_errors(tmp_path, capsys):
    empty = tmp_path / "empty.txt"
    empty.write_text("hello\n")
    assert main(["dump", str(empty), "-o", str(tmp_path / "o.html")]) == 1
    assert "no nodes" in capsys.readouterr().err
    assert main(["config", str(tmp_path / "missing")]) == 1
    assert main(["live", "--tinc", "definitely-not-a-binary", "-o", "-"]) == 1
