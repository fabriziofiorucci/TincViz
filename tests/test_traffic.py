import itertools
import json
import os
import re
import time

import pytest

from tincviz import Network, load_config_dir, render_html, render_svg
from tincviz.demo import demo_network
from tincviz.traffic import (compute_rates, fmt_bytes, fmt_rate, has_rates, node_traffic, resolve_mode,
                             scale_value)

from test_server import get  # noqa: F401  (helper)
from test_server import run_server  # noqa: F401  (fixture)

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def test_formatting():
    assert fmt_bytes(0) == "0 B" and fmt_bytes(1536) == "1.5 KiB" and fmt_bytes(5 * 1024**3) == "5.0 GiB"
    assert fmt_bytes(None) == "–"
    assert fmt_rate(125_000) == "1.0 Mbit/s"  # 125 kB/s = 1 Mbit/s
    assert fmt_rate(0) == "0 bit/s" and fmt_rate(1.25e9) == "10.0 Gbit/s"


def test_scale_value():
    assert scale_value(0, 100) == 0 and scale_value(100, 0) == 0
    assert scale_value(100, 100) == 1.0 and scale_value(25, 100) == 0.5  # sqrt
    assert scale_value(25, 100, "linear") == 0.25
    assert 0 < scale_value(10, 1000, "log") < 1 and scale_value(1000, 1000, "log") == 1.0
    assert scale_value(500, 100, "linear") == 1.0  # clamped


def test_modes_and_local_aggregate():
    net = demo_network()
    assert resolve_mode(net, "auto") == "total" and resolve_mode(net, "rate") == "total"
    assert resolve_mode(net, "off") is None and resolve_mode(net, None) is None
    vals = node_traffic(net, "total")
    others = [v for k, v in vals.items() if not net.nodes[k].local]
    assert vals["fra01"] == (sum(v[0] for v in others), sum(v[1] for v in others))
    assert resolve_mode(load_config_dir(os.path.join(FIX, "netdir")), "auto") is None  # no counters


def test_compute_rates_and_counter_reset():
    a, b = Network(), Network()
    for net, (rx, tx) in ((a, (1000, 5000)), (b, (3000, 4000))):  # tx went backwards: tincd restarted
        n = net.node("x")
        n.rx_bytes, n.tx_bytes = rx, tx
    compute_rates(a, b, 2.0)
    assert b.nodes["x"].rx_rate == 1000.0 and b.nodes["x"].tx_rate is None
    assert has_rates(b)


def test_svg_bars():
    net = demo_network()
    svg = render_svg(net)  # traffic=auto
    assert svg.count('class="tv-traffic"') == 17  # the unreachable node gets none
    assert "show-traffic" in svg and "Traffic bars: totals since tincd started, measured at fra01" in svg
    assert 'class="tv-traffic"' not in render_svg(net, traffic="off")
    # the busiest non-local node fills its bar; the local aggregate must not shrink everyone else
    widths = [float(w) for w in re.findall(r'class="tr-(?:in|out)"[^>]*width="([\d.]+)"', svg)]
    assert max(widths) == 64.0


def test_html_traffic_metadata():
    page = render_html(demo_network())
    data = json.loads(re.search(r'id="tv-data">(.*?)</script>', page, re.S).group(1))
    assert data["traffic"]["mode"] == "total" and data["traffic"]["available"] and data["traffic"]["local"] == "fra01"
    off = json.loads(re.search(r'id="tv-data">(.*?)</script>', render_html(demo_network(), traffic="off"), re.S).group(1))
    assert off["traffic"]["mode"] is None and off["traffic"]["requested"] == "off"


def counting_loader():
    step = itertools.count(1)

    def load():
        k = next(step)
        net = Network(name="t")
        net.node("hub").local = True
        net.node("hub").reachable = True
        for name, rate in (("a", 1000), ("b", 250)):
            n = net.node(name)
            n.reachable = True
            n.rx_bytes, n.tx_bytes = rate * k * 10, rate * k * 2
            net.add_edge("hub", name, 10)
            net.add_edge(name, "hub", 10)
        return net
    return load


def test_server_rates_history_and_metrics(run_server):
    srv, base = run_server(counting_loader(), cache=0.0, sample=0)
    for _ in range(3):
        time.sleep(0.25)
        get(base + "/api/network")
    code, _, body = get(base + "/api/traffic?node=a")
    d = json.loads(body)
    assert code == 200 and d["nodes"]["a"]["rx_rate"] > 0
    assert d["nodes"]["a"]["rx_rate"] > 3 * d["nodes"]["b"]["rx_rate"]  # rates scale with the counters
    assert len(d["history"]) >= 2 and len(d["history"][0]) == 3
    hub = json.loads(get(base + "/api/traffic?node=hub")[2])["history"]
    assert hub and hub[-1][1] > 0  # the local node's history is the aggregate
    assert get(base + "/api/traffic?node=nope")[0] == 404
    metrics = get(base + "/metrics")[2]
    assert 'tincviz_node_rx_bytes_total{node="a"}' in metrics
    assert 'tincviz_node_rx_bytes_per_second{node="a"}' in metrics
    assert 'tincviz_node_rx_bytes_total{node="hub"}' not in metrics  # local node has no counters
    page = get(base + "/")[2]
    assert '"traffic": "/api/traffic"' in page


def test_background_sampler_builds_history_without_viewers(run_server):
    srv, base = run_server(counting_loader(), cache=0.1, sample=0.5)  # sampler interval is floored at 0.5 s
    time.sleep(2.3)
    hist = srv.provider.history("a")
    assert hist is not None and len(hist) >= 3


def test_rates_survive_back_to_back_reloads(run_server):
    """With --cache 0 every request reloads; a reload right after another must not drop the rates."""
    srv, base = run_server(counting_loader(), cache=0.0, sample=0)
    time.sleep(0.3)
    get(base + "/api/network")          # establishes rates
    for _ in range(5):                  # immediate reloads (< MIN_WINDOW apart)
        d = json.loads(get(base + "/api/traffic")[2])
        assert d["nodes"]["a"]["rx_rate"] is not None and d["nodes"]["a"]["rx_rate"] > 0


def test_text_output_has_traffic_columns():
    from tincviz import render_text

    txt = render_text(demo_network())
    header = next(l for l in txt.splitlines() if l.startswith("NODE"))
    assert " IN " in header and " OUT " in header
    assert "its IN/OUT is the sum over all other nodes" in txt
    from tincviz import load_config_dir
    assert "OUT" not in render_text(load_config_dir(os.path.join(FIX, "netdir")))  # no counters, no columns
