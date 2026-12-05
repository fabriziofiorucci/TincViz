"""Self-contained interactive HTML viewer (no external assets, works offline)."""

from __future__ import annotations

import datetime as _dt
import html
import json
from typing import Optional

from .model import Network
from .render_svg import LEGEND_LABELS, legend_items, render_svg
from .traffic import has_rates, has_totals, resolve_mode

TEMPLATE = r"""<!doctype html>
<html lang="en" data-theme="__THEME__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ - tinc network</title>
<style>
:root{--bg:#0b1220;--panel:#111a2e;--line:#1f2b45;--fg:#e5e9f0;--muted:#8b97ab;--accent:#38bdf8;--up:#34d399;--down:#f87171;--unk:#7c8aa5;--link:#5b6b86;--warn:#fbbf24;--cfg:#a78bfa;--in:#22d3ee;--out:#f472b6}
[data-theme=light]{--bg:#f6f8fb;--panel:#ffffff;--line:#dde3ee;--fg:#111827;--muted:#5b6475;--accent:#0284c7;--up:#16a34a;--down:#dc2626;--unk:#64748b;--link:#94a3b8;--warn:#d97706;--cfg:#7c3aed;--in:#0891b2;--out:#db2777}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{display:flex;flex-direction:column;background:var(--bg);color:var(--fg);font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
header{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;padding:10px 16px;background:var(--panel);border-bottom:1px solid var(--line)}
header h1{font-size:16px;margin:0}
header .stats{color:var(--muted)}
.tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-left:auto}
input[type=search]{background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:6px 10px;width:200px}
button,label.chk{background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:5px 10px;cursor:pointer;font:inherit}
button:hover{border-color:var(--accent)}
label.chk{display:inline-flex;gap:6px;align-items:center}
main{flex:1;display:flex;min-height:0}
#stage{flex:1;min-width:0;position:relative}
#stage svg{display:block;width:100%;height:100%;cursor:default}
aside{width:320px;border-left:1px solid var(--line);background:var(--panel);overflow:auto;padding:14px 16px}
aside h2{margin:0 0 2px;font-size:17px}
aside .hint{color:var(--muted)}
aside dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:12px 0}
aside dt{color:var(--muted)}
aside dd{margin:0;word-break:break-word}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;border:1px solid var(--line)}
.pill.up{color:var(--up);border-color:var(--up)}.pill.down{color:var(--down);border-color:var(--down)}.pill.unknown{color:var(--unk)}
.nb{display:inline-block;margin:2px 4px 2px 0;padding:1px 8px;border-radius:6px;background:var(--bg);border:1px solid var(--line);cursor:pointer}
.nb:hover{border-color:var(--accent)}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;margin-top:18px;padding-top:12px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}
.legend span{display:inline-flex;align-items:center;gap:6px}
.sw{width:12px;height:12px;border-radius:50%;display:inline-block}
.sw.up{background:var(--up)}.sw.down{background:var(--down)}.sw.unknown{background:var(--unk)}
.sw.local{background:transparent;border:2px solid var(--accent)}
.sl{width:24px;height:0;display:inline-block;border-top:3px solid var(--link)}
.sl.oneway{border-top:3px dashed var(--warn)}.sl.configured{border-top:3px dotted var(--cfg)}
.sw.in{background:var(--in);border-radius:3px;height:5px}.sw.out{background:var(--out);border-radius:3px;height:5px}
.legend .lg-tr{display:none}body.tr-on .legend .lg-tr{display:inline-flex}
select{background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:5px 8px;font:inherit}
.talk{margin-top:14px}.talk h3{margin:0 0 6px;font-size:13px}
.talk-row{display:grid;grid-template-columns:92px 1fr;gap:2px 8px;align-items:center;padding:3px 0;cursor:pointer;border-radius:4px}
.talk-row:hover{background:var(--bg)}
.talk-row .nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.talk-row .bars{display:flex;flex-direction:column;gap:2px}
.talk-row .bar{height:5px;border-radius:3px;min-width:1px}
.talk-row .bar.in{background:var(--in)}.talk-row .bar.out{background:var(--out)}
.talk-row .val{grid-column:2;color:var(--muted);font-size:11px;margin-top:-1px}
.spark{margin:8px 0}.spark svg{width:100%;height:auto;display:block}
.spark .cap{color:var(--muted);font-size:11px}
.live{color:var(--up)}.live.warn{color:var(--warn)}
#banner{padding:8px 16px;background:var(--warn);color:#111;display:flex;gap:10px;align-items:center}
#banner button{border-color:#111;color:#111;background:transparent}
footer{padding:6px 16px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);background:var(--panel)}
@media (max-width:800px){main{flex-direction:column}aside{width:auto;max-height:40%;border-left:0;border-top:1px solid var(--line)}}
</style>
</head>
<body>
<header>
  <h1>__TITLE__</h1>
  <span class="stats">__STATS__</span>
  <span id="live-status" class="stats live" hidden></span>
  <div class="tools">
    <input id="q" type="search" placeholder="Search name, subnet, IP…" aria-label="Search">
    <label class="chk"><input type="checkbox" id="t-labels" checked> labels</label>
    <label class="chk"><input type="checkbox" id="t-sub" __SUBCHK__> subnets</label>
    <label class="chk"><input type="checkbox" id="t-w" __WCHK__> weights</label>
    <label class="chk" id="l-tr"><input type="checkbox" id="t-tr"> traffic</label>
    <select id="s-tr" title="Traffic metric"><option value="total">total</option><option value="rate">rate</option></select>
    <button id="b-theme" title="Toggle light/dark">◐ theme</button>
    <button id="b-reset" title="Reset zoom and pan">⤢ reset view</button>
    <button id="b-svg">⤓ SVG</button>
    <button id="b-png">⤓ PNG</button>
  </div>
</header>
<div id="banner" hidden></div>
<main>
  <div id="stage">__SVG__</div>
  <aside id="panel">
    <h2>__TITLE__</h2>
    <p class="hint">Drag nodes to rearrange · scroll to zoom · drag the background to pan · click a node for details · <b>Shift+click</b> a second node for the shortest path.</p>
    <div class="legend">__LEGEND__</div>
  </aside>
</main>
<footer>Generated by tincviz __VERSION__ on __GENERATED__ · source: __SOURCE__</footer>
<script type="application/json" id="tv-data">__DATA__</script>
<script>
(function(){
'use strict';
const DATA = JSON.parse(document.getElementById('tv-data').textContent);
const svg = document.querySelector('svg.tv');
const panel = document.getElementById('panel');
const pos = {}, nodeEl = {}, adj = {}, links = [];
svg.querySelectorAll('g.tv-node[data-name]').forEach(g => {
  const n = g.dataset.name; nodeEl[n] = g; pos[n] = {x:+g.dataset.x, y:+g.dataset.y}; adj[n] = [];
});
svg.querySelectorAll('g.tv-link').forEach(g => {
  const l = {g, a:g.dataset.a, b:g.dataset.b, w:g.dataset.w === '' ? null : +g.dataset.w,
             usable:g.dataset.usable === '1', lines:g.querySelectorAll('line'), labels:g.querySelectorAll('text')};
  links.push(l); adj[l.a].push({to:l.b, l}); adj[l.b].push({to:l.a, l});
});
const vb0 = svg.viewBox.baseVal;
const orig = {x:vb0.x, y:vb0.y, w:vb0.width, h:vb0.height};
let vb = Object.assign({}, orig);
function setVB(){ svg.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`); }

function place(n){ nodeEl[n].setAttribute('transform', `translate(${pos[n].x},${pos[n].y})`); }
function updateLinks(n){
  for (const l of links) if (l.a === n || l.b === n) {
    const A = pos[l.a], B = pos[l.b];
    l.lines.forEach(e => { e.setAttribute('x1',A.x); e.setAttribute('y1',A.y); e.setAttribute('x2',B.x); e.setAttribute('y2',B.y); });
    l.labels.forEach(t => { t.setAttribute('x',(A.x+B.x)/2); t.setAttribute('y',(A.y+B.y)/2-4); });
  }
}

// ---------- selection / highlight ----------
let selected = null, touched = false, panelNode = null, panelHome = true;
function clearHL(){
  svg.classList.remove('has-hl');
  svg.querySelectorAll('.hl,.sel,.path').forEach(e => e.classList.remove('hl','sel','path'));
}
function el(tag, props, ...kids){
  const e = document.createElement(tag);
  if (props) for (const k in props) { if (k === 'class') e.className = props[k]; else e[k] = props[k]; }
  for (const k of kids) e.append(k);
  return e;
}
function fmtBytes(b){
  if (b == null) return '–';
  const u = ['B','KiB','MiB','GiB','TiB']; let i = 0;
  while (b >= 1024 && i < u.length-1){ b /= 1024; i++; }
  return (i ? b.toFixed(1) : b) + ' ' + u[i];
}
const panelLegend = panel.querySelector('.legend').cloneNode(true);

function showHome(){
  panelNode = null; panelHome = true;
  panel.replaceChildren(el('h2', {textContent: DATA.name}),
    el('p', {class:'hint', textContent:'Drag nodes to rearrange · scroll to zoom · drag the background to pan · click a node for details · Shift+click a second node for the shortest path.'}),
    ...(trOn() ? [talkers()] : []),
    panelLegend);
}
function showNode(n){
  panelNode = n; panelHome = false;
  const d = DATA.nodes[n];
  const state = d.reachable === null ? 'unknown' : (d.reachable ? 'up' : 'down');
  const label = {up:'reachable', down:'unreachable', unknown:'unknown'}[state];
  const dl = el('dl');
  const row = (k, v) => { if (v == null || v === '' || (Array.isArray(v) && !v.length)) return; dl.append(el('dt',{textContent:k}), el('dd',{}, v)); };
  row('Address', d.address ? d.address + (d.port ? ':' + d.port : '') : null);
  row('Subnets', (d.subnets||[]).join(', '));
  row('Next hop', d.local ? null : d.nexthop);
  row('Via', d.local ? null : (d.via && d.via !== n ? d.via : null));
  row('Distance', d.distance != null ? d.distance + ' hop' + (d.distance === 1 ? '' : 's') : null);
  row('Path MTU', d.pmtu);
  row('Received', d.rx_bytes != null && !d.local ? fmtBytes(d.rx_bytes) : null);
  row('Sent', d.tx_bytes != null && !d.local ? fmtBytes(d.tx_bytes) : null);
  row('Rate in', d.rx_rate != null && !d.local ? fmtRate(d.rx_rate) : null);
  row('Rate out', d.tx_rate != null && !d.local ? fmtRate(d.tx_rate) : null);
  if (d.local && trOn()) { const v = metricVals(trMode())[n]; row('Σ received', fmtV(v[0], trMode())); row('Σ sent', fmtV(v[1], trMode())); }
  row('Keys', (d.key_types||[]).join(', '));
  row('Flags', [d.tcponly ? 'TCPOnly' : '', d.indirect ? 'Indirect' : ''].filter(Boolean).join(', '));
  const spark = el('div', {class:'spark'});
  const nbs = el('div');
  adj[n].map(x => x.to).sort().forEach(m => nbs.append(el('span', {class:'nb', textContent:m, onclick:() => selectNode(m)})));
  row('Neighbours', adj[n].length ? nbs : null);
  panel.replaceChildren(
    el('h2', {textContent:n + (d.local ? '  (local)' : '')}),
    el('span', {class:'pill ' + state, textContent:label}),
    dl, spark, panelLegend);
  if (LIVE && LIVE.traffic && d.reachable !== false) drawSpark(n, spark);
}
function selectNode(n){
  clearHL(); selected = n;
  svg.classList.add('has-hl'); nodeEl[n].classList.add('hl','sel');
  for (const {to,l} of adj[n]) { nodeEl[to].classList.add('hl'); l.g.classList.add('hl'); }
  showNode(n);
}
function clearSelection(){ clearHL(); selected = null; showHome(); }

function shortestPath(src, dst){
  const dist = {}, prev = {}, done = new Set();
  for (const n in pos) dist[n] = Infinity;
  dist[src] = 0;
  for (;;){
    let u = null, best = Infinity;
    for (const n in dist) if (!done.has(n) && dist[n] < best){ best = dist[n]; u = n; }
    if (u === null || u === dst) break;
    done.add(u);
    for (const {to,l} of adj[u]) {
      if (!l.usable) continue;
      const alt = dist[u] + (l.w || 1);
      if (alt < dist[to]) { dist[to] = alt; prev[to] = {u, l}; }
    }
  }
  if (!isFinite(dist[dst])) return null;
  const nodes = [dst], ls = []; let c = dst;
  while (c !== src){ ls.push(prev[c].l); c = prev[c].u; nodes.push(c); }
  return {nodes: nodes.reverse(), links: ls, cost: dist[dst]};
}
function showPath(a, b){
  panelNode = null; panelHome = false;
  const p = shortestPath(a, b);
  clearHL(); svg.classList.add('has-hl');
  nodeEl[a].classList.add('sel'); nodeEl[b].classList.add('sel');
  if (p){
    p.nodes.forEach(n => nodeEl[n].classList.add('hl'));
    p.links.forEach(l => l.g.classList.add('hl','path'));
  } else { nodeEl[a].classList.add('hl'); nodeEl[b].classList.add('hl'); }
  const body = p
    ? [el('p', {textContent: p.nodes.join(' → ')}),
       el('p', {class:'hint', textContent: (p.nodes.length-1) + ' hop' + (p.nodes.length === 2 ? '' : 's') + ' · total weight ' + p.cost})]
    : [el('p', {textContent:'No path over bidirectional links.'})];
  panel.replaceChildren(el('h2', {textContent:'Shortest path'}), ...body, panelLegend);
}

// ---------- pointer interaction ----------
function svgPoint(e){ const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY; return pt.matrixTransform(svg.getScreenCTM().inverse()); }
let drag = null;
svg.addEventListener('pointerdown', e => {
  const g = e.target.closest('g.tv-node[data-name]');
  if (g){ const p = svgPoint(e), n = g.dataset.name;
    drag = {type:'node', n, dx:pos[n].x-p.x, dy:pos[n].y-p.y, sx:e.clientX, sy:e.clientY, moved:false, shift:e.shiftKey};
    g.style.cursor = 'grabbing';
  } else drag = {type:'pan', sx:e.clientX, sy:e.clientY, lx:e.clientX, ly:e.clientY, moved:false};
  svg.setPointerCapture(e.pointerId);
});
svg.addEventListener('pointermove', e => {
  if (!drag) return;
  if (Math.hypot(e.clientX-drag.sx, e.clientY-drag.sy) > 3) drag.moved = true;
  if (drag.type === 'node' && drag.moved){
    const p = svgPoint(e); pos[drag.n] = {x:p.x+drag.dx, y:p.y+drag.dy}; place(drag.n); updateLinks(drag.n); touched = true;
  } else if (drag.type === 'pan' && drag.moved){
    const m = svg.getScreenCTM(); vb.x -= (e.clientX-drag.lx)/m.a; vb.y -= (e.clientY-drag.ly)/m.d;
    drag.lx = e.clientX; drag.ly = e.clientY; setVB();
  }
});
svg.addEventListener('pointerup', () => {
  if (!drag) return; const d = drag; drag = null;
  if (d.type === 'node') nodeEl[d.n].style.cursor = '';
  if (d.moved) return;
  if (d.type === 'node'){
    if (d.shift && selected && selected !== d.n) showPath(selected, d.n); else selectNode(d.n);
  } else clearSelection();
});
svg.addEventListener('wheel', e => {
  e.preventDefault();
  const p = svgPoint(e), f = Math.exp(e.deltaY * 0.0015);
  const nw = vb.w * f; if (nw > orig.w * 6 || nw < orig.w / 25) return;
  vb.w = nw; vb.h *= f; vb.x = p.x - (p.x - vb.x) * f; vb.y = p.y - (p.y - vb.y) * f; setVB();
}, {passive:false});
document.addEventListener('keydown', e => { if (e.key === 'Escape') clearSelection(); });

// ---------- toolbar ----------
const $ = id => document.getElementById(id);
$('t-labels').onchange = e => svg.classList.toggle('hide-labels', !e.target.checked);
$('t-sub').onchange = e => svg.classList.toggle('hide-sub', !e.target.checked);
$('t-w').onchange = e => svg.classList.toggle('show-w', e.target.checked);
$('b-theme').onclick = () => {
  const light = !svg.classList.contains('light');
  svg.classList.toggle('light', light);
  document.documentElement.dataset.theme = light ? 'light' : 'dark';
};
$('b-reset').onclick = () => { vb = Object.assign({}, orig); setVB(); };
$('q').addEventListener('input', e => {
  const s = e.target.value.trim().toLowerCase();
  svg.querySelectorAll('.dim').forEach(x => x.classList.remove('dim'));
  if (!s) return;
  const hit = new Set();
  for (const [n,d] of Object.entries(DATA.nodes)){
    if ([n, d.address || '', ...(d.subnets || [])].join(' ').toLowerCase().includes(s)) hit.add(n);
  }
  for (const n in nodeEl) if (!hit.has(n)) nodeEl[n].classList.add('dim');
  for (const l of links) if (!(hit.has(l.a) && hit.has(l.b))) l.g.classList.add('dim');
});

const LIVE = DATA.live;

// ---------- traffic view ----------
const TR = DATA.traffic || {requested:'off', mode:null, scale:'sqrt', available:false, has_rates:false, local:null};
const SVGNS = 'http://www.w3.org/2000/svg', BAR = 64;
const trBox = $('t-tr'), trSel = $('s-tr');
function trOn(){ return trBox.checked; }
function trMode(){ return trSel.value; }
function fmtRate(bps){
  if (bps == null) return '–';
  const u = ['bit/s','kbit/s','Mbit/s','Gbit/s','Tbit/s']; let v = bps * 8, i = 0;
  while (v >= 1000 && i < u.length-1){ v /= 1000; i++; }
  return (i ? v.toFixed(1) : Math.round(v)) + ' ' + u[i];
}
function fmtV(v, mode){ return mode === 'rate' ? fmtRate(v) : fmtBytes(v); }
function scaleV(v, max){
  if (max <= 0 || v <= 0) return 0;
  const f = Math.min(v / max, 1);
  if (TR.scale === 'linear') return f;
  if (TR.scale === 'log') return Math.min(1, Math.log10(1 + v) / Math.log10(1 + max));
  return Math.sqrt(f);
}
// (received, sent) per node; a local node without counters gets the sum of the others
function metricVals(mode){
  const out = {}; let sr = 0, st = 0;
  for (const [n, d] of Object.entries(DATA.nodes)) {
    const rx = (mode === 'rate' ? d.rx_rate : d.rx_bytes) || 0, tx = (mode === 'rate' ? d.tx_rate : d.tx_bytes) || 0;
    out[n] = [rx, tx]; if (!d.local) { sr += rx; st += tx; }
  }
  for (const [n, d] of Object.entries(DATA.nodes)) if (d.local && out[n][0] + out[n][1] === 0) out[n] = [sr, st];
  return out;
}
function svgEl(tag, attrs, text){
  const e = document.createElementNS(SVGNS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  return e;
}
function haloText(cls, y, text){ const g = document.createDocumentFragment(); g.append(svgEl('text', {class:cls + ' halo', y}, text), svgEl('text', {class:cls, y}, text)); return g; }
function renderTraffic(){
  svg.querySelectorAll('.tv-traffic').forEach(e => e.remove());
  const on = trOn();
  svg.classList.toggle('show-traffic', on); document.body.classList.toggle('tr-on', on);
  if (!on) return;
  const mode = trMode(), vals = metricVals(mode);
  let max = 0;
  for (const n in vals) if (!DATA.nodes[n].local) max = Math.max(max, vals[n][0], vals[n][1]);
  for (const n in nodeEl) {
    if (DATA.nodes[n].reachable === false) continue;
    const [rx, tx] = vals[n], r = +nodeEl[n].querySelector('circle.body').getAttribute('r');
    const g = svgEl('g', {class:'tv-traffic'});
    g.append(svgEl('title', {}, n + ': ↓ ' + fmtV(rx, mode) + '  ↑ ' + fmtV(tx, mode)));
    [['tr-in', rx], ['tr-out', tx]].forEach(([cls, v], i) => {
      const y = r + 38 + i * 8, w = v > 0 ? Math.max(1.5, BAR * scaleV(v, max)) : 0;
      g.append(svgEl('rect', {class:'tr-track', x:-BAR/2, y, width:BAR, height:4, rx:2}));
      if (w > 0) g.append(svgEl('rect', {class:cls, x:-BAR/2, y, width:w, height:4, rx:2}));
    });
    g.append(haloText('tv-tt', r + 63, '↓ ' + fmtV(rx, mode) + '  ↑ ' + fmtV(tx, mode)));
    nodeEl[n].appendChild(g);
  }
}
function talkers(){
  const mode = trMode(), vals = metricVals(mode);
  const rows = Object.keys(vals).filter(n => !DATA.nodes[n].local && DATA.nodes[n].reachable !== false)
    .sort((a, b) => (vals[b][0] + vals[b][1]) - (vals[a][0] + vals[a][1])).slice(0, 12);
  let max = 0; rows.forEach(n => { max = Math.max(max, vals[n][0], vals[n][1]); });
  const box = el('div', {class:'talk'}, el('h3', {textContent:'Top talkers · ' + (mode === 'rate' ? 'current rate' : 'total since tincd start')}));
  rows.forEach(n => {
    const [rx, tx] = vals[n], bar = (cls, v) => { const b = el('div', {class:'bar ' + cls}); b.style.width = (scaleV(v, max) * 100).toFixed(1) + '%'; return b; };
    const row = el('div', {class:'talk-row', onclick:() => selectNode(n)},
      el('div', {class:'nm', textContent:n}), el('div', {class:'bars'}, bar('in', rx), bar('out', tx)),
      el('div', {class:'val', textContent:'↓ ' + fmtV(rx, mode) + '   ↑ ' + fmtV(tx, mode)}));
    box.append(row);
  });
  const who = TR.local ? ' as seen by ' + TR.local : '';
  box.append(el('p', {class:'hint', textContent:'Traffic exchanged with each node' + who + '. Traffic between two other nodes is not visible from here.'}));
  return box;
}
async function drawSpark(n, host){
  try {
    const r = await fetch(LIVE.traffic + '?node=' + encodeURIComponent(n), {cache:'no-store'});
    if (!r.ok) return;
    const pts = (await r.json()).history || [];
    if (pts.length < 2 || panelNode !== n) return;
    const W = 280, H = 64, t0 = pts[0][0], t1 = pts[pts.length-1][0] || t0 + 1;
    let max = 0; pts.forEach(p => { max = Math.max(max, p[1], p[2]); });
    if (max <= 0) max = 1;
    const line = (i, cls) => svgEl('polyline', {class:cls, fill:'none', 'stroke-width':1.8, stroke:'var(--' + cls + ')',
      points: pts.map(p => ((p[0]-t0)/(t1-t0||1)*W).toFixed(1) + ',' + (H - 4 - p[i]/max*(H-8)).toFixed(1)).join(' ')});
    const s = svgEl('svg', {viewBox:'0 0 ' + W + ' ' + H, preserveAspectRatio:'none'});
    s.append(svgEl('rect', {width:W, height:H, rx:4, fill:'var(--bg)', stroke:'var(--line)'}), line(1, 'in'), line(2, 'out'));
    host.replaceChildren(el('div', {class:'cap', textContent:'Rate over the last ' + Math.round(t1 - t0) + ' s · peak ' + fmtRate(max) + ' · ↓ in / ↑ out'}), s);
  } catch (e) {}
}
function trChanged(){ renderTraffic(); if (panelHome) showHome(); else if (panelNode) showNode(panelNode); }
let trTouched = false;
trBox.onchange = () => { trTouched = true; trChanged(); }; trSel.onchange = trChanged;
(function initTraffic(){
  const show = TR.available || !!LIVE;
  $('l-tr').hidden = !show; trSel.hidden = !show || !(TR.has_rates || LIVE);
  trSel.value = TR.mode === 'rate' ? 'rate' : 'total';
  trBox.checked = !!TR.mode && TR.requested !== 'off';
  renderTraffic(); if (trBox.checked) showHome();
})();

// ---------- live updates (only when served by `tincviz serve`) ----------
if (LIVE) {
  const st = $('live-status'), banner = $('banner');
  st.hidden = false; st.textContent = '● live';
  const nodesOf = d => Array.isArray(d.nodes) ? Object.fromEntries(d.nodes.map(n => [n.name, n])) : d.nodes;
  const sig = (nodes, ls) => JSON.stringify([
    Object.keys(nodes).sort().map(n => { const x = nodes[n]; return [n, x.reachable, x.local, x.address, x.port, (x.subnets||[]).join(',')]; }),
    ls.map(l => [l.a, l.b, l.a_to_b, l.b_to_a, l.weight, l.kind]).sort()]);
  const base = sig(DATA.nodes, DATA.links);
  async function poll(){
    try {
      const r = await fetch(LIVE.api, {cache:'no-store'});
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const j = await r.json(), nodes = nodesOf(j);
      if (sig(nodes, j.links) !== base) {
        if (!touched && !selected) { location.reload(); return; }
        banner.hidden = false;
        banner.replaceChildren('The network has changed. ', el('button', {textContent:'Reload', onclick:() => location.reload()}));
      } else {
        for (const n in nodes) if (DATA.nodes[n]) Object.assign(DATA.nodes[n], nodes[n]);
        const ratesNow = Object.values(DATA.nodes).some(d => d.rx_rate != null || d.tx_rate != null);
        if (ratesNow && !TR.has_rates) { TR.has_rates = true; trSel.hidden = false; if (TR.requested !== 'total' && TR.requested !== 'off') trSel.value = 'rate'; }
        if (TR.requested !== 'off' && !trBox.checked && !trTouched && Object.values(DATA.nodes).some(d => (d.rx_bytes||0) + (d.tx_bytes||0) > 0)) { trBox.checked = true; }
        renderTraffic();
        if (panelHome) showHome(); else if (panelNode) showNode(panelNode);
      }
      const when = new Date(j.generated * 1000).toLocaleTimeString();
      st.className = 'stats live' + (j.stale ? ' warn' : '');
      st.textContent = j.stale ? '⚠ stale data (' + j.error + ') · last good ' + when : '● live · updated ' + when;
    } catch (e) {
      st.className = 'stats live warn'; st.textContent = '⚠ server unreachable';
    }
  }
  setInterval(poll, Math.max(1, LIVE.refresh) * 1000);
}

function serialise(){
  const c = svg.cloneNode(true);
  c.setAttribute('viewBox', `${orig.x} ${orig.y} ${orig.w} ${orig.h}`);
  c.setAttribute('width', orig.w); c.setAttribute('height', orig.h);
  c.querySelectorAll('.dim').forEach(x => x.classList.remove('dim'));
  return new XMLSerializer().serializeToString(c);
}
function download(name, blob){
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
const base = (DATA.name || 'tinc').replace(/\W+/g, '-');
$('b-svg').onclick = () => download(base + '.svg', new Blob([serialise()], {type:'image/svg+xml'}));
$('b-png').onclick = () => {
  const url = URL.createObjectURL(new Blob([serialise()], {type:'image/svg+xml;charset=utf-8'}));
  const img = new Image();
  img.onload = () => {
    const cv = document.createElement('canvas'); cv.width = orig.w * 2; cv.height = orig.h * 2;
    const ctx = cv.getContext('2d'); ctx.fillStyle = getComputedStyle(svg).backgroundColor; ctx.fillRect(0,0,cv.width,cv.height);
    ctx.drawImage(img, 0, 0, cv.width, cv.height);
    cv.toBlob(b => download(base + '.png', b)); URL.revokeObjectURL(url);
  };
  img.src = url;
};
})();
</script>
</body>
</html>
"""


def _legend_html(net: Network) -> str:
    parts = []
    for kind, key in legend_items(net):
        sw = f'<i class="sw {key}"></i>' if kind == "node" else f'<i class="sl {key}"></i>'
        parts.append(f"<span>{sw}{html.escape(LEGEND_LABELS[key])}</span>")
    for key in ("in", "out"):  # shown only while the traffic view is on (CSS)
        parts.append(f'<span class="lg-tr"><i class="sw {key}"></i>{html.escape(LEGEND_LABELS[key])}</span>')
    return "".join(parts)


def render_html(
    net: Network,
    *,
    layout: str = "spring",
    seed: int = 1,
    title: Optional[str] = None,
    theme: str = "dark",
    labels: bool = True,
    subnets: bool = True,
    weights: bool = False,
    live: Optional[dict] = None,
    traffic: Optional[str] = "auto",
    traffic_scale: str = "sqrt",
) -> str:
    from . import __version__

    title = title or net.name
    st = net.stats()
    stats = f'{st["nodes"]} nodes · {st["links"]} links'
    if st["down"]:
        stats += f' · {st["down"]} unreachable'
    if st["oneway"]:
        stats += f' · {st["oneway"]} one-directional'
    svg = render_svg(
        net, layout=layout, seed=seed, title=title, theme=theme,
        labels=labels, subnets=subnets, weights=weights, standalone=False,
        traffic="off",
    )
    data = (
        json.dumps(
            {
                "name": title,
                "mode": net.mode,
                "nodes": {n.name: n.to_dict() for n in net.sorted_nodes()},
                "links": [l.to_dict() for l in net.sorted_links()],
                "live": live,
                "traffic": {
                    "requested": traffic or "auto",
                    "mode": resolve_mode(net, traffic),
                    "scale": traffic_scale,
                    "available": has_totals(net) or has_rates(net),
                    "has_rates": has_rates(net),
                    "local": (net.local_node.name if net.local_node else None),
                },
            },
            ensure_ascii=True,
        )
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    repl = {
        "__THEME__": theme,
        "__TITLE__": html.escape(title),
        "__STATS__": html.escape(stats),
        "__SUBCHK__": "checked" if subnets else "",
        "__WCHK__": "checked" if weights else "",
        "__LEGEND__": _legend_html(net),
        "__VERSION__": __version__,
        "__GENERATED__": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "__SOURCE__": html.escape(net.source),
    }
    page = TEMPLATE
    for k, v in repl.items():
        page = page.replace(k, v)
    # SVG and JSON go in last so their content can't be mangled by the substitutions above
    return page.replace("__SVG__", svg).replace("__DATA__", data)
