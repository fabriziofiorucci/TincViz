"""Single entry point to render a Network in any supported format."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from .exporters import render_dot, render_mermaid, render_text
from .model import Network
from .render_html import render_html
from .render_svg import render_svg

FORMATS = ["html", "svg", "dot", "mermaid", "json", "text"]


def render_network(
    net: Network,
    fmt: str,
    *,
    layout: str = "spring",
    seed: int = 1,
    title: Optional[str] = None,
    theme: str = "dark",
    labels: bool = True,
    subnets: bool = True,
    weights: bool = False,
    traffic: Optional[str] = "auto",
    traffic_scale: str = "sqrt",
    live: Optional[Dict[str, Any]] = None,
) -> str:
    opts = dict(layout=layout, seed=seed, title=title, theme=theme,
                labels=labels, subnets=subnets, weights=weights,
                traffic=traffic, traffic_scale=traffic_scale)
    if fmt == "html":
        return render_html(net, live=live, **opts)
    if fmt == "svg":
        return render_svg(net, **opts)
    if fmt == "dot":
        return render_dot(net, title)
    if fmt == "mermaid":
        return render_mermaid(net)
    if fmt == "json":
        return json.dumps(net.to_dict(), indent=2) + "\n"
    if fmt == "text":
        return render_text(net)
    raise ValueError(f"unknown format {fmt!r}")
