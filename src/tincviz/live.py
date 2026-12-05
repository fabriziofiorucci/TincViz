"""Collect live data by running ``tinc dump ...`` locally or over SSH."""

from __future__ import annotations

import shlex
import subprocess
from typing import List, Optional

from .model import Network
from .parsers import parse_dump


class TincVizError(RuntimeError):
    pass


def _run(what: str, *, netname, config_path, tinc, ssh, sudo, timeout) -> str:
    cmd: List[str] = [tinc]
    if netname:
        cmd += ["-n", netname]
    if config_path:
        cmd += ["-c", config_path]
    cmd += ["dump", what]
    if sudo:
        cmd = ["sudo"] + (["-n"] if ssh else []) + cmd
    if ssh:
        cmd = ["ssh", "-o", "BatchMode=yes"] + shlex.split(ssh) + [" ".join(shlex.quote(c) for c in cmd)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise TincVizError(f"command not found: {cmd[0]!r} (use --tinc to point at the tinc binary)")
    except subprocess.TimeoutExpired:
        raise TincVizError(f"timed out after {timeout}s running: {' '.join(cmd)}")
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip()
        hint = (
            "\nhint: 'dump' needs tinc >= 1.1 and permission to read the control socket "
            "(try --sudo). For tinc 1.0, send SIGUSR2 to tincd and use `tincviz dump` on the syslog."
        )
        raise TincVizError(f"`{' '.join(cmd)}` failed ({proc.returncode}): {msg}{hint}")
    return proc.stdout


def fetch_live(
    netname: Optional[str] = None,
    config_path: Optional[str] = None,
    tinc: str = "tinc",
    ssh: Optional[str] = None,
    sudo: bool = False,
    timeout: float = 20.0,
) -> Network:
    chunks = [
        _run(w, netname=netname, config_path=config_path, tinc=tinc, ssh=ssh, sudo=sudo, timeout=timeout)
        for w in ("nodes", "edges", "subnets")
    ]
    net = Network(name=netname or "tinc", source="live")
    parse_dump("\n".join(chunks), net)
    if not net.nodes:
        raise TincVizError("tinc returned no nodes - is tincd running for this network?")
    return net
