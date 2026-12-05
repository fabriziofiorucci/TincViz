import base64
import json
import os
import threading
import urllib.error
import urllib.request

import pytest

from tincviz.demo import demo_network
from tincviz.live import TincVizError
from tincviz.server import create_server

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def run_server():
    servers = []

    def start(loader=demo_network, **kw):
        kw.setdefault("quiet", True)
        srv = create_server(loader, "127.0.0.1", 0, **kw)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return srv, f"http://127.0.0.1:{srv.server_address[1]}"

    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.headers, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode("utf-8")


def test_endpoints(run_server):
    _, base = run_server()
    code, h, body = get(base + "/")
    assert code == 200 and "text/html" in h["Content-Type"] and 'id="tv-data"' in body
    assert '"live": {"api": "/api/network"' in body
    code, h, body = get(base + "/map.svg")
    assert code == 200 and h["Content-Type"].startswith("image/svg+xml") and body.startswith("<?xml")
    code, _, body = get(base + "/api/network")
    data = json.loads(body)
    assert code == 200 and len(data["nodes"]) == 18 and data["stale"] is False and data["generated"] > 0
    assert get(base + "/map.mmd")[2].startswith("graph LR")
    assert get(base + "/map.dot")[2].startswith("graph")
    assert "tincviz_nodes{state=\"up\"} 17" in get(base + "/metrics")[2]
    assert get(base + "/healthz")[2] == "ok\n"
    assert get(base + "/nope")[0] == 404


def test_query_overrides_and_no_refresh(run_server):
    _, base = run_server(refresh=0)
    body = get(base + "/?theme=light")[2]
    assert 'data-theme="light"' in body and '"live": null' in body
    assert "show-w" in get(base + "/map.svg?weights=1")[2]


def test_cache_and_stale(run_server):
    calls = {"n": 0}

    def loader():
        calls["n"] += 1
        if calls["n"] >= 2:
            raise TincVizError("tincd went away")
        return demo_network()

    _, base = run_server(loader, cache=0.3)
    get(base + "/api/network")
    get(base + "/api/network")
    assert calls["n"] == 1  # second hit served from the cache
    import time
    time.sleep(0.4)
    code, _, body = get(base + "/api/network")
    data = json.loads(body)
    assert code == 200 and data["stale"] is True and "tincd went away" in data["error"]
    assert len(data["nodes"]) == 18  # last good snapshot is still served
    assert "tincviz_stale 1" in get(base + "/metrics")[2]


def test_fail_fast_on_bad_source():
    def bad():
        raise TincVizError("no tinc here")

    with pytest.raises(TincVizError):
        create_server(bad, "127.0.0.1", 0)


def test_503_when_source_breaks_before_first_load(run_server):
    def bad():
        raise TincVizError("no tinc here")

    _, base = run_server(bad, preload=False)
    code, h, body = get(base + "/")
    assert code == 503 and "no tinc here" in body and h["Retry-After"] == "5"


def test_basic_auth(run_server):
    _, base = run_server(auth="ops:s3cret")
    assert get(base + "/healthz")[0] == 200  # health check stays open
    code, h, _ = get(base + "/")
    assert code == 401 and "Basic" in h["WWW-Authenticate"]
    good = "Basic " + base64.b64encode(b"ops:s3cret").decode()
    bad = "Basic " + base64.b64encode(b"ops:wrong").decode()
    assert get(base + "/", {"Authorization": good})[0] == 200
    assert get(base + "/api/network", {"Authorization": bad})[0] == 401


def test_json_endpoint_roundtrips_into_cli_loader(run_server, tmp_path):
    from tincviz.model import Network

    _, base = run_server()
    net = Network.from_dict(json.loads(get(base + "/api/network")[2]))
    assert len(net.nodes) == 18 and len(net.links) == 20
