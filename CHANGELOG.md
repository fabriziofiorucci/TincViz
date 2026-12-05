# Changelog

## 0.3.0

- **Traffic visualization:** per-node received (↓) / sent (↑) bars and value lines on the map,
  a top-talkers list, and per-node details. Modes: `total` (since tincd start) and `rate`.
- `tincviz serve` derives live rates from counter deltas, keeps a short per-node history
  (sparklines), and samples in the background (`--sample`, `--history`).
- New `/api/traffic` endpoint; Prometheus counters and rate gauges per node.
- New options `--traffic {auto,total,rate,off}` and `--traffic-scale {sqrt,linear,log}`.
- The local node's traffic is shown as the sum over all other nodes (tinc keeps no counters for itself).
- `tincviz serve demo` now has moving traffic.

## 0.2.0

- **Web application:** `tincviz serve` runs an HTTP server with the live map at `/`.
  The page refreshes itself, keeps serving the last good data (flagged stale) if tincd
  hiccups, and reloads when the topology changes.
- Endpoints: `/map.svg`, `/map.dot`, `/map.mmd`, `/map.txt`, `/api/network` (JSON),
  `/metrics` (Prometheus), `/healthz`. Per-request overrides via query string.
- Optional HTTP basic auth (`--auth` / `$TINCVIZ_AUTH`), response caching (`--cache`).
- `deploy/`: systemd unit; Dockerfile and compose example.

## 0.1.0

- Initial release: `live`, `config`, `dump`, `json` and `demo` commands.
- Outputs: interactive HTML, standalone SVG, Graphviz DOT, Mermaid, JSON, plain text.
- Zero runtime dependencies.
