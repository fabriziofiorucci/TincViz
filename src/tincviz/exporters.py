"""Text exporters: Graphviz DOT, Mermaid and a plain-text summary."""

from __future__ import annotations

from typing import Optional

from .model import Network
from .traffic import fmt_value, node_traffic, resolve_mode

_STATE_FILL = {"up": "#16a34a", "down": "#dc2626", "unknown": "#64748b"}
_STYLE_COLOR = {"bidir": "#64748b", "oneway": "#d97706", "configured": "#7c3aed"}


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_dot(net: Network, title: Optional[str] = None) -> str:
    lines = [
        f"graph {_q(title or net.name)} {{",
        "  layout=neato; overlap=false; splines=true; bgcolor=transparent;",
        '  node [shape=circle style=filled fontname="Helvetica" fontcolor=white fontsize=11];',
        '  edge [fontname="Helvetica" fontsize=9];',
    ]
    for nd in net.sorted_nodes():
        label = nd.name + (f"\\n{nd.subnets[0]}" if nd.subnets else "")
        attrs = [f"label={_q(label)}", f'fillcolor="{_STATE_FILL[nd.state]}"']
        if nd.local:
            attrs += ['color="#0ea5e9"', "penwidth=3"]
        lines.append(f"  {_q(nd.name)} [{' '.join(attrs)}];")
    for l in net.sorted_links():
        attrs = [f'color="{_STYLE_COLOR[l.style]}"']
        if l.style == "oneway":
            attrs.append("style=dashed")
        elif l.style == "configured":
            attrs.append("style=dotted")
        if l.weight is not None:
            attrs.append(f"label={_q(str(l.weight))}")
        lines.append(f"  {_q(l.a)} -- {_q(l.b)} [{' '.join(attrs)}];")
    lines.append("}")
    return "\n".join(lines) + "\n"


def render_mermaid(net: Network) -> str:
    def nid(name: str) -> str:
        return "n_" + name

    lines = ["graph LR"]
    for nd in net.sorted_nodes():
        label = nd.name + (f"<br/>{nd.subnets[0]}" if nd.subnets else "")
        lines.append(f'  {nid(nd.name)}(["{label}"])')
    for l in net.sorted_links():
        a, b = nid(l.a), nid(l.b)
        lab = f"|{l.weight}|" if l.weight is not None else ""
        if l.style == "bidir":
            lines.append(f"  {a} ---{lab} {b}")
        elif l.style == "configured":
            lines.append(f"  {a} -.-{lab} {b}")
        else:  # one direction only: draw an arrow in the direction that exists
            src, dst = (a, b) if l.a_to_b else (b, a)
            lines.append(f"  {src} -.->{lab} {dst}")
    lines.append("  classDef up fill:#16a34a,stroke:#0f172a,color:#fff")
    lines.append("  classDef down fill:#dc2626,stroke:#0f172a,color:#fff")
    lines.append("  classDef unknown fill:#64748b,stroke:#0f172a,color:#fff")
    lines.append("  classDef local stroke:#0ea5e9,stroke-width:4px")
    for state in ("up", "down", "unknown"):
        members = [nid(n.name) for n in net.sorted_nodes() if n.state == state]
        if members:
            lines.append(f"  class {','.join(members)} {state}")
    local = [nid(n.name) for n in net.sorted_nodes() if n.local]
    if local:
        lines.append(f"  class {','.join(local)} local")
    return "\n".join(lines) + "\n"


def render_text(net: Network) -> str:
    st = net.stats()
    out = [
        f"Network: {net.name}  (source: {net.source}" + (f", mode: {net.mode}" if net.mode else "") + ")",
        f"Nodes:   {st['nodes']}  ({st['up']} up, {st['down']} down, {st['unknown']} unknown)",
        f"Links:   {st['links']}  ({st['oneway']} one-directional)",
        "",
    ]
    tmode = resolve_mode(net, "auto")
    tvals = node_traffic(net, tmode) if tmode else {}
    head = ("NODE", "STATE", "ADDRESS", "LINKS") + (("IN", "OUT") if tmode else ()) + ("SUBNETS",)
    rows = [head]
    for nd in net.sorted_nodes():
        addr = nd.address or "-"
        if nd.address and nd.port:
            addr = f"{nd.address}:{nd.port}"
        name = nd.name + (" *" if nd.local else "")
        traf = ()
        if tmode:
            rx, tx = tvals[nd.name]
            traf = (fmt_value(rx, tmode), fmt_value(tx, tmode)) if nd.state != "down" else ("-", "-")
        rows.append((name, nd.state, addr, str(net.degree(nd.name))) + traf + (", ".join(nd.subnets) or "-",))
    ncols = len(head) - 1
    widths = [max(len(r[i]) for r in rows) for i in range(ncols)]
    for r in rows:
        out.append("  ".join(r[i].ljust(widths[i]) for i in range(ncols)) + "  " + r[ncols])
    if net.local_node:
        out += ["", "* = local node" + (" (its IN/OUT is the sum over all other nodes)" if tmode else "")]
    if tmode:
        out += ["IN = received from the node, OUT = sent to it, "
                + ("current rate" if tmode == "rate" else "total since tincd started")]
    out += ["", "LINKS"]
    for l in net.sorted_links():
        arrow = "<->" if l.style == "bidir" else ("-->" if l.a_to_b else "<--")
        extra = f"  weight {l.weight}" if l.weight is not None else ""
        tag = {"bidir": "", "oneway": "  (one direction only)", "configured": "  (configured ConnectTo)"}[l.style]
        out.append(f"  {l.a} {arrow} {l.b}{extra}{tag}")
    return "\n".join(out) + "\n"
