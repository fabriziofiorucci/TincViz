"""Parsers for tinc data sources.

Two families of input are supported:

* ``tinc dump nodes|edges|subnets`` output (tinc 1.1+), and the very similar
  text tinc 1.0 writes to syslog when sent ``SIGUSR2`` - see :func:`parse_dump`.
* A tinc configuration directory (``tinc.conf`` + ``hosts/``) - see
  :func:`load_config_dir`.
"""

from __future__ import annotations

import os
import re
import socket
from typing import Dict, List, Optional, Tuple

from .model import Network

# --------------------------------------------------------------------------
# dump output
# --------------------------------------------------------------------------

_SYSLOG_PREFIX = re.compile(r"^.*?\btinc\S*\[\d+\]:\s*")
_EDGE = re.compile(r"^(\S+) to (\S+) at ")
_SUBNET = re.compile(r"^(\S+) owner (\S+)$")
_NODE = re.compile(r"^(\S+) (?:id \S+ )?at \S+")

_SINGLE = {
    "id", "cipher", "digest", "maclength", "compression", "options",
    "status", "nexthop", "via", "distance", "pmtu", "weight",
}


def _int(value: Optional[str], base: int = 10) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value, base)
    except (TypeError, ValueError):
        return None


def _scan(tokens: List[str]) -> Dict[str, object]:
    """Tolerant ``key value`` scanner for dump lines."""
    out: Dict[str, object] = {}
    i, n = 0, len(tokens)
    while i < n:
        key = tokens[i]
        if key in ("at", "local") and i + 1 < n:
            host, port, step = tokens[i + 1], None, 2
            if i + 3 < n and tokens[i + 2] == "port":
                port, step = tokens[i + 3], 4
            out[key] = (host, port)
            i += step
        elif key in ("rx", "tx") and i + 2 < n:
            out[key] = (tokens[i + 1], tokens[i + 2])
            i += 3
        elif key in _SINGLE and i + 1 < n:
            out[key] = tokens[i + 1]
            i += 2
        else:
            i += 1
    return out


def _parse_node_line(line: str, net: Network) -> None:
    tokens = line.split()
    node = net.node(tokens[0])
    info = _scan(tokens[1:])

    at = info.get("at")
    if at:
        host, port = at  # type: ignore[misc]
        if host == "MYSELF":
            node.local = True
        elif host.lower() != "unknown":
            node.address = host
        node.port = _int(port)

    status = _int(info.get("status"), 16)  # type: ignore[arg-type]
    if status is not None:
        node.reachable = bool(status & 0x10) or node.local
        node.indirect = bool(status & 0x20) or node.indirect
    elif node.local:
        node.reachable = True

    options = _int(info.get("options"), 16)  # type: ignore[arg-type]
    if options is not None:
        node.tcponly = bool(options & 0x2)
        node.indirect = node.indirect or bool(options & 0x1)

    nexthop = info.get("nexthop")
    via = info.get("via")
    node.nexthop = nexthop if isinstance(nexthop, str) else node.nexthop
    node.via = via if isinstance(via, str) else node.via
    if "distance" in info:
        node.distance = _int(info["distance"])  # type: ignore[arg-type]
    if "pmtu" in info:
        node.pmtu = _int(info["pmtu"])  # type: ignore[arg-type]
    if "rx" in info:
        node.rx_packets, node.rx_bytes = (_int(x) for x in info["rx"])  # type: ignore[misc,union-attr]
    if "tx" in info:
        node.tx_packets, node.tx_bytes = (_int(x) for x in info["tx"])  # type: ignore[misc,union-attr]


def _parse_edge_line(line: str, net: Network) -> None:
    m = _EDGE.match(line)
    assert m
    src, dst = m.group(1), m.group(2)
    info = _scan(line.split()[3:])
    net.add_edge(src, dst, weight=_int(info.get("weight")), kind="active")  # type: ignore[arg-type]


def _parse_subnet_line(line: str, net: Network) -> None:
    m = _SUBNET.match(line)
    assert m
    subnet, owner = m.group(1), m.group(2)
    if owner.startswith("("):  # "(broadcast)"
        return
    if subnet.endswith("#10"):  # 10 is tinc's default subnet weight - just noise
        subnet = subnet[:-3]
    node = net.node(owner)
    if subnet not in node.subnets:
        node.subnets.append(subnet)


def parse_dump(text: str, net: Optional[Network] = None) -> Network:
    """Parse concatenated ``tinc dump`` output (or tinc 1.0 syslog dumps).

    Lines are classified by shape, so ``nodes``, ``edges`` and ``subnets`` may
    be passed together, in any order, in one string.
    """
    net = net if net is not None else Network(source="dump")
    for raw in text.splitlines():
        line = _SYSLOG_PREFIX.sub("", raw).strip()
        if not line:
            continue
        if _EDGE.match(line):
            _parse_edge_line(line, net)
        elif _SUBNET.match(line):
            _parse_subnet_line(line, net)
        elif _NODE.match(line) and " nexthop " in line and " socket " not in line:
            _parse_node_line(line, net)
    return net


# --------------------------------------------------------------------------
# configuration directories
# --------------------------------------------------------------------------

_CONF_LINE = re.compile(r"^\s*([A-Za-z0-9_.]+)\s*(?:=\s*|\s+)(.*?)\s*$")
_NODE_NAME = re.compile(r"^\w+$")


def parse_conf(text: str) -> List[Tuple[str, str]]:
    """Parse a tinc ``Key = Value`` file into ``(lowercase_key, value)`` pairs.

    Comments and inline PEM blocks (public keys) are skipped.
    """
    pairs: List[Tuple[str, str]] = []
    in_pem = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("-----BEGIN"):
            in_pem = True
            continue
        if line.startswith("-----END"):
            in_pem = False
            continue
        if in_pem or not line or line.startswith("#"):
            continue
        m = _CONF_LINE.match(line)
        if m:
            pairs.append((m.group(1).lower(), m.group(2)))
    return pairs


def _truthy(value: str) -> bool:
    return value.strip().lower() in ("yes", "true", "1", "on")


def _local_name(value: str) -> str:
    if value.strip() == "$HOST":
        host = socket.gethostname().split(".")[0]
        return re.sub(r"\W", "_", host)
    return value.strip()


def load_config_dir(path: str, net: Optional[Network] = None) -> Network:
    """Load a tinc config directory (``tinc.conf`` + ``hosts/``).

    May be called repeatedly with the same ``net`` to merge several nodes'
    configs: every ``ConnectTo`` becomes a link, so the more configs you
    collect, the more complete the picture.
    """
    if net is None:
        net = Network(name=os.path.basename(os.path.abspath(path)) or "tinc", source="config")

    conf_path = os.path.join(path, "tinc.conf")
    hosts_dir = os.path.join(path, "hosts")
    if not os.path.isdir(hosts_dir):
        # allow pointing straight at a hosts/ directory
        hosts_dir = path if not os.path.isfile(conf_path) else hosts_dir

    if os.path.isfile(conf_path):
        with open(conf_path, "r", encoding="utf-8", errors="replace") as fh:
            conf = parse_conf(fh.read())
        local: Optional[str] = None
        connect_to: List[str] = []
        for key, value in conf:
            if key == "name":
                local = _local_name(value)
            elif key == "connectto":
                connect_to.append(value)
            elif key == "mode":
                net.mode = value.lower()
        if local:
            net.node(local).local = True
            for peer in connect_to:
                net.add_edge(local, peer, kind="configured")

    if os.path.isdir(hosts_dir):
        for fname in sorted(os.listdir(hosts_dir)):
            fpath = os.path.join(hosts_dir, fname)
            if not _NODE_NAME.match(fname) or not os.path.isfile(fpath):
                continue  # skips hosts/NODE-up, NODE-down scripts etc.
            _load_host_file(fpath, net.node(fname))
    return net


def _load_host_file(path: str, node) -> None:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    node.has_host_file = True
    port_opt: Optional[int] = None
    for key, value in parse_conf(text):
        if key == "address" and node.address is None:
            parts = value.split()
            if parts:
                node.address = parts[0]
                if len(parts) > 1 and node.port is None:
                    node.port = _int(parts[1])
        elif key == "port":
            port_opt = _int(value)
        elif key == "subnet":
            if value not in node.subnets:
                node.subnets.append(value)
        elif key == "tcponly":
            node.tcponly = _truthy(value)
        elif key == "indirectdata":
            node.indirect = _truthy(value)
        elif key == "ed25519publickey" and "ed25519" not in node.key_types:
            node.key_types.append("ed25519")
        elif key == "publickey" and "rsa" not in node.key_types:
            node.key_types.append("rsa")
    if "BEGIN RSA PUBLIC KEY" in text and "rsa" not in node.key_types:
        node.key_types.append("rsa")
    if node.port is None and port_opt is not None:
        node.port = port_opt
