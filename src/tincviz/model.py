"""Plain data model for a tinc network (nodes, links, subnets)."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class Node:
    name: str
    reachable: Optional[bool] = None  # None = unknown (e.g. built from config files)
    local: bool = False
    address: Optional[str] = None
    port: Optional[int] = None
    subnets: List[str] = field(default_factory=list)
    nexthop: Optional[str] = None
    via: Optional[str] = None
    distance: Optional[int] = None
    pmtu: Optional[int] = None
    rx_packets: Optional[int] = None
    rx_bytes: Optional[int] = None
    tx_packets: Optional[int] = None
    tx_bytes: Optional[int] = None
    rx_rate: Optional[float] = None  # bytes/second, computed from two samples (serve mode)
    tx_rate: Optional[float] = None
    tcponly: bool = False
    indirect: bool = False
    key_types: List[str] = field(default_factory=list)
    has_host_file: bool = False

    @property
    def state(self) -> str:
        if self.reachable is None:
            return "unknown"
        return "up" if self.reachable else "down"

    def to_dict(self) -> Dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Node":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class Link:
    """An undirected link between two nodes.

    tinc edges are directed (each side reports its own). ``a_to_b`` / ``b_to_a``
    record which directions were actually seen, so half-open links stand out.
    """

    a: str
    b: str
    a_to_b: bool = False
    b_to_a: bool = False
    weight: Optional[int] = None
    kind: str = "active"  # "active" (seen in the edge table) | "configured" (ConnectTo)

    @property
    def bidirectional(self) -> bool:
        return self.a_to_b and self.b_to_a

    @property
    def style(self) -> str:
        if self.kind == "configured":
            return "configured"
        return "bidir" if self.bidirectional else "oneway"

    def to_dict(self) -> Dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Link":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class Network:
    name: str = "tinc"
    mode: Optional[str] = None
    source: str = "unknown"
    nodes: Dict[str, Node] = field(default_factory=dict)
    links: Dict[Tuple[str, str], Link] = field(default_factory=dict)

    # ---- building -------------------------------------------------------
    def node(self, name: str) -> Node:
        if name not in self.nodes:
            self.nodes[name] = Node(name=name)
        return self.nodes[name]

    def add_edge(
        self,
        src: str,
        dst: str,
        weight: Optional[int] = None,
        kind: str = "active",
    ) -> Optional[Link]:
        if src == dst:
            return None
        self.node(src)
        self.node(dst)
        a, b = sorted((src, dst))
        link = self.links.get((a, b))
        if link is None:
            link = Link(a=a, b=b, kind=kind)
            self.links[(a, b)] = link
        if src == a:
            link.a_to_b = True
        else:
            link.b_to_a = True
        if weight is not None:
            link.weight = weight if link.weight is None else min(link.weight, weight)
        if kind == "active":
            link.kind = "active"
        return link

    # ---- querying -------------------------------------------------------
    def neighbors(self, name: str) -> List[str]:
        out = []
        for (a, b) in self.links:
            if a == name:
                out.append(b)
            elif b == name:
                out.append(a)
        return sorted(out)

    def degree(self, name: str) -> int:
        return len(self.neighbors(name))

    @property
    def local_node(self) -> Optional[Node]:
        for n in self.nodes.values():
            if n.local:
                return n
        return None

    def sorted_nodes(self) -> List[Node]:
        return [self.nodes[k] for k in sorted(self.nodes)]

    def sorted_links(self) -> List[Link]:
        return [self.links[k] for k in sorted(self.links)]

    def stats(self) -> Dict[str, int]:
        states = [n.state for n in self.nodes.values()]
        return {
            "nodes": len(self.nodes),
            "links": len(self.links),
            "up": states.count("up"),
            "down": states.count("down"),
            "unknown": states.count("unknown"),
            "oneway": sum(1 for l in self.links.values() if l.style == "oneway"),
        }

    # ---- (de)serialisation ----------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "mode": self.mode,
            "source": self.source,
            "nodes": [n.to_dict() for n in self.sorted_nodes()],
            "links": [l.to_dict() for l in self.sorted_links()],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Network":
        net = cls(
            name=data.get("name", "tinc"),
            mode=data.get("mode"),
            source=data.get("source", "json"),
        )
        for nd in data.get("nodes", []):
            node = Node.from_dict(nd)
            net.nodes[node.name] = node
        for ld in data.get("links", []):
            link = Link.from_dict(ld)
            net.node(link.a)
            net.node(link.b)
            a, b = sorted((link.a, link.b))
            if (a, b) != (link.a, link.b):
                link.a, link.b = a, b
                link.a_to_b, link.b_to_a = link.b_to_a, link.a_to_b
            net.links[(a, b)] = link
        return net
