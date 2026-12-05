"""A small HTTP server that serves the live VPN map (``tincviz serve``).

Standard library only. The network is (re)loaded on demand, cached for a few
seconds so many viewers don't hammer tincd, and rendered per request.
"""

from __future__ import annotations

import base64
import hmac
import json
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from .live import TincVizError
from .model import Network
from .render import FORMATS, render_network
from .traffic import MODES, SCALES, compute_rates, has_rates, node_traffic

# URL path -> (format, content type)
ROUTES = {
    "/": ("html", "text/html; charset=utf-8"),
    "/index.html": ("html", "text/html; charset=utf-8"),
    "/map.svg": ("svg", "image/svg+xml; charset=utf-8"),
    "/map.dot": ("dot", "text/plain; charset=utf-8"),
    "/map.mmd": ("mermaid", "text/plain; charset=utf-8"),
    "/map.txt": ("text", "text/plain; charset=utf-8"),
}
JSON_PATHS = ("/api/network", "/network.json")


class NetworkProvider:
    """Loads the network via ``loader`` and caches it for ``ttl`` seconds.

    * If a reload fails, the last good snapshot keeps being served (flagged as
      stale) so a transient tincd hiccup doesn't blank the dashboard.
    * Traffic rates are derived from the counter deltas between consecutive
      successful loads, and a short per-node history is kept for sparklines.
    """

    MIN_WINDOW = 0.2   # shortest interval a rate is computed over (seconds)
    MAX_GAP = 300.0    # don't derive a rate across a longer gap than this (seconds)

    def __init__(self, loader: Callable[[], Network], ttl: float = 5.0, history: int = 120):
        self._loader = loader
        self._ttl = ttl
        self._lock = threading.Lock()
        self._net: Optional[Network] = None
        self._fetched = 0.0
        self._good = 0.0
        self._error: Optional[str] = None
        self._version = 0
        self._render_cache: Dict[Tuple, str] = {}
        self._history_len = max(2, history)
        self._history: Dict[str, deque] = {}
        self._base: Optional[Tuple[Network, float]] = None  # snapshot that rates are measured against

    # -- loading ---------------------------------------------------------
    def _reload_locked(self) -> None:
        now = time.time()
        try:
            net = self._loader()
            t = time.time()
            fresh = False
            if self._base is None:
                self._base = (net, t)
            else:
                base_net, base_t = self._base
                dt = t - base_t
                if dt >= self.MIN_WINDOW:
                    if dt <= self.MAX_GAP:
                        compute_rates(base_net, net, dt)
                        fresh = True
                    self._base = (net, t)
                elif self._net is not None:
                    # Reloaded too soon after the baseline for a meaningful delta:
                    # keep the previous rates rather than losing them.
                    for name, n in net.nodes.items():
                        old = self._net.nodes.get(name)
                        if old is not None:
                            n.rx_rate, n.tx_rate = old.rx_rate, old.tx_rate
            self._net, self._good, self._error = net, t, None
            self._version += 1
            self._render_cache.clear()
            if fresh:
                self._record(net, t)
        except Exception as exc:  # keep serving the last good data
            if self._net is None:
                raise
            self._error = str(exc)
        finally:
            self._fetched = now  # also after failures, so we don't hammer tincd

    def _record(self, net: Network, t: float) -> None:
        if not has_rates(net):
            return
        for name, (rx, tx) in node_traffic(net, "rate").items():
            self._history.setdefault(name, deque(maxlen=self._history_len)).append((round(t, 2), rx, tx))

    def snapshot(self) -> Tuple[Network, float, Optional[str], int]:
        """Return (network, time of last good load, error-or-None, version)."""
        with self._lock:
            if self._net is None or time.time() - self._fetched >= self._ttl:
                self._reload_locked()
            assert self._net is not None
            return self._net, self._good, self._error, self._version

    def refresh(self) -> None:
        """Force a reload now (used by the background sampler). Never raises."""
        with self._lock:
            try:
                self._reload_locked()
            except Exception:
                pass

    def history(self, node: str) -> Optional[list]:
        with self._lock:
            h = self._history.get(node)
            return [list(p) for p in h] if h is not None else ([] if self._net and node in self._net.nodes else None)

    # -- rendering -------------------------------------------------------
    def render(self, fmt: str, opts: Dict[str, Any], live: Optional[Dict[str, Any]] = None) -> Tuple[str, float, Optional[str]]:
        net, good, err, version = self.snapshot()
        key = (version, fmt, tuple(sorted(opts.items())), tuple(sorted((live or {}).items())))
        with self._lock:
            cached = self._render_cache.get(key)
        if cached is None:
            cached = render_network(net, fmt, live=live, **opts)
            with self._lock:
                self._render_cache[key] = cached
        return cached, good, err


def _bool(v: str) -> bool:
    return v.strip().lower() in ("1", "true", "yes", "on")


def _query_opts(defaults: Dict[str, Any], query: Dict[str, list]) -> Dict[str, Any]:
    """Per-request overrides: ?theme=light&layout=circular&seed=3&weights=1&labels=0&subnets=0&title=X"""
    opts = dict(defaults)
    q = {k: v[-1] for k, v in query.items()}
    if q.get("theme") in ("dark", "light"):
        opts["theme"] = q["theme"]
    if q.get("layout") in ("spring", "circular"):
        opts["layout"] = q["layout"]
    if "seed" in q:
        try:
            opts["seed"] = int(q["seed"])
        except ValueError:
            pass
    if q.get("traffic") in MODES:
        opts["traffic"] = q["traffic"]
    if q.get("traffic_scale") in SCALES:
        opts["traffic_scale"] = q["traffic_scale"]
    for key in ("weights", "labels", "subnets"):
        if key in q:
            opts[key] = _bool(q[key])
    if "title" in q and q["title"]:
        opts["title"] = q["title"][:120]
    return opts


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def metrics_text(net: Network, good: float, stale: bool) -> str:
    st = net.stats()
    lines = [
        "# HELP tincviz_nodes Number of nodes by state.",
        "# TYPE tincviz_nodes gauge",
    ]
    for state in ("up", "down", "unknown"):
        lines.append(f'tincviz_nodes{{state="{state}"}} {st[state]}')
    lines += [
        "# HELP tincviz_links Number of links.",
        "# TYPE tincviz_links gauge",
        f"tincviz_links {st['links']}",
        "# HELP tincviz_oneway_links Links seen in one direction only.",
        "# TYPE tincviz_oneway_links gauge",
        f"tincviz_oneway_links {st['oneway']}",
        "# HELP tincviz_node_up 1 if the node is reachable, 0 if not (unknown nodes omitted).",
        "# TYPE tincviz_node_up gauge",
    ]
    for nd in net.sorted_nodes():
        if nd.reachable is not None:
            lines.append(f'tincviz_node_up{{node="{_esc(nd.name)}"}} {1 if nd.reachable else 0}')
    lines += [
        "# HELP tincviz_node_rx_bytes_total Bytes received from the node, as seen by the queried node (tincd counter).",
        "# TYPE tincviz_node_rx_bytes_total counter",
    ]
    for nd in net.sorted_nodes():
        if nd.rx_bytes is not None and not nd.local:
            lines.append(f'tincviz_node_rx_bytes_total{{node="{_esc(nd.name)}"}} {nd.rx_bytes}')
    lines += [
        "# HELP tincviz_node_tx_bytes_total Bytes sent to the node, as seen by the queried node (tincd counter).",
        "# TYPE tincviz_node_tx_bytes_total counter",
    ]
    for nd in net.sorted_nodes():
        if nd.tx_bytes is not None and not nd.local:
            lines.append(f'tincviz_node_tx_bytes_total{{node="{_esc(nd.name)}"}} {nd.tx_bytes}')
    if has_rates(net):
        lines += [
            "# HELP tincviz_node_rx_bytes_per_second Receive rate from the node over the last sampling interval.",
            "# TYPE tincviz_node_rx_bytes_per_second gauge",
        ]
        lines += [f'tincviz_node_rx_bytes_per_second{{node="{_esc(n.name)}"}} {n.rx_rate:.1f}'
                  for n in net.sorted_nodes() if n.rx_rate is not None and not n.local]
        lines += [
            "# HELP tincviz_node_tx_bytes_per_second Send rate to the node over the last sampling interval.",
            "# TYPE tincviz_node_tx_bytes_per_second gauge",
        ]
        lines += [f'tincviz_node_tx_bytes_per_second{{node="{_esc(n.name)}"}} {n.tx_rate:.1f}'
                  for n in net.sorted_nodes() if n.tx_rate is not None and not n.local]
    lines += [
        "# HELP tincviz_last_success_timestamp_seconds Unix time of the last successful data load.",
        "# TYPE tincviz_last_success_timestamp_seconds gauge",
        f"tincviz_last_success_timestamp_seconds {good:.0f}",
        "# HELP tincviz_stale 1 if the latest reload failed and old data is being served.",
        "# TYPE tincviz_stale gauge",
        f"tincviz_stale {1 if stale else 0}",
    ]
    return "\n".join(lines) + "\n"


def make_handler(provider: NetworkProvider, defaults: Dict[str, Any], refresh: int,
                 auth: Optional[str], quiet: bool, sample: float = 0.0):
    expected = None
    if auth:
        expected = "Basic " + base64.b64encode(auth.encode("utf-8")).decode("ascii")

    class Handler(BaseHTTPRequestHandler):
        server_version = "tincviz"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # noqa: A003
            if not quiet:
                sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        # -- helpers ----------------------------------------------------
        def _send(self, code: int, body: str, ctype: str, head: bool, extra: Optional[Dict[str, str]] = None):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if not head:
                self.wfile.write(data)

        def _authorised(self) -> bool:
            if expected is None:
                return True
            got = self.headers.get("Authorization", "")
            return hmac.compare_digest(got.encode("utf-8"), expected.encode("utf-8"))

        def _handle(self, head: bool):
            url = urlparse(self.path)
            path = url.path

            if path == "/healthz":  # no auth, never touches tinc
                return self._send(200, "ok\n", "text/plain; charset=utf-8", head)
            if not self._authorised():
                return self._send(401, "authentication required\n", "text/plain; charset=utf-8", head,
                                  {"WWW-Authenticate": 'Basic realm="tincviz", charset="UTF-8"'})

            opts = _query_opts(defaults, parse_qs(url.query))
            try:
                if path in JSON_PATHS:
                    net, good, err, _ = provider.snapshot()
                    payload = net.to_dict()
                    payload.update(generated=good, stale=err is not None, error=err)
                    return self._send(200, json.dumps(payload) + "\n", "application/json; charset=utf-8", head)
                if path == "/api/traffic":
                    net, good, err, _ = provider.snapshot()
                    q = parse_qs(url.query)
                    payload: Dict[str, Any] = {
                        "generated": good, "stale": err is not None, "error": err, "sample_seconds": sample,
                        "nodes": {
                            n.name: {"rx_bytes": n.rx_bytes, "tx_bytes": n.tx_bytes,
                                     "rx_rate": n.rx_rate, "tx_rate": n.tx_rate, "local": n.local}
                            for n in net.sorted_nodes()
                        },
                    }
                    if "node" in q:
                        hist = provider.history(q["node"][-1])
                        if hist is None:
                            return self._send(404, "unknown node\n", "text/plain; charset=utf-8", head)
                        payload["node"] = q["node"][-1]
                        payload["history"] = hist  # [[unix_time, rx_bytes_per_s, tx_bytes_per_s], ...]
                    return self._send(200, json.dumps(payload) + "\n", "application/json; charset=utf-8", head)
                if path == "/metrics":
                    net, good, err, _ = provider.snapshot()
                    return self._send(200, metrics_text(net, good, err is not None),
                                      "text/plain; version=0.0.4; charset=utf-8", head)
                if path in ROUTES:
                    fmt, ctype = ROUTES[path]
                    live = {"api": "/api/network", "traffic": "/api/traffic", "refresh": refresh} if fmt == "html" and refresh > 0 else None
                    body, _, _ = provider.render(fmt, opts, live)
                    return self._send(200, body, ctype, head)
            except (TincVizError, OSError, ValueError) as exc:
                msg = f"Could not load the tinc network: {exc}\n"
                return self._send(503, msg, "text/plain; charset=utf-8", head, {"Retry-After": "5"})
            except Exception as exc:  # never kill the server thread
                return self._send(500, f"internal error: {exc}\n", "text/plain; charset=utf-8", head)
            return self._send(404, "not found\n", "text/plain; charset=utf-8", head)

        def do_GET(self):  # noqa: N802
            self._handle(head=False)

        def do_HEAD(self):  # noqa: N802
            self._handle(head=True)

    return Handler


class TincVizServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that also owns the optional background sampler."""

    daemon_threads = True
    provider: NetworkProvider

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._stop = threading.Event()

    def start_sampler(self, interval: float) -> None:
        def loop():
            while not self._stop.wait(interval):
                self.provider.refresh()

        threading.Thread(target=loop, name="tincviz-sampler", daemon=True).start()

    def server_close(self):
        self._stop.set()
        super().server_close()


def create_server(
    loader: Callable[[], Network],
    host: str = "127.0.0.1",
    port: int = 8080,
    *,
    cache: float = 5.0,
    refresh: int = 10,
    auth: Optional[str] = None,
    quiet: bool = False,
    defaults: Optional[Dict[str, Any]] = None,
    preload: bool = True,
    sample: float = 0.0,
    history: int = 120,
) -> TincVizServer:
    """Build (but don't start) the web server. ``port=0`` picks a free port.

    ``sample`` > 0 polls tinc in the background at that interval, which keeps
    traffic rates and sparkline history current even when nobody is watching.
    """
    provider = NetworkProvider(loader, cache, history)
    if preload:
        provider.snapshot()  # fail fast on a bad source (permissions, missing tinc, ...)
    base = dict(layout="spring", seed=1, title=None, theme="dark", labels=True, subnets=True, weights=False,
                traffic="auto", traffic_scale="sqrt")
    base.update(defaults or {})
    handler = make_handler(provider, base, refresh, auth, quiet, sample)
    srv = TincVizServer((host, port), handler)
    srv.provider = provider
    if sample > 0:
        srv.start_sampler(max(0.5, sample))
    return srv
