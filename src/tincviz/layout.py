"""Dependency-free graph layouts (Fruchterman-Reingold and circular)."""

from __future__ import annotations

import math
import random
from typing import Dict, Tuple

from .model import Network

Box = Tuple[float, float, float, float]  # x0, y0, x1, y1


def compute_layout(
    net: Network,
    kind: str = "spring",
    seed: int = 1,
    box: Box = (0, 0, 1000, 600),
    iterations: int = 0,
) -> Dict[str, Tuple[float, float]]:
    names = sorted(net.nodes)
    n = len(names)
    x0, y0, x1, y1 = box
    if n == 0:
        return {}
    if n == 1:
        return {names[0]: ((x0 + x1) / 2, (y0 + y1) / 2)}
    if kind == "circular":
        return _circular(net, names, box)
    isolated = [nm for nm in names if net.degree(nm) == 0]
    if not isolated or len(isolated) == n:
        return _spring(net, names, seed, box, iterations)
    # Park unconnected nodes in a row along the bottom so they don't distort the fit.
    iso = set(isolated)
    connected = [nm for nm in names if nm not in iso]
    out = _spring(net, connected, seed, (x0, y0, x1, y1 - 95), iterations)
    step = min(130.0, (x1 - x0) / (len(isolated) + 1))
    start = (x0 + x1) / 2 - step * (len(isolated) - 1) / 2
    for i, nm in enumerate(isolated):
        out[nm] = (start + i * step, y1 - 10)
    return out


def _circular(net: Network, names, box: Box):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
    # local node first, then by descending degree so hubs sit next to each other
    order = sorted(names, key=lambda nm: (not net.nodes[nm].local, -net.degree(nm), nm))
    out = {}
    for i, nm in enumerate(order):
        ang = -math.pi / 2 + 2 * math.pi * i / len(order)
        out[nm] = (cx + rx * math.cos(ang), cy + ry * math.sin(ang))
    return out


def _spring(net: Network, names, seed: int, box: Box, iterations: int):
    x0, y0, x1, y1 = box
    width, height = float(x1 - x0), float(y1 - y0)
    n = len(names)
    if n == 1:
        return {names[0]: ((x0 + x1) / 2, (y0 + y1) / 2)}
    idx = {nm: i for i, nm in enumerate(names)}
    edges = [(idx[l.a], idx[l.b]) for l in net.links.values() if l.a in idx and l.b in idx]
    rng = random.Random(seed)

    iters = iterations or max(60, min(300, int(300 * 100 / max(n, 1))))
    k = 0.75 * math.sqrt(width * height / n)
    cx, cy = width / 2, height / 2
    radius = min(width, height) / 2
    pos = []
    for i in range(n):
        ang = 2 * math.pi * i / n
        pos.append([
            cx + 0.6 * radius * math.cos(ang) + rng.uniform(-5, 5),
            cy + 0.6 * radius * math.sin(ang) + rng.uniform(-5, 5),
        ])
    gravity = 0.35 * k / max(radius, 1.0)
    temp0 = max(width, height) / 8

    for it in range(iters):
        t = temp0 * (1 - it / iters) + 0.5
        disp = [[0.0, 0.0] for _ in range(n)]
        for i in range(n):
            xi, yi = pos[i]
            for j in range(i + 1, n):
                dx, dy = xi - pos[j][0], yi - pos[j][1]
                d2 = dx * dx + dy * dy
                if d2 < 1e-6:
                    dx, dy = rng.uniform(-1, 1), rng.uniform(-1, 1)
                    d2 = dx * dx + dy * dy + 1e-6
                f = k * k / d2
                fx, fy = dx * f, dy * f
                disp[i][0] += fx
                disp[i][1] += fy
                disp[j][0] -= fx
                disp[j][1] -= fy
        for a, b in edges:
            dx, dy = pos[a][0] - pos[b][0], pos[a][1] - pos[b][1]
            d = math.sqrt(dx * dx + dy * dy) or 1e-3
            f = d / k
            fx, fy = dx * f, dy * f
            disp[a][0] -= fx
            disp[a][1] -= fy
            disp[b][0] += fx
            disp[b][1] += fy
        for i in range(n):
            disp[i][0] -= (pos[i][0] - cx) * gravity
            disp[i][1] -= (pos[i][1] - cy) * gravity
            dl = math.hypot(disp[i][0], disp[i][1])
            if dl > 0:
                s = min(dl, t) / dl
                pos[i][0] += disp[i][0] * s
                pos[i][1] += disp[i][1] * s

    # Fit into the target box. Fill it, but never stretch one axis more than
    # ~1.6x the other so the shape still looks like the force-directed result.
    minx = min(p[0] for p in pos)
    maxx = max(p[0] for p in pos)
    miny = min(p[1] for p in pos)
    maxy = max(p[1] for p in pos)
    sw, sh = max(maxx - minx, 1e-6), max(maxy - miny, 1e-6)
    sx, sy = width / sw, height / sh
    lo, hi = min(sx, sy), max(sx, sy)
    if hi > 1.6 * lo:
        if sx > sy:
            sx = 1.6 * lo
        else:
            sy = 1.6 * lo
    ox = x0 + (width - sw * sx) / 2
    oy = y0 + (height - sh * sy) / 2
    return {
        nm: (ox + (pos[i][0] - minx) * sx, oy + (pos[i][1] - miny) * sy)
        for nm, i in idx.items()
    }
