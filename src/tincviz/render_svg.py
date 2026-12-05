"""SVG renderer. The same markup powers the static .svg and the interactive .html."""

from __future__ import annotations

import math
import re
from typing import List, Optional, Tuple
from xml.sax.saxutils import escape, quoteattr

from .layout import compute_layout
from .model import Link, Network, Node
from .traffic import fmt_value, node_traffic, resolve_mode, scale_value

CSS = """
.tv{--bg:#0b1220;--fg:#e5e9f0;--muted:#8b97ab;--up:#34d399;--down:#f87171;--unk:#7c8aa5;--local:#38bdf8;--link:#5b6b86;--warn:#fbbf24;--cfg:#a78bfa;--hl:#fde047;--halo:#0b1220;--in:#22d3ee;--out:#f472b6;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;touch-action:none;user-select:none;-webkit-user-select:none}
.tv.light{--bg:#f6f8fb;--fg:#111827;--muted:#5b6475;--up:#16a34a;--down:#dc2626;--unk:#64748b;--local:#0284c7;--link:#94a3b8;--warn:#d97706;--cfg:#7c3aed;--halo:#f6f8fb;--in:#0891b2;--out:#db2777}
.tv.responsive{background:var(--bg)}
.tv .tv-bg{fill:var(--bg)}
.tv .tv-title{fill:var(--fg);font-size:22px;font-weight:700}
.tv .tv-subtitle{fill:var(--muted);font-size:13px}
.tv .tv-link .vis{stroke:var(--link);fill:none;stroke-linecap:round;opacity:.85}
.tv .tv-link .hit{stroke:var(--link);stroke-opacity:0;stroke-width:12;fill:none}
.tv .tv-link.oneway .vis{stroke:var(--warn);stroke-dasharray:8 6}
.tv .tv-link.configured .vis{stroke:var(--cfg);stroke-dasharray:3 6}
.tv .tv-link.hl .vis{stroke:var(--hl);opacity:1}
.tv .tv-link.path .vis{stroke:var(--hl);stroke-width:5;stroke-dasharray:none;opacity:1}
.tv .tv-wlabel{display:none;fill:var(--muted);font-size:10px;text-anchor:middle}
.tv .tv-wlabel.halo{fill:var(--halo);stroke:var(--halo);stroke-width:3px}
.tv.show-w .tv-wlabel{display:block}
.tv .tv-node{cursor:grab}
.tv .tv-node .body{stroke:var(--halo);stroke-width:3}
.tv .tv-node.up .body{fill:var(--up)}
.tv .tv-node.down .body{fill:var(--down)}
.tv .tv-node.unknown .body{fill:var(--unk)}
.tv .tv-node .ring{fill:none;stroke:var(--local);stroke-width:2.5}
.tv .tv-node:hover .body{filter:brightness(1.15)}
.tv .tv-node.sel .body{stroke:var(--hl)}
.tv .tv-label,.tv .tv-sub{text-anchor:middle;pointer-events:none}
.tv .tv-label{fill:var(--fg);font-size:13px;font-weight:600}
.tv .tv-sub{fill:var(--muted);font-size:10.5px}
.tv .tv-label.halo,.tv .tv-sub.halo{fill:var(--halo);stroke:var(--halo);stroke-width:4px;stroke-linejoin:round}
.tv.hide-labels .tv-label,.tv.hide-labels .tv-sub,.tv.hide-sub .tv-sub,.tv.hide-labels .tv-tt{display:none}
.tv .tr-track{fill:var(--link);opacity:.3}
.tv .tr-in{fill:var(--in)}.tv .tr-out{fill:var(--out)}
.tv .tv-tt{fill:var(--muted);font-size:10px;text-anchor:middle;pointer-events:none}
.tv .tv-tt.halo{fill:var(--halo);stroke:var(--halo);stroke-width:4px;stroke-linejoin:round}
.tv:not(.show-traffic) .tv-traffic{display:none}
.tv .lg-in{fill:var(--in)}.tv .lg-out{fill:var(--out)}
.tv.has-hl .tv-node:not(.hl),.tv.has-hl .tv-link:not(.hl){opacity:.18}
.tv .dim{opacity:.12}
.tv .tv-legend text{fill:var(--muted);font-size:12px}
.tv .lg-up{fill:var(--up)}.tv .lg-down{fill:var(--down)}.tv .lg-unknown{fill:var(--unk)}
.tv .lg-local{fill:none;stroke:var(--local);stroke-width:2.5}
.tv .lgl{stroke:var(--link);stroke-width:2.5;stroke-linecap:round}
.tv .lgl.oneway{stroke:var(--warn);stroke-dasharray:6 4}
.tv .lgl.configured{stroke:var(--cfg);stroke-dasharray:2 5}
"""

PALETTES = {
    "dark": {"bg": "#0b1220", "fg": "#e5e9f0", "muted": "#8b97ab", "up": "#34d399", "down": "#f87171",
             "unk": "#7c8aa5", "local": "#38bdf8", "link": "#5b6b86", "warn": "#fbbf24", "cfg": "#a78bfa",
             "hl": "#fde047", "halo": "#0b1220", "in": "#22d3ee", "out": "#f472b6"},
    "light": {"bg": "#f6f8fb", "fg": "#111827", "muted": "#5b6475", "up": "#16a34a", "down": "#dc2626",
              "unk": "#64748b", "local": "#0284c7", "link": "#94a3b8", "warn": "#d97706", "cfg": "#7c3aed",
              "hl": "#fde047", "halo": "#f6f8fb", "in": "#0891b2", "out": "#db2777"},
}


def _static_css(theme: str) -> str:
    """CSS with variables resolved to literals, so the .svg renders in any viewer
    (browsers, Inkscape, librsvg, cairosvg, GitHub) - not just CSS-variable-aware ones."""
    pal = PALETTES.get(theme, PALETTES["dark"])
    return re.sub(r"var\(--(\w+)\)", lambda m: pal[m.group(1)], CSS)


LEGEND_LABELS = {
    "up": "reachable",
    "down": "unreachable",
    "unknown": "state unknown",
    "local": "local node",
    "bidir": "link (both directions)",
    "oneway": "one direction only",
    "configured": "configured ConnectTo",
    "in": "received ↓",
    "out": "sent ↑",
}


def legend_items(net: Network, traffic: bool = False) -> List[Tuple[str, str]]:
    """(kind, key) pairs for the legend entries that apply to this network."""
    items: List[Tuple[str, str]] = []
    states = {n.state for n in net.nodes.values()}
    for s in ("up", "down", "unknown"):
        if s in states:
            items.append(("node", s))
    if any(n.local for n in net.nodes.values()):
        items.append(("node", "local"))
    styles = {l.style for l in net.links.values()}
    for s in ("bidir", "oneway", "configured"):
        if s in styles:
            items.append(("link", s))
    if traffic:
        items += [("traffic", "in"), ("traffic", "out")]
    return items


def canvas_size(n: int, traffic: bool = False) -> Tuple[int, int]:
    # traffic bars make every node taller, so give the layout more room
    area = max(1200 * 800, n * 9000) * (1.35 if traffic else 1.0)
    w = math.sqrt(area * 1.5)
    return int(w), int(w / 1.5)


def node_tooltip(nd: Node, net: Network) -> str:
    lines = [nd.name + (" (local node)" if nd.local else "")]
    lines.append({"up": "reachable", "down": "unreachable", "unknown": "state unknown"}[nd.state])
    if nd.address:
        lines.append(f"address: {nd.address}" + (f":{nd.port}" if nd.port else ""))
    if nd.subnets:
        lines.append("subnets: " + ", ".join(nd.subnets))
    if nd.nexthop and not nd.local:
        lines.append(f"next hop: {nd.nexthop}")
    if nd.rx_bytes is not None or nd.tx_bytes is not None:
        lines.append(f"received: {fmt_value(nd.rx_bytes or 0, 'total')} · sent: {fmt_value(nd.tx_bytes or 0, 'total')}")
    lines.append(f"links: {net.degree(nd.name)}")
    return "\n".join(lines)


def link_tooltip(l: Link) -> str:
    w = f" · weight {l.weight}" if l.weight is not None else ""
    if l.style == "bidir":
        return f"{l.a} ⇄ {l.b}{w}"
    src, dst = (l.a, l.b) if l.a_to_b else (l.b, l.a)
    if l.style == "configured":
        return f"{src} ConnectTo {dst}{w}"
    return f"{src} → {dst} only (no return edge){w}"


def _halo_text(cls: str, x: Optional[float], y: float, content: str) -> str:
    """Text with a background-coloured halo drawn as a duplicate underneath
    (``paint-order`` is not supported by every SVG renderer)."""
    xa = f' x="{x:.1f}"' if x is not None else ""
    c = escape(content)
    return f'<text class="{cls} halo"{xa} y="{y:.1f}">{c}</text><text class="{cls}"{xa} y="{y:.1f}">{c}</text>'


BAR_W = 64.0


def _traffic_group(rx: float, tx: float, vmax: float, kind: str, mode: str, r: float) -> str:
    """Two thin bars (received / sent) plus a one-line value label under a node."""
    x0 = -BAR_W / 2
    parts = ['<g class="tv-traffic">']
    for i, (cls, v) in enumerate((("tr-in", rx), ("tr-out", tx))):
        y = r + 38 + i * 8
        w = BAR_W * scale_value(v, vmax, kind)
        if v > 0:
            w = max(w, 1.5)
        parts.append(f'<rect class="tr-track" x="{x0:.1f}" y="{y:.1f}" width="{BAR_W:.1f}" height="4" rx="2"/>')
        if w > 0:
            parts.append(f'<rect class="{cls}" x="{x0:.1f}" y="{y:.1f}" width="{w:.1f}" height="4" rx="2"/>')
    parts.append(_halo_text("tv-tt", None, r + 63, f"↓ {fmt_value(rx, mode)}  ↑ {fmt_value(tx, mode)}"))
    parts.append("</g>")
    return "".join(parts)


def render_svg(
    net: Network,
    *,
    layout: str = "spring",
    seed: int = 1,
    title: Optional[str] = None,
    theme: str = "dark",
    labels: bool = True,
    subnets: bool = True,
    weights: bool = False,
    standalone: bool = True,
    traffic: Optional[str] = "auto",
    traffic_scale: str = "sqrt",
) -> str:
    """Render ``net`` to SVG.

    ``standalone=True`` yields a self-contained image (background, title and
    legend baked in, no CSS variables). ``standalone=False`` yields a bare
    responsive ``<svg>`` for embedding in the interactive HTML page.

    ``traffic`` is ``auto``/``total``/``rate``/``off``. Traffic bars are drawn
    here only for standalone images; the interactive page draws its own so it can
    switch metrics and update live.
    """
    title = title or net.name
    n = len(net.nodes)
    tmode = resolve_mode(net, traffic) if standalone else None
    W, H = canvas_size(n, bool(tmode))
    top = 100 if tmode else (90 if standalone else 60)
    bottom = 125 if tmode else (90 if standalone else 60)
    side = 90
    pos = compute_layout(net, layout, seed, (side, top, W - side, H - bottom))

    tvals = node_traffic(net, tmode) if tmode else {}
    # The local node shows the sum over all others, so it must not set the scale.
    tmax = max([v for k, pair in tvals.items() if not net.nodes[k].local for v in pair] or [0.0])

    wvals = [l.weight for l in net.links.values() if l.weight]
    wmin = max(min(wvals), 1) if wvals else None

    classes = ["tv"]
    if theme == "light":
        classes.append("light")
    if not standalone:
        classes.append("responsive")
    if not labels:
        classes.append("hide-labels")
    if not subnets:
        classes.append("hide-sub")
    if weights:
        classes.append("show-w")
    if tmode:
        classes.append("show-traffic")
    size = f'width="{W}" height="{H}"' if standalone else 'width="100%" height="100%"'

    out: List[str] = []
    if standalone:
        out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" class="{" ".join(classes)}" '
        f'viewBox="0 0 {W} {H}" {size} role="img" '
        f'aria-label={quoteattr("tinc network " + title)} preserveAspectRatio="xMidYMid meet">'
    )
    out.append(f"<style>{_static_css(theme) if standalone else CSS}</style>")
    if standalone:
        out.append(f'<rect class="tv-bg" width="{W}" height="{H}" rx="14"/>')
        st = net.stats()
        out.append(f'<text class="tv-title" x="32" y="44">{escape(title)}</text>')
        sub = f'{st["nodes"]} nodes · {st["links"]} links'
        if st["down"]:
            sub += f' · {st["down"]} unreachable'
        if st["oneway"]:
            sub += f' · {st["oneway"]} one-directional'
        out.append(f'<text class="tv-subtitle" x="32" y="66">{escape(sub)}</text>')
        if tmode:
            what = "current rate" if tmode == "rate" else "totals since tincd started"
            local = net.local_node
            via = f", measured at {local.name}" if local else ""
            out.append(
                f'<text class="tv-subtitle" x="32" y="84">{escape(f"Traffic bars: {what}{via} · bar length ~ {traffic_scale} of volume")}</text>'
            )

    out.append('<g class="tv-links">')
    for l in net.sorted_links():
        (x1, y1), (x2, y2) = pos[l.a], pos[l.b]
        sw = 2.0 if (l.weight is None or wmin is None) else 1.4 + 2.6 * min(1.0, wmin / max(l.weight, 1))
        usable = 1 if l.style in ("bidir", "configured") else 0
        coords = f'x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"'
        wl = _halo_text("tv-wlabel", (x1 + x2) / 2, (y1 + y2) / 2 - 4, str(l.weight)) if l.weight is not None else ""
        out.append(
            f'<g class="tv-link {l.style}" data-a={quoteattr(l.a)} data-b={quoteattr(l.b)} '
            f'data-w="{l.weight if l.weight is not None else ""}" data-usable="{usable}">'
            f"<title>{escape(link_tooltip(l))}</title>"
            f'<line class="hit" {coords}/>'
            f'<line class="vis" {coords} stroke-width="{sw:.1f}"/>'
            f"{wl}</g>"
        )
    out.append("</g>")

    out.append('<g class="tv-nodes">')
    for nd in net.sorted_nodes():
        x, y = pos[nd.name]
        r = min(30.0, 13 + 3 * math.sqrt(net.degree(nd.name)))
        cls = f"tv-node {nd.state}" + (" local" if nd.local else "")
        sub = ""
        if nd.subnets:
            sub = nd.subnets[0] + (f" +{len(nd.subnets) - 1}" if len(nd.subnets) > 1 else "")
        ring = f'<circle class="ring" r="{r + 6:.1f}"/>' if nd.local else ""
        out.append(
            f'<g class="{cls}" data-name={quoteattr(nd.name)} data-x="{x:.1f}" data-y="{y:.1f}" '
            f'transform="translate({x:.1f},{y:.1f})">'
            f"<title>{escape(node_tooltip(nd, net))}</title>"
            f'{ring}<circle class="body" r="{r:.1f}"/>'
            + _halo_text("tv-label", None, r + 17, nd.name)
            + (_halo_text("tv-sub", None, r + 31, sub) if sub else "")
            + (_traffic_group(*tvals[nd.name], tmax, traffic_scale, tmode, r) if tmode and nd.state != "down" else "")
            + "</g>"
        )
    out.append("</g>")

    if standalone:
        out.append(_legend(net, 32, H - 30, bool(tmode)))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _legend(net: Network, x: float, y: float, traffic: bool = False) -> str:
    parts = [f'<g class="tv-legend" transform="translate({x},{y})">']
    cx = 0.0
    for kind, key in legend_items(net, traffic):
        label = LEGEND_LABELS[key]
        if kind == "traffic":
            parts.append(f'<rect class="lg-{key}" x="{cx:.0f}" y="-2" width="16" height="4" rx="2"/>')
            adv = 24
        elif kind == "node":
            parts.append(f'<circle class="lg-{key}" cx="{cx + 7:.0f}" cy="0" r="{"9" if key == "local" else "6"}"/>')
            adv = 22
        else:
            parts.append(f'<line class="lgl {key}" x1="{cx:.0f}" y1="0" x2="{cx + 26:.0f}" y2="0"/>')
            adv = 36
        parts.append(f'<text x="{cx + adv:.0f}" y="4">{escape(label)}</text>')
        cx += adv + len(label) * 6.4 + 26
    parts.append("</g>")
    return "".join(parts)
