#!/usr/bin/env python3
"""Regenerate the images in docs/ and the sample outputs in examples/.

Run from the repository root:  python scripts/make_docs.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tincviz import render_html, render_mermaid, render_svg  # noqa: E402
from tincviz.demo import demo_network  # noqa: E402
from tincviz.traffic import compute_rates  # noqa: E402

root = os.path.join(os.path.dirname(__file__), "..")


def write(path, text):
    with open(os.path.join(root, path), "w", encoding="utf-8") as fh:
        fh.write(text)
    print("wrote", path)


net = demo_network()
write("docs/demo.svg", render_svg(net, traffic="off"))
write("docs/demo-light.svg", render_svg(net, traffic="off", theme="light"))
write("examples/demo.html", render_html(net))
write("examples/demo.mmd", render_mermaid(net))

# live-rate picture: two snapshots of the time-varying demo, 5 seconds apart
a, b = demo_network(live=True, t=100), demo_network(live=True, t=105)
compute_rates(a, b, 5)
write("docs/demo-traffic.svg", render_svg(b, title="acme-mesh \u00b7 live traffic"))
