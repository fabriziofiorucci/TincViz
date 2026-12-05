<div align="center">

# TincViz

**See your [tinc](https://www.tinc-vpn.org/) VPN mesh.**
Run it as a **web application** that serves a live, self-refreshing map of your VPN, or turn `tinc dump` output and config files into an interactive page, a crisp SVG, or a diagram you can paste into Markdown.

[![CI](https://github.com/fabriziofiorucci/tincviz/actions/workflows/ci.yml/badge.svg)](https://github.com/fabriziofiorucci/tincviz/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey.svg)](LICENSE)

<img src="docs/demo.svg" alt="tincviz rendering of a sample 18-node tinc mesh" width="860">

<sub>Generated with <code>tincviz demo</code> · <a href="examples/demo.html">open the interactive version</a> (download it and open it in a browser)</sub>

<img src="docs/demo-traffic.svg" alt="The same mesh with per-node inbound and outbound traffic bars" width="860">

<sub>Same mesh with the traffic view on: cyan = received ↓, pink = sent ↑ (here as live rates).</sub>

</div>

---

tinc is wonderful at building a self-healing mesh and terrible at telling you what that mesh *looks like*. `tincviz` reads what tinc already knows and draws it: which nodes are up, who talks directly to whom, which links are half-open, and where each subnet lives.

- **A web app in one command.** `tincviz serve` gives you a browser-reachable live map on an HTTP port, with JSON, SVG and Prometheus endpoints, optional basic auth and automatic refresh.
- **Zero dependencies.** Pure Python standard library, 3.8+. No Graphviz, no JavaScript CDN, no network access needed to view the output.
- **Four ways in.** Ask a running daemon (locally or over SSH), read config directories, parse saved dumps / tinc 1.0 syslog output, or load JSON.
- **Six ways out.** Interactive HTML, standalone SVG, Graphviz DOT, Mermaid, JSON, and a plain-text summary.
- **Traffic at a glance.** Every node shows how much it **receives (↓) and sends (↑)**, as totals or live rates, with a top-talkers list and per-node sparklines.
- **Built for troubleshooting.** Unreachable nodes, one-directional edges and routing details (next hop, distance, path MTU) are visible at a glance.
- **One file out.** The HTML viewer is fully self-contained, so you can attach it to a ticket or drop it on a static web server.

## Contents

[Install](#install) · [Quick start](#quick-start) · [Run as a web application](#run-as-a-web-application) · [Data sources](#data-sources) · [Reading the picture](#reading-the-picture) · [Traffic view](#traffic-view) · [The interactive viewer](#the-interactive-viewer) · [Output formats](#output-formats) · [CLI reference](#cli-reference) · [Python API](#python-api) · [Recipes](#recipes) · [How it works](#how-it-works) · [Compatibility and limitations](#compatibility-and-limitations) · [Development](#development) · [Contributing](#contributing)

## Install

```bash
pip install git+https://github.com/fabriziofiorucci/tincviz
```

Or from a clone:

```bash
git clone https://github.com/fabriziofiorucci/tincviz
cd tincviz
pip install .          # or: pip install -e ".[dev]" for development
```

You can also run it without installing: `PYTHONPATH=src python -m tincviz --help`.

## Quick start

Try it with no tinc installation at all:

```bash
tincviz demo -o demo.html --open
```

On a machine running tincd (tinc 1.1 or newer), for a network called `mynet`:

```bash
tincviz live -n mynet --sudo -o mynet.html --open
```

That runs `tinc -n mynet dump nodes|edges|subnets`, builds the graph and opens it in your browser.

Or serve it as a live web page:

```bash
tincviz serve live -n mynet --sudo        # then browse to http://localhost:8080/
```

## Run as a web application

`tincviz serve` starts an HTTP server. Browse to it and you get the live, interactive map; the page keeps itself up to date.

```bash
# the server options come first, then the data source
tincviz serve --port 8080 live -n mynet --sudo
# -> tincviz: serving on http://localhost:8080/  (Ctrl-C to stop)
```

Every data source works behind the server: `live` (local or `--ssh`), `config`, `dump` (files are re-read on each refresh, so a cron job can keep them current), `json`, and `demo`.

```bash
tincviz serve live -n mynet --ssh root@hub1.example.com      # map a remote node, serve it here
tincviz serve --host 0.0.0.0 --auth ops:s3cret live -n mynet --sudo
tincviz serve dump /var/lib/tincviz/mesh.txt                  # cron keeps mesh.txt fresh
tincviz serve demo                                            # no tinc needed
```

### Endpoints

| Path | Returns |
|---|---|
| `/` | The interactive live map |
| `/api/network` (alias `/network.json`) | The network as JSON, plus `generated` (Unix time of last good load), `stale` and `error`. `tincviz json` can read it back |
| `/api/traffic` | Current per-node counters and rates. Add `?node=NAME` for that node's recent history as `[[unix_time, rx_bytes_per_s, tx_bytes_per_s], …]` |
| `/map.svg` | Standalone SVG, ideal for `<img>` tags, wikis and dashboards |
| `/map.mmd`, `/map.dot`, `/map.txt` | Mermaid, Graphviz DOT, plain-text summary |
| `/metrics` | Prometheus metrics: `tincviz_nodes{state}`, `tincviz_links`, `tincviz_oneway_links`, `tincviz_node_up{node}`, `tincviz_node_rx_bytes_total{node}` / `tincviz_node_tx_bytes_total{node}` (counters), `tincviz_node_rx_bytes_per_second{node}` / `tincviz_node_tx_bytes_per_second{node}` (gauges), `tincviz_stale`, `tincviz_last_success_timestamp_seconds` |
| `/healthz` | `ok`, for load balancers and container health checks. Always open, never touches tinc |

Appearance can be overridden per request: `?theme=light&layout=circular&seed=3&weights=1&labels=0&subnets=0&traffic=off&traffic_scale=log&title=Prod`. For example, embed a light-theme map in a wiki page with `<img src="http://host:8080/map.svg?theme=light">`.

### Server options

| Option | Default | Description |
|---|---|---|
| `--host` | `127.0.0.1` | Address to bind. Use `0.0.0.0` to listen on all interfaces |
| `--port` | `8080` | TCP port (`0` picks a free one) |
| `--cache SECONDS` | `5` | Reuse tinc data for this long, so many viewers cost one `tinc dump` per interval |
| `--refresh SECONDS` | `10` | How often an open page checks for changes. `0` turns live updates off |
| `--auth USER:PASS` | `$TINCVIZ_AUTH` | Require HTTP basic auth (all paths except `/healthz`) |
| `--sample SECONDS` | `5` | Poll tinc in the background so traffic rates and history stay current with no viewers. `0` = only when a page is loaded. Floored at 0.5 s |
| `--history N` | `120` | Samples kept per node for sparklines |
| `--quiet` | off | Don't log requests |

Appearance options (`--theme`, `--layout`, `--seed`, `--weights`, `--traffic`, …) set the defaults for every response. Because of the background sampler, `tinc dump` runs every `--sample` seconds while the server is up, independent of the number of viewers; set `--sample 0` if you'd rather it only run on demand.

### How the live page behaves

- The header shows `● live · updated 14:03:07`. Counters, rates, path MTU and next hops update in place, including the traffic bars.
- **Topology changes** (a node goes up or down, a link appears or loses a direction, a subnet moves) reload the page automatically, unless you are mid-investigation (a node is selected or you've dragged things). Then a banner offers a **Reload** button instead, so the view never jumps under you.
- **If tinc fails** (daemon restarting, SSH hiccup), the server keeps serving the last good snapshot and the page shows `⚠ stale data (…)` rather than going blank. `/metrics` exposes `tincviz_stale` so you can alert on it. If the very first load fails (wrong network name, no permission), the server refuses to start and prints why, so misconfiguration shows up immediately.
- Layouts are deterministic, so a refresh with an unchanged topology looks identical.

### Security

The map reveals your VPN's node names, public addresses and subnets, so treat it as internal.

- It binds to **localhost by default**. tincviz warns if you bind elsewhere without `--auth`.
- `--auth` is plain HTTP basic auth, which sends credentials in clear text. For anything beyond localhost, put a TLS-terminating reverse proxy in front. Example (nginx):

  ```nginx
  server {
      listen 443 ssl;
      server_name vpnmap.example.com;
      # ssl_certificate ...; ssl_certificate_key ...;
      location / {
          proxy_pass http://127.0.0.1:8080;
          proxy_set_header Host $host;
      }
  }
  ```
- The server only reads. It never changes tinc's state.
- Reading tincd's control socket usually needs root. Either run the service as root (systemd example below), give a dedicated user access to the socket, or let a non-privileged host fetch data over `--ssh`.

### Running it as a service

**systemd** ([`deploy/tincviz.service`](deploy/tincviz.service)):

```bash
sudo cp deploy/tincviz.service /etc/systemd/system/
sudo systemctl edit tincviz        # set TINCVIZ_AUTH and your network name
sudo systemctl enable --now tincviz
```

**Docker** ([`Dockerfile`](Dockerfile), [`docker-compose.example.yml`](docker-compose.example.yml)):

```bash
docker build -t tincviz .
docker run --rm -p 8080:8080 tincviz                  # demo network
docker run --rm -p 8080:8080 -v "$PWD/mesh.txt:/data/mesh.txt:ro" tincviz dump /data/mesh.txt
```

The image has no tinc daemon in it, so use it with `dump` files, `demo`, or `live --ssh` (mount an SSH key and `known_hosts`; see the compose example). Note: the Docker files are provided as a starting point and have not been exercised against a real tinc node.

**Prometheus** scrape config:

```yaml
scrape_configs:
  - job_name: tincviz
    static_configs: [{ targets: ["hub1:8080"] }]
    # basic_auth: { username: ops, password: s3cret }
```

## Data sources

| Command | Reads | Best for |
|---|---|---|
| `tincviz live` | `tinc dump nodes/edges/subnets` from a running tincd | The real, current state of the mesh. Needs tinc ≥ 1.1. |
| `tincviz dump FILE…` | Saved `tinc dump` output, or tinc 1.0 syslog dumps | tinc 1.0, offline analysis, bug reports. |
| `tincviz config DIR…` | `tinc.conf` + `hosts/` directories | No daemon access. Shows what is *configured*. |
| `tincviz json FILE` | tincviz JSON (`-f json`) | Scripting, archiving, hand-built diagrams. |

### Live: local or over SSH

```bash
# local daemon
tincviz live -n mynet --sudo

# a remote node (the tinc command runs there; rendering happens here)
tincviz live -n mynet --ssh root@gw1.example.com

# non-default SSH port, user and sudo on the far side
tincviz live -n mynet --ssh "ops@gw1 -p 2222" --sudo
```

The daemon only reports what *its* node knows, and in a healthy mesh every node knows everything. Run it against a well-connected hub if you want the full picture. The node you ask is drawn with a blue ring.

### Config directories

```bash
tincviz config /etc/tinc/mynet
```

Each `ConnectTo` in `tinc.conf` becomes a link, and `hosts/*` provide addresses, ports, subnets and key types. One node's config only shows that node's outgoing connections, so for a fuller topology collect configs from several nodes and pass them all:

```bash
tincviz config ./collected/hub1 ./collected/hub2 ./collected/site-a -o topology.html
```

Reachability is unknown in this mode, so nodes are drawn in neutral grey and links are dotted purple ("configured").

### Saved dumps and tinc 1.0

tinc 1.0 has no `dump` command. Send `SIGUSR2` to tincd and it writes nodes, edges and subnets to syslog; the format is close enough that `tincviz dump` reads it directly, syslog prefixes included:

```bash
kill -USR2 "$(cat /var/run/tinc.mynet.pid)"
journalctl -t tinc.mynet --since "1 minute ago" > mesh.log      # or grep your syslog
tincviz dump mesh.log -o mesh.html
```

For 1.1 you can save the three tables yourself and combine them in any order:

```bash
for t in nodes edges subnets; do tinc -n mynet dump $t; done > mesh.txt
tincviz dump mesh.txt --name mynet
```

Use `-` to read from stdin: `ssh gw1 'tinc -n mynet dump nodes; tinc -n mynet dump edges' | tincviz dump -`.

## Traffic view

Every node can show how much traffic it **receives (↓, cyan)** and **sends (↑, pink)**: two thin bars and a value line under the node, plus a **top talkers** list in the side panel.

```bash
tincviz live -n mynet --sudo -o mesh.html          # traffic bars appear automatically when counters exist
tincviz live -n mynet --sudo --traffic off          # hide them
tincviz serve live -n mynet --sudo                  # live rates + sparklines
```

| Mode | Shows | Available |
|---|---|---|
| `total` | Bytes since tincd started | Any `tinc dump` (1.1+) or saved dump that includes counters |
| `rate` | Current throughput in bit/s (Mbit/s, …) | `tincviz serve`, which measures the counter change between samples |
| `auto` (default) | `rate` if rates exist, else `total`, else nothing | |

In `serve` mode the page's **traffic** checkbox and **total / rate** selector switch the metric on the fly. Clicking a node adds a sparkline of its recent in/out rate (the last `--history` samples, 120 by default) and a rate/total breakdown. A background sampler (`--sample`, default every 5 s) keeps rates and history current even when nobody has the page open.

**What the numbers mean.** tinc keeps per-node counters on the node you query: for each *remote* node, the traffic exchanged **between the queried node and that node** since tincd started (↓ received from it, ↑ sent to it). Therefore:

- The **local (queried) node** has no counters of its own, so it is shown as the **sum over all other nodes** (marked Σ in its panel).
- Traffic flowing between two *other* nodes is **not visible** unless you query one of them.
- The bar scale is shared across nodes and excludes the local node's sum, so one hub doesn't flatten everything else. Pick how bar length maps to volume with `--traffic-scale sqrt|linear|log` (default `sqrt`, which keeps small and large nodes both readable).
- Rates are measured between two snapshots, so they are averages over the sampling interval, not instantaneous. A node whose counter goes backwards (tincd restarted) simply shows no rate for that sample.

Per-node counters are also exported to Prometheus (see [Endpoints](#endpoints)), which can compute rates and alerts on its own.

## Reading the picture

| Symbol | Meaning |
|---|---|
| 🟢 green node | Reachable |
| 🔴 red node | Known but unreachable (offline, or no path to it) |
| ⚪ grey node | State unknown (config-only view) |
| 🔵 blue ring | The local node, i.e. the one that was queried |
| solid line | Edge seen in **both** directions, a healthy link |
| **dashed amber line** | Edge seen in **one direction only**, usually a firewall/NAT asymmetry or a connection still being established |
| dotted purple line | Configured `ConnectTo` (config mode) |
| node size | Number of links; hubs are larger |
| line thickness | Lower weight (better latency) is thicker |
| text under the name | Primary subnet (`+N` if there are more) |
| cyan / pink bars | Received ↓ / sent ↑ traffic (see [Traffic view](#traffic-view)) |

Edge **weight** is the number tinc uses for routing, based on measured latency. Show it on the lines with `--weights`.

<details>
<summary>Light theme</summary>

<img src="docs/demo-light.svg" alt="tincviz light theme" width="860">

</details>

## The interactive viewer

The default output is a single `.html` file with no external assets. It works offline.

| Action | Result |
|---|---|
| **Drag** a node | Rearrange the layout; links follow |
| **Scroll** | Zoom around the cursor |
| **Drag** the background | Pan |
| **Click** a node | Highlight it and its neighbours; side panel shows address, subnets, next hop, distance, path MTU, traffic and neighbours |
| Click a neighbour chip | Jump to that node |
| **Shift+click** a second node | Highlight the shortest path (by link weight, over bidirectional links) and show hop count and total weight |
| **Search** box | Dim everything that doesn't match a name, subnet or IP |
| Toolbar toggles | Labels, subnets, weights, **traffic** (with a total/rate selector), light/dark theme |
| **Top talkers** (side panel, when traffic is on) | Ranked list with in/out bars; click a row to select that node |
| **⤓ SVG / ⤓ PNG** | Export the current picture |
| **Esc** | Clear selection |

## Output formats

| `-f` | Extension | Notes |
|---|---|---|
| `html` | `.html` | Interactive viewer (default) |
| `svg` | `.svg` | Static image with background, title and legend. Uses no CSS variables, so it renders the same in browsers and simple rasterisers alike (checked with cairosvg) |
| `dot` | `.dot`, `.gv` | Graphviz: `neato -Tpng mesh.dot -o mesh.png` |
| `mermaid` | `.mmd` | Paste into Markdown; GitHub renders it natively |
| `json` | `.json` | Stable data model, re-loadable with `tincviz json` |
| `text` | `.txt` | Table of nodes plus link list, handy in terminals and CI logs |

The format is inferred from the `-o` extension. Use `-o -` for stdout.

<details>
<summary>Mermaid example (rendered by GitHub)</summary>

`tincviz dump tests/fixtures/dump_1_1.txt -f mermaid -o -`

```mermaid
graph LR
  n_alpha(["alpha<br/>10.0.1.0/24"])
  n_beta(["beta<br/>10.0.2.0/24"])
  n_delta(["delta"])
  n_gamma(["gamma<br/>10.0.3.5/32"])
  n_alpha ---|12| n_beta
  n_alpha -.->|90| n_gamma
  n_beta ---|40| n_gamma
  classDef up fill:#16a34a,stroke:#0f172a,color:#fff
  classDef down fill:#dc2626,stroke:#0f172a,color:#fff
  classDef unknown fill:#64748b,stroke:#0f172a,color:#fff
  classDef local stroke:#0ea5e9,stroke-width:4px
  class n_alpha,n_beta,n_gamma up
  class n_delta down
  class n_alpha local
```

The dotted arrow is a one-directional edge: `alpha` sees `gamma`, but `gamma` never reported an edge back.

</details>

<details>
<summary>Text summary example</summary>

`tincviz dump tests/fixtures/dump_1_1.txt --name office-mesh -f text -o -`

```text
Network: office-mesh  (source: dump)
Nodes:   4  (3 up, 1 down, 0 unknown)
Links:   3  (1 one-directional)

NODE     STATE  ADDRESS           LINKS  IN        OUT      SUBNETS
alpha *  up     -                 2      10.4 KiB  8.5 KiB  10.0.1.0/24
beta     up     203.0.113.20:655  2      10.0 KiB  8.0 KiB  10.0.2.0/24, fd00:2::/64
delta    down   -                 0      -         -        -
gamma    up     198.51.100.7:655  2      400 B     512 B    10.0.3.5/32

* = local node (its IN/OUT is the sum over all other nodes)
IN = received from the node, OUT = sent to it, total since tincd started

LINKS
  alpha <-> beta  weight 12
  alpha --> gamma  weight 90  (one direction only)
  beta <-> gamma  weight 40
```

</details>

## CLI reference

```text
tincviz COMMAND [options]

Commands:
  live      query a running tincd via `tinc dump` (tinc >= 1.1)
  config    read tinc config directories (tinc.conf + hosts/)
  dump      parse saved `tinc dump` output or tinc 1.0 syslog dumps
  json      render a network from tincviz JSON
  demo      render a built-in sample network
  serve     run a web server that serves the live map (see above)
```

Options shared by every command:

| Option | Description |
|---|---|
| `-o, --output FILE` | Output path, `-` for stdout. Default: `<network>.html` |
| `-f, --format` | `html` `svg` `dot` `mermaid` `json` `text`. Default: inferred from `-o`, else `html` |
| `--layout` | `spring` (force-directed, default) or `circular` |
| `--seed N` | Layout seed. Layouts are deterministic; change the seed for a different arrangement |
| `--title TEXT` | Title in the picture |
| `--theme` | `dark` (default) or `light` |
| `--hide-labels` | Hide node names and subnets |
| `--hide-subnets` | Hide subnets under node names |
| `--weights` | Show edge weights on links |
| `--traffic` | `auto` (default), `total`, `rate` or `off`: per-node in/out traffic bars |
| `--traffic-scale` | `sqrt` (default), `linear` or `log`: how bar length maps to volume |
| `--open` | Open the result when done |

`live` adds `-n/--net NETNAME`, `-c/--config-path DIR`, `--tinc BIN`, `--ssh HOST`, `--sudo` and `--timeout SECONDS`.
`config` and `dump` add `--name` to set the network name.

`serve` takes the appearance options plus `--host`, `--port`, `--cache`, `--refresh`, `--sample`, `--history`, `--auth` and `--quiet`, followed by a data source and its options: `tincviz serve [server options] SOURCE [source options]`.

Exit status is `0` on success and `1` on error (message on stderr).

## Python API

```python
from tincviz import parse_dump, load_config_dir, render_html, render_svg, render_mermaid

# from dump text
net = parse_dump(open("mesh.txt").read())

# or from config directories (call repeatedly with the same net to merge)
net = load_config_dir("/etc/tinc/mynet")
net = load_config_dir("./collected/hub2", net)

print(net.stats())                     # {'nodes': 18, 'links': 20, 'up': 17, ...}
for link in net.sorted_links():
    if link.style == "oneway":         # 'bidir' | 'oneway' | 'configured'
        print("half-open:", link.a, link.b)

open("mesh.html", "w").write(render_html(net, title="Production mesh", theme="light"))
open("mesh.svg", "w", encoding="utf-8").write(render_svg(net, weights=True))
```

### JSON schema

`tincviz … -f json` writes this, and `tincviz json FILE` reads it, so you can generate pictures from any source:

```json
{
  "name": "mynet",
  "mode": "router",
  "source": "live",
  "nodes": [
    {
      "name": "hub1",
      "reachable": true,
      "local": true,
      "address": "203.0.113.10",
      "port": 655,
      "subnets": ["10.10.1.0/24"],
      "nexthop": "hub1", "via": "hub1", "distance": 0, "pmtu": 1459,
      "rx_bytes": 0, "tx_bytes": 0, "rx_packets": 0, "tx_packets": 0,
      "rx_rate": null, "tx_rate": null,
      "tcponly": false, "indirect": false,
      "key_types": ["ed25519"], "has_host_file": true
    }
  ],
  "links": [
    { "a": "hub1", "b": "site1", "a_to_b": true, "b_to_a": true, "weight": 21, "kind": "active" }
  ]
}
```

Only `name` is required per node and only `a`/`b` per link. Everything else is optional. `rx_*` is traffic received from the node and `tx_*` traffic sent to it, as seen by the queried node; `rx_rate`/`tx_rate` are bytes per second (filled in by `tincviz serve`). `reachable: null` means "unknown". `kind` is `"active"` or `"configured"`.

## Recipes

**Publish an always-fresh map:** run `tincviz serve` (see [above](#run-as-a-web-application)). If you'd rather publish a static page from a web server you already have, a cron job works too:

```cron
*/5 * * * * tincviz live -n mynet --sudo -o /var/www/html/mesh.html
```

**Alert on half-open links, unreachable nodes or traffic spikes** with Prometheus (`tincviz_oneway_links > 0`, `tincviz_node_up == 0`, `tincviz_stale == 1`, `rate(tincviz_node_tx_bytes_total[5m]) * 8 > 100e6`).

**Who is using my VPN?** `tincviz live -n mynet --sudo -f text -o -` lists every node; add `--traffic total` to the HTML/SVG output for a ranked picture.

**Attach a picture to a bug report or incident ticket:**

```bash
tincviz live -n mynet --ssh root@gw1 -o mesh.svg
```

**Diagram in your docs repo** (committed Mermaid, re-generated by CI):

```bash
tincviz json topology.json -f mermaid -o docs/network.mmd
```

**Spot half-open links from a script:**

```bash
tincviz live -n mynet --sudo -f text -o - | grep "one direction only"
```

**Render with Graphviz instead:**

```bash
tincviz live -n mynet --sudo -f dot -o mesh.dot && neato -Tpng mesh.dot -o mesh.png
```

**Tidy up a crowded graph:** try `--layout circular`, a different `--seed`, `--hide-subnets`, or drag nodes in the HTML viewer and export with **⤓ SVG**.

## How it works

1. **Collect.** `tinc dump nodes`, `dump edges` and `dump subnets` (or your files) are read.
2. **Parse.** Lines are classified by shape, not position, so the three tables can arrive in any order, mixed together, or wrapped in syslog prefixes. A tolerant `key value` scanner copes with the differences between tinc versions.
3. **Model.** tinc edges are directed, with each node reporting its own side. tincviz folds them into one link per pair and remembers which directions were seen. That is what makes half-open links visible.
4. **Layout.** A built-in Fruchterman-Reingold force-directed layout, with unconnected nodes parked in a row so they don't distort the rest.
5. **Serve (optional).** `tincviz serve` wraps the same pipeline in a small threaded HTTP server with a short cache, so the browser, `curl` and Prometheus all see the same snapshot.
6. **Render.** One SVG generator feeds both the static `.svg` and the interactive page; the page adds a small amount of vanilla JavaScript for dragging, zooming, selection, search and shortest-path.

What it reads from each dump line:

| Table | Fields used |
|---|---|
| `dump nodes` | name, address and port, `status` (bit `0x10` = reachable), `options` (TCPOnly, indirect), next hop, via, distance, path MTU, **rx/tx packet and byte counters**. `at MYSELF` marks the local node |
| `dump edges` | from, to, weight |
| `dump subnets` | subnet, owner (broadcast subnets are skipped) |

## Compatibility and limitations

- **tinc 1.1+** supports `tinc dump`, so `tincviz live` works. **tinc 1.0** works through the `SIGUSR2` syslog route described above.
- The parsers are written against the documented `dump` output formats and are deliberately tolerant of extra or reordered fields. If your tinc version prints something that isn't understood, please [open an issue](https://github.com/fabriziofiorucci/tincviz/issues) with a (redacted) sample.
- `dump` reports only what the queried node knows. Edges between nodes it cannot see are not drawn.
- Config mode shows intent (`ConnectTo`), not reality. A configured link may not be established, and an established link may not be configured on either side.
- Traffic is only what the queried node sees (traffic exchanged with each node), and tinc 1.0's syslog dump contains no counters, so the traffic view needs tinc 1.1+. Rates are averages over the sampling interval.
- Weights are whatever tinc reports; they are used for line thickness and shortest-path highlighting, not interpreted as milliseconds.
- The spring layout is O(n²) per iteration in pure Python. It stays comfortable for a few hundred nodes; for very large meshes use `-f dot` and Graphviz (`sfdp`).
- `tincviz serve` uses Python's built-in HTTP server: fine for a team dashboard, but put a reverse proxy in front for TLS, and don't expose it to the open internet.
- The HTML viewer's shortest path follows bidirectional (or configured) links only. It models "what could carry traffic", not tinc's exact routing table, which also depends on per-node routing state.

## Development

```bash
git clone https://github.com/fabriziofiorucci/tincviz && cd tincviz
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Layout of the repo:

```text
src/tincviz/
  model.py        Node / Link / Network data model
  parsers.py      tinc dump + config-directory parsers
  live.py         runs `tinc dump` locally or over SSH
  server.py       HTTP server for `tincviz serve`
  render.py       one entry point to render any format
  traffic.py      in/out volumes, rates, units and bar scaling
  layout.py       force-directed and circular layouts
  render_svg.py   SVG generator (static and embeddable)
  render_html.py  interactive viewer page
  exporters.py    DOT, Mermaid and text output
  demo.py         sample network
  cli.py          command line interface
scripts/          make_docs.py regenerates docs/ and examples/
tests/            pytest suite and fixtures (tinc 1.1 dump, tinc 1.0 syslog, a config dir)
deploy/           systemd unit (plus Dockerfile and compose example at the top level)
examples/         generated sample outputs
docs/             images used in this README
```

Regenerate the README images and examples after changing the renderer:

```bash
python scripts/make_docs.py
```

## Contributing

Issues and pull requests are welcome, especially:

- sample `tinc dump` / syslog output from versions or platforms that don't parse cleanly (please redact addresses),
- new output formats and layout algorithms,
- per-link traffic (tinc only reports per-node counters, so this needs a new data source),
- viewer improvements (per-link detail, path overlays from the real routing table, in-place updates for topology changes).

Please add or update a test for parser changes (`tests/fixtures/` makes that easy) and keep the project dependency-free.

## License

[MIT](LICENSE)
