"""A built-in sample network, used by ``tincviz demo`` and the README."""

from __future__ import annotations

import math
import random
import time
from collections import deque

from typing import Optional

from .model import Network


_T0 = time.time()


def demo_network(live: bool = False, t: Optional[float] = None) -> Network:
    """The sample network.

    With ``live=True`` the traffic counters keep growing with time (each node has
    its own wavy rate), so ``tincviz serve demo`` shows moving traffic. ``t`` is
    seconds since start; it defaults to the real elapsed time.
    """
    net = Network(name="acme-mesh", mode="router", source="demo")
    rng = random.Random(7)
    if t is None:
        t = time.time() - _T0

    def node(name, subnet=None, addr=None, up=True, local=False):
        n = net.node(name)
        n.reachable = up
        n.local = local
        n.address = addr
        n.port = 655 if addr else None
        n.has_host_file = True
        n.key_types = ["ed25519"]
        if subnet:
            n.subnets.append(subnet)
        if up and not local:  # like real tinc, the local node has no counters of its own
            n.rx_bytes, n.tx_bytes = rng.randint(10**6, 10**10), rng.randint(10**6, 10**10)
            r_rx, r_tx = rng.randint(2 * 10**4, 4 * 10**6), rng.randint(2 * 10**4, 4 * 10**6)
            ph = rng.uniform(0, 6.28)
            if live:  # integral of rate(t) = r * (1 + 0.6 sin(t/20 + ph))
                n.rx_bytes += int(r_rx * (t - 12 * math.cos(t / 20 + ph)))
                n.tx_bytes += int(r_tx * (t - 12 * math.cos(t / 20 + ph + 1.3)))
            n.rx_packets, n.tx_packets = n.rx_bytes // 900, n.tx_bytes // 900
            n.pmtu = 1400 + rng.randint(0, 100)
        elif up:
            n.pmtu = 1459
        return n

    def link(a, b, w, both=True):
        net.add_edge(a, b, w)
        if both:
            net.add_edge(b, a, w)

    node("fra01", "10.10.1.0/24", "203.0.113.10", local=True)
    node("ams01", "10.10.2.0/24", "203.0.113.20")
    node("nyc01", "10.10.3.0/24", "198.51.100.30")
    node("sin01", "10.10.4.0/24", "192.0.2.40")
    for a, b, w in [("fra01", "ams01", 9), ("fra01", "nyc01", 88), ("ams01", "nyc01", 79),
                    ("fra01", "sin01", 162), ("nyc01", "sin01", 231)]:
        link(a, b, w)

    sites = [("office_dub", "10.20.1.0/24", "ams01", 21), ("office_cork", "10.20.2.0/24", "office_dub", 8),
             ("office_ber", "10.20.3.0/24", "fra01", 14), ("office_sfo", "10.20.4.0/24", "nyc01", 70),
             ("dc_tokyo", "10.20.5.0/24", "sin01", 68), ("home_lab", "10.30.1.0/24", "fra01", 18)]
    for name, subnet, peer, w in sites:
        node(name, subnet, "198.51.100." + str(rng.randint(40, 250)))
        link(name, peer, w)
    link("office_cork", "ams01", 26)
    link("home_lab", "ams01", 33)

    for i, hub in enumerate(["fra01", "ams01", "nyc01", "sin01", "fra01", "ams01"]):
        name = f"laptop_{['ana', 'bo', 'cy', 'di', 'ed', 'flo'][i]}"
        node(name, f"10.99.{i + 1}.1/32")
        link(name, hub, rng.randint(15, 140))

    node("pi_garage", "10.30.2.0/24", up=False)  # offline
    node("sensor_hub", "10.30.3.0/24", "192.0.2.77")
    link("sensor_hub", "home_lab", 5, both=False)  # half-open link

    # routing info for the local node (BFS over bidirectional links)
    adj = {n: [] for n in net.nodes}
    for l in net.links.values():
        if l.bidirectional:
            adj[l.a].append(l.b)
            adj[l.b].append(l.a)
    first = {"fra01": "fra01"}
    dist = {"fra01": 0}
    q = deque(["fra01"])
    while q:
        u = q.popleft()
        for v in sorted(adj[u]):
            if v not in dist:
                dist[v] = dist[u] + 1
                first[v] = v if u == "fra01" else first[u]
                q.append(v)
    for name, d in dist.items():
        nd = net.nodes[name]
        nd.distance = d
        nd.nexthop = first[name]
        nd.via = name
    return net
