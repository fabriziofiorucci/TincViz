"""Traffic helpers: per-node in/out volumes, rates, units and bar scaling.

What tinc reports
-----------------
``tinc dump nodes`` gives, for every *remote* node, cumulative packet/byte
counters (``rx``/``tx``) for traffic exchanged **between the queried node and
that remote node** since tincd started. "rx" is traffic received from the node,
"tx" traffic sent to it. The queried (local) node has no counters of its own, so
its totals are shown as the sum over all others. Traffic between two *other*
nodes is only visible if you query one of them.

Rates are not reported by tinc; they are derived from two snapshots in
``tincviz serve``.
"""

from __future__ import annotations

import math
from typing import Dict, Optional, Tuple

from .model import Network

SCALES = ("sqrt", "linear", "log")
MODES = ("auto", "total", "rate", "off")


def has_totals(net: Network) -> bool:
    return any((n.rx_bytes or 0) + (n.tx_bytes or 0) > 0 for n in net.nodes.values())


def has_rates(net: Network) -> bool:
    return any(n.rx_rate is not None or n.tx_rate is not None for n in net.nodes.values())


def resolve_mode(net: Network, requested: Optional[str]) -> Optional[str]:
    """Turn a requested mode (auto/total/rate/off) into what can actually be drawn."""
    if requested in (None, "off"):
        return None
    if requested in ("auto", "rate") and has_rates(net):
        return "rate"
    if has_totals(net):
        return "total"
    return None


def node_traffic(net: Network, mode: str) -> Dict[str, Tuple[float, float]]:
    """(received, sent) per node for ``mode`` ('total' = bytes, 'rate' = bytes/s).

    A local node without counters of its own gets the sum over all other nodes.
    """
    vals: Dict[str, Tuple[float, float]] = {}
    for name, n in net.nodes.items():
        rx, tx = (n.rx_rate, n.tx_rate) if mode == "rate" else (n.rx_bytes, n.tx_bytes)
        vals[name] = (float(rx or 0), float(tx or 0))
    sum_rx = sum(v[0] for k, v in vals.items() if not net.nodes[k].local)
    sum_tx = sum(v[1] for k, v in vals.items() if not net.nodes[k].local)
    for name, n in net.nodes.items():
        if n.local and vals[name] == (0.0, 0.0):
            vals[name] = (sum_rx, sum_tx)
    return vals


def fmt_bytes(b: Optional[float]) -> str:
    if b is None:
        return "–"
    units = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"]
    v, i = float(b), 0
    while v >= 1024 and i < len(units) - 1:
        v /= 1024
        i += 1
    return f"{v:.1f} {units[i]}" if i else f"{int(v)} B"


def fmt_rate(bytes_per_s: Optional[float]) -> str:
    """Rates are shown in bits per second (SI), the usual unit for links."""
    if bytes_per_s is None:
        return "–"
    units = ["bit/s", "kbit/s", "Mbit/s", "Gbit/s", "Tbit/s"]
    v, i = float(bytes_per_s) * 8, 0
    while v >= 1000 and i < len(units) - 1:
        v /= 1000
        i += 1
    return f"{v:.1f} {units[i]}" if i else f"{int(round(v))} bit/s"


def fmt_value(v: float, mode: str) -> str:
    return fmt_rate(v) if mode == "rate" else fmt_bytes(v)


def scale_value(v: float, vmax: float, kind: str = "sqrt") -> float:
    """Map ``v`` in [0, vmax] to a bar fraction in [0, 1]."""
    if vmax <= 0 or v <= 0:
        return 0.0
    f = min(v / vmax, 1.0)
    if kind == "linear":
        return f
    if kind == "log":
        return min(1.0, math.log10(1 + v) / math.log10(1 + vmax))
    return math.sqrt(f)


def compute_rates(prev: Network, cur: Network, dt: float) -> None:
    """Fill ``rx_rate``/``tx_rate`` on ``cur`` from the counter deltas since ``prev``.

    A counter that went backwards (tincd restarted) yields no rate for that node.
    """
    if dt <= 0:
        return
    for name, n in cur.nodes.items():
        p = prev.nodes.get(name)
        if p is None:
            continue
        for cur_v, prev_v, attr in ((n.rx_bytes, p.rx_bytes, "rx_rate"), (n.tx_bytes, p.tx_bytes, "tx_rate")):
            if cur_v is None or prev_v is None or cur_v < prev_v:
                continue
            setattr(n, attr, (cur_v - prev_v) / dt)
