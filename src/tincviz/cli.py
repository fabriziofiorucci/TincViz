"""Command line interface."""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from typing import Callable, List, Optional

from . import __version__
from .demo import demo_network
from .live import TincVizError, fetch_live
from .model import Network
from .parsers import load_config_dir, parse_dump
from .render import FORMATS, render_network

EXT = {".html": "html", ".htm": "html", ".svg": "svg", ".dot": "dot", ".gv": "dot",
       ".mmd": "mermaid", ".mermaid": "mermaid", ".json": "json", ".txt": "text"}
DEFAULT_EXT = {"html": "html", "svg": "svg", "dot": "dot", "mermaid": "mmd", "json": "json", "text": "txt"}


def _render_opts() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    g = p.add_argument_group("appearance")
    g.add_argument("--layout", choices=["spring", "circular"], default="spring", help="node layout (default: spring)")
    g.add_argument("--seed", type=int, default=1, help="layout seed - change it for a different arrangement")
    g.add_argument("--title", help="title shown in the picture (default: network name)")
    g.add_argument("--theme", choices=["dark", "light"], default="dark")
    g.add_argument("--hide-labels", action="store_true", help="hide node names and subnets")
    g.add_argument("--hide-subnets", action="store_true", help="hide subnets under node names")
    g.add_argument("--weights", action="store_true", help="show edge weights on links")
    g.add_argument("--traffic", choices=["auto", "total", "rate", "off"], default="auto",
                   help="per-node in/out traffic bars: totals since tincd start, live rates (serve mode), "
                        "or off. 'auto' (default) shows them when the data has traffic counters")
    g.add_argument("--traffic-scale", choices=["sqrt", "linear", "log"], default="sqrt",
                   help="how bar length maps to volume (default: sqrt)")
    return p


def _output_opts() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    g = p.add_argument_group("output")
    g.add_argument("-o", "--output", metavar="FILE", help="output file ('-' for stdout); default: <name>.html")
    g.add_argument("-f", "--format", choices=FORMATS, help="output format (default: inferred from -o, else html)")
    g.add_argument("--open", action="store_true", help="open the result in your default browser/viewer")
    return p


def _add_sources(sub, parents: List[argparse.ArgumentParser]) -> None:
    """Register the data-source commands (shared by the plain and `serve` forms)."""
    live = sub.add_parser("live", parents=parents, help="query a running tincd via `tinc dump` (tinc >= 1.1)",
                          description="Run `tinc dump nodes|edges|subnets` (locally or over SSH) and draw the result.")
    live.add_argument("-n", "--net", metavar="NETNAME", help="tinc network name (tinc -n NETNAME)")
    live.add_argument("-c", "--config-path", metavar="DIR", help="tinc config directory (tinc -c DIR)")
    live.add_argument("--tinc", default="tinc", metavar="BIN", help="tinc binary (default: tinc)")
    live.add_argument("--ssh", metavar="HOST", help="run tinc on a remote host, e.g. 'root@gw1' or 'gw1 -p 2222'")
    live.add_argument("--sudo", action="store_true", help="run tinc through sudo")
    live.add_argument("--timeout", type=float, default=20.0, help="seconds to wait per tinc command")

    cfg = sub.add_parser("config", parents=parents, help="read tinc config directories (tinc.conf + hosts/)",
                         description="Build the picture from config files. Pass several directories (one per "
                                     "node) to merge their ConnectTo lines into a fuller topology.")
    cfg.add_argument("dirs", nargs="+", metavar="DIR", help="e.g. /etc/tinc/mynet")
    cfg.add_argument("--name", help="network name for the title")

    dmp = sub.add_parser("dump", parents=parents, help="parse saved `tinc dump` output or tinc 1.0 syslog dumps",
                         description="Parse text files containing `tinc dump nodes/edges/subnets` output, or the "
                                     "lines tinc 1.0 writes to syslog after `kill -USR2`. Use '-' for stdin "
                                     "(not with `serve`). With `serve`, files are re-read on every refresh.")
    dmp.add_argument("files", nargs="+", metavar="FILE")
    dmp.add_argument("--name", help="network name for the title")

    js = sub.add_parser("json", parents=parents, help="render a network from tincviz JSON (see `-f json`)")
    js.add_argument("file", metavar="FILE")

    sub.add_parser("demo", parents=parents, help="render a built-in sample network")


def build_parser() -> argparse.ArgumentParser:
    render, output = _render_opts(), _output_opts()
    ap = argparse.ArgumentParser(prog="tincviz", description="Visualise the layout of a tinc VPN mesh.")
    ap.add_argument("--version", action="version", version=f"tincviz {__version__}")
    sub = ap.add_subparsers(dest="command", required=True, metavar="COMMAND")
    _add_sources(sub, [render, output])

    srv = sub.add_parser(
        "serve", parents=[render],
        help="run a web server that serves the live map",
        description="Run a web application that serves the live network map. Put the server options before "
                    "the data source:  tincviz serve --port 8080 live -n mynet --sudo",
        epilog="Endpoints: / (interactive map), /map.svg, /map.dot, /map.mmd, /map.txt, /api/network (JSON), "
               "/metrics (Prometheus), /healthz. Per-request overrides: ?theme=light&layout=circular&seed=3"
               "&weights=1&labels=0&subnets=0&title=...",
    )
    w = srv.add_argument_group("web server")
    w.add_argument("--host", default="127.0.0.1", help="address to bind (default: 127.0.0.1; use 0.0.0.0 for all)")
    w.add_argument("--port", type=int, default=8080, help="TCP port (default: 8080)")
    w.add_argument("--cache", type=float, default=5.0, metavar="SECONDS",
                   help="reuse tinc data for this long between reloads (default: 5)")
    w.add_argument("--refresh", type=int, default=10, metavar="SECONDS",
                   help="how often the browser checks for changes; 0 disables (default: 10)")
    w.add_argument("--auth", metavar="USER:PASS", default=os.environ.get("TINCVIZ_AUTH"),
                   help="require HTTP basic auth (default: $TINCVIZ_AUTH)")
    w.add_argument("--sample", type=float, default=5.0, metavar="SECONDS",
                   help="poll tinc in the background at this interval so traffic rates and history stay "
                        "current even with no viewers; 0 = only when someone loads the page (default: 5)")
    w.add_argument("--history", type=int, default=120, metavar="N",
                   help="traffic samples kept per node for sparklines (default: 120)")
    w.add_argument("--quiet", action="store_true", help="don't log requests")
    ssub = srv.add_subparsers(dest="source", required=True, metavar="SOURCE")
    _add_sources(ssub, [])
    return ap


def _read(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _make_loader(args) -> Callable[[], Network]:
    """Return a function that (re)loads the network from the chosen source."""
    source = args.source if args.command == "serve" else args.command

    if source == "live":
        return lambda: fetch_live(args.net, args.config_path, args.tinc, args.ssh, args.sudo, args.timeout)
    if source == "config":
        for d in args.dirs:
            if not os.path.isdir(d):
                raise TincVizError(f"not a directory: {d}")

        def load_config() -> Network:
            net: Optional[Network] = None
            for d in args.dirs:
                net = load_config_dir(d, net)
            assert net is not None
            if args.name:
                net.name = args.name
            return net
        return load_config
    if source == "dump":
        if args.command == "serve" and "-" in args.files:
            raise TincVizError("cannot serve from stdin; pass file paths so they can be re-read")

        def load_dump() -> Network:
            net = Network(name=args.name or "tinc", source="dump")
            for f in args.files:
                parse_dump(_read(f), net)
            if not net.nodes:
                raise TincVizError("no nodes or edges found in the input - is this `tinc dump` output?")
            return net
        return load_dump
    if source == "json":
        return lambda: Network.from_dict(json.loads(_read(args.file)))
    if source == "demo":
        if args.command == "serve":  # counters keep growing, so rates and sparklines move
            return lambda: demo_network(live=True)
        return demo_network
    raise TincVizError(f"unknown source {source}")


def _opts(args) -> dict:
    return dict(layout=args.layout, seed=args.seed, title=args.title, theme=args.theme,
                labels=not args.hide_labels, subnets=not args.hide_subnets, weights=args.weights,
                traffic=args.traffic, traffic_scale=args.traffic_scale)


def _serve(args) -> int:
    from .server import create_server

    if args.auth and ":" not in args.auth:
        raise TincVizError("--auth must look like USER:PASS")
    if not (0 <= args.port <= 65535):
        raise TincVizError("--port must be between 0 and 65535")
    srv = create_server(
        _make_loader(args), args.host, args.port,
        cache=args.cache, refresh=args.refresh, auth=args.auth, quiet=args.quiet, defaults=_opts(args),
        sample=args.sample, history=args.history,
    )
    host, port = srv.server_address[:2]
    shown = "localhost" if host in ("127.0.0.1", "::1") else host
    print(f"tincviz: serving on http://{shown}:{port}/  (Ctrl-C to stop)", file=sys.stderr)
    if host not in ("127.0.0.1", "::1", "localhost") and not args.auth:
        print("tincviz: warning: listening on a non-loopback address without --auth; "
              "the map exposes your VPN's addresses and subnets", file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\ntincviz: stopping", file=sys.stderr)
    finally:
        srv.server_close()
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "serve":
            return _serve(args)
        net = _make_loader(args)()
        out, fmt = args.output, args.format
        if not fmt:
            fmt = EXT.get(os.path.splitext(out)[1].lower(), "html") if out and out != "-" else "html"
        if not out:
            out = "-" if fmt == "text" else f"{net.name}.{DEFAULT_EXT[fmt]}"
        text = render_network(net, fmt, **_opts(args))
    except (TincVizError, OSError, ValueError) as exc:
        print(f"tincviz: error: {exc}", file=sys.stderr)
        return 1

    if out == "-":
        sys.stdout.write(text)
        return 0
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    st = net.stats()
    print(f"wrote {out}  ({st['nodes']} nodes, {st['links']} links)", file=sys.stderr)
    if args.open:
        webbrowser.open("file://" + os.path.abspath(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
