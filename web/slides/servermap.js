// Cluster map slide: the 83rr control page's Map tab for the wall. One hexagon per pod, grouped by namespace, in the
// control page's honeycomb (web/hexmap.js, ported from it), cycling through its colour modes every few seconds
// (Memory, CPU, Network, Health, Restarts, Since deploy) with the fills cross-fading. The mode's name, what it means
// and its heat legend are big enough to read across the room; the side list calls out the top pods for the mode, and
// the top one gets a white outline in the honeycomb.
// Data: source "servermap" (control page /api/map via probe-map.sh, ~30 s old at most). Options: modeSeconds (6).
// No timers of its own: the slideshow's once-a-second tick drives the modes, and it stops when the slide goes.
import { esc, headerHtml, tickHeader } from "../lib.js";
import { MODES, STATUS, NO_DATA, HEAT, FRESH, HEALTH_WORD, sortedNamespaces, fit, hexPoints, scaleFor, tileRgb, glows,
  ranked, valueOf, fmt, valueAt, bytes, cores, podLabel } from "../hexmap.js";

const CSS = `
.hm-slide { height: 100%; display: flex; flex-direction: column; }
.hm-bar { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) auto; gap: 2.4vw; align-items: center; margin-bottom: 2vh; }
.hm-mode .name { font-size: 6.4vh; font-weight: 650; letter-spacing: -.02em; line-height: 1; }
.hm-mode .what { font-size: 2.2vh; color: var(--muted); margin-top: 1vh; line-height: 1.3; }
.hm-legend { font-size: 2.2vh; color: var(--muted); font-variant-numeric: tabular-nums; }
.hm-ramp { height: 2.6vh; border-radius: 1.3vh; }
.hm-ticks { display: flex; justify-content: space-between; margin-top: .8vh; color: var(--text); font-size: 2.4vh; }
.hm-ticks span:nth-child(2) { color: var(--muted); }
.hm-legend .hm-extra { margin-top: .9vh; font-size: 1.8vh; color: var(--faint); display: flex; gap: 1.4vw; align-items: center; }
.hm-sw { display: inline-block; width: 2.2vh; height: 2.2vh; border-radius: .5vh; vertical-align: -.35vh; margin-right: .5vw; }
.hm-sw.nodata { background: ${NO_DATA}; border: 1px dashed #4a515c; }
.hm-health { display: grid; grid-template-columns: repeat(2, auto); gap: 1.2vh 2.4vw; justify-content: start; font-size: 2.6vh; color: var(--text); }
.hm-health b { font-weight: 600; margin-left: .4vw; font-variant-numeric: tabular-nums; }
.hm-pips { display: grid; grid-template-columns: repeat(3, auto); gap: .8vh 1.4vw; font-size: 1.8vh; text-transform: uppercase; letter-spacing: .08em; color: var(--faint); }
.hm-pips span { position: relative; padding-bottom: .6vh; white-space: nowrap; }
.hm-pips span.on { color: var(--text); }
.hm-pips span.on::after { content: ""; position: absolute; left: 0; bottom: 0; height: .35vh; border-radius: .2vh; background: var(--accent);
  animation: hm-progress var(--hm-dur, 6s) linear forwards; }
@keyframes hm-progress { from { width: 0; } to { width: 100%; } }
.hm-body { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) 23vw; gap: 2vw; }
.hm-comb { position: relative; min-height: 0; }
.hm-comb svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
.hm-comb .hex { stroke: rgb(255 255 255 / 7%); stroke-width: 1; transition: fill 1.4s ease, stroke .6s ease; }
.hm-comb .hex.nodata { stroke: #4a515c; stroke-dasharray: 3 2; }
.hm-comb .hex.done { opacity: .55; }
.hm-comb .hex.top { stroke: #fff; stroke-width: 4; }
.hm-comb .hatch { transition: opacity 1s ease; }
.hm-comb .alarm { fill: #d03b3b; stroke: #0d1015; stroke-width: 2; animation: hm-alarm 1.6s ease-in-out infinite; transition: opacity .6s; }
@keyframes hm-alarm { 0%, 100% { opacity: 1; } 50% { opacity: .35; } }
.hm-comb .ns { fill: var(--text); font-weight: 600; }
.hm-comb .nsub { fill: var(--faint); }
.hm-comb .warnmark { fill: var(--warn); }
.hm-side h3 { margin-bottom: 1.6vh; }
.hm-side ol { list-style: none; margin: 0; padding: 0; }
.hm-side li { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: .8vw; align-items: center; font-size: 2.3vh; padding: .95vh 0; border-bottom: 1px solid var(--line); }
.hm-side li:last-child { border-bottom: 0; }
.hm-side li .n { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hm-side li .n small { color: var(--faint); font-size: 1.8vh; }
.hm-side li .v { font-variant-numeric: tabular-nums; color: var(--text); font-weight: 500; }
.hm-side li:first-child { font-size: 2.8vh; }
.hm-side .empty { color: var(--muted); font-size: 2.3vh; }
.hm-note { color: var(--warn); }
`;

const FONT = '-apple-system, "SF Pro Display", "Helvetica Neue", Helvetica, Arial, sans-serif';
const rgb = c => `rgb(${c.join(",")})`;
let measureCtx = null;
function textWidth(text, px, weight = 600) {
  measureCtx ||= document.createElement("canvas").getContext("2d");
  measureCtx.font = `${weight} ${px}px ${FONT}`;
  return measureCtx.measureText(text).width;
}

function subtitle(slide, d) {
  const t = d.totals, parts = [slide.subtitle || "83rr-poweredge", `${t.pods} pods · ${t.namespaces} namespaces`];
  if (d.metricsAvailable) parts.push(`${bytes(t.mem)} memory · ${cores(t.cpu)} cores`);
  if (d.fixture) parts.push("Sample data");
  return parts.join(" · ");
}

export async function render(el, d, slide) {
  if (!document.getElementById("css-hm")) document.head.insertAdjacentHTML("beforeend", `<style id="css-hm">${CSS}</style>`);
  const modeMs = (slide.options?.modeSeconds || 6) * 1000;
  const stale = d.stale ? `<span class="hm-note">${d.age != null ? `map from ${Math.max(1, Math.round(d.age / 60))} min ago` : "map unavailable"} (stale)</span>` : "";
  el.innerHTML = `<div class="hm-slide">${headerHtml({ ...slide, subtitle: subtitle(slide, d) })}
    <div class="hm-bar">
      <div class="hm-mode"><div class="name"></div><div class="what"></div></div>
      <div class="hm-legend"></div>
      <div class="hm-pips">${MODES.map(m => `<span data-m="${m.key}">${m.label}</span>`).join("")}</div>
    </div>
    <div class="hm-body"><div class="hm-comb"></div>
      <div class="card hm-side"><h3><span class="title"></span><span class="sub">${stale}</span></h3><ol></ol></div></div>
  </div>`;
  tickHeader(el);

  // ---- honeycomb: one SVG in pixel units, sized to the space left over
  const comb = el.querySelector(".hm-comb");
  const box = comb.getBoundingClientRect();
  const W = Math.max(200, box.width), H = Math.max(200, box.height);
  const nsPx = Math.round(innerHeight * 0.017), subPx = Math.round(innerHeight * 0.0135);
  const namespaces = sortedNamespaces(d);
  // Captions first: a namespace's slot is as wide as its hexagons or either caption line, whichever is wider.
  const captions = new Map(namespaces.map(ns => {
    const unhealthy = ns.pods.filter(p => p.health === "bad" || p.health === "warn").length;
    const mem = ns.pods.reduce((s, p) => s + (p.mem || 0), 0);
    const sub = unhealthy ? `${unhealthy} need${unhealthy === 1 ? "s" : ""} attention`
      : `${ns.pods.length} pod${ns.pods.length === 1 ? "" : "s"}${mem ? ` · ${bytes(mem)}` : ""}${ns.alerts ? ` · ⚠ ${ns.alerts}` : ""}`;
    return [ns.name, { sub, warn: !!unhealthy, w: Math.max(textWidth(ns.name, nsPx), textWidth(sub, subPx, 400)) }];
  }));
  const layout = fit(namespaces, W, H, size => ({
    gapX: Math.max(16, size * 0.7), gapY: Math.max(8, size * 0.35), captionH: nsPx * 1.25 + subPx * 1.35 + 6,
    textWidth: name => captions.get(name).w,
  }), 6, Math.round(innerHeight * 0.05));
  const size = layout.size, off = Math.max(0, (H - layout.height) / 2);
  const tiles = [];
  let svg = `<svg viewBox="0 ${-off} ${W} ${H}" preserveAspectRatio="xMidYMin meet">
    <defs><filter id="hm-glow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="${Math.max(3, size / 6)}" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
    <pattern id="hm-hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <line x1="0" y1="0" x2="0" y2="7" stroke="rgba(13,16,21,0.6)" stroke-width="2.5"/></pattern></defs>`;
  for (const c of layout.clusters) {
    for (const cell of c.cells) {
      const i = tiles.length, pts = hexPoints(cell.cx, cell.cy, size * 0.9);
      tiles.push({ pod: cell.pod, ns: c.ns.name, cx: cell.cx, cy: cell.cy });
      svg += `<g data-i="${i}"><polygon class="hex${cell.pod.health === "done" ? " done" : ""}" points="${pts}"/>`
        + (cell.pod.hostNet ? `<polygon class="hatch" points="${pts}" fill="url(#hm-hatch)" opacity="0"/>` : "")
        + (cell.pod.health === "bad" ? `<circle class="alarm" cx="${cell.cx}" cy="${cell.cy}" r="${size * 0.22}"/>` : "") + `</g>`;
    }
    const cap = captions.get(c.ns.name), cx = c.x + c.w / 2, y1 = c.hexBottom + nsPx * 1.05;
    svg += `<text class="ns" x="${cx}" y="${y1}" text-anchor="middle" font-size="${nsPx}">${esc(c.ns.name)}</text>
      <text class="nsub${cap.warn ? " warnmark" : ""}" x="${cx}" y="${y1 + subPx * 1.35}" text-anchor="middle" font-size="${subPx}">${esc(cap.sub)}</text>`;
  }
  svg += `</svg>`;
  comb.innerHTML = svg;
  const groups = [...comb.querySelectorAll("g[data-i]")];

  // ---- one colour mode
  const legend = el.querySelector(".hm-legend"), side = el.querySelector(".hm-side ol");
  function show(key) {
    const mode = MODES.find(m => m.key === key), scale = scaleFor(d, key);
    el.querySelector(".hm-mode .name").textContent = mode.label;
    el.querySelector(".hm-mode .what").textContent = mode.what;
    el.querySelectorAll(".hm-pips span").forEach(s => {
      const on = s.dataset.m === key;
      s.classList.remove("on");
      if (on) { s.style.setProperty("--hm-dur", `${modeMs}ms`); void s.offsetWidth; s.classList.add("on"); }   // restart the bar
    });
    if (key === "health") {
      const h = d.totals.health;
      legend.innerHTML = `<div class="hm-health">${["ok", "warn", "bad", "done"].map(k =>
        `<span><i class="hm-sw" style="background:${STATUS[k]}"></i>${HEALTH_WORD[k]}<b>${h[k] || 0}</b></span>`).join("")}</div>`;
    } else {
      const ramp = key === "deploy" ? FRESH : HEAT;
      legend.innerHTML = `<div class="hm-ramp" style="background:linear-gradient(90deg, ${ramp.join(", ")})"></div>
        <div class="hm-ticks">${[0, 0.5, 1].map(t => `<span>${fmt(valueAt(t, scale), key)}</span>`).join("")}</div>
        <div class="hm-extra"><span><i class="hm-sw nodata"></i>no data</span>${key === "network" && tiles.some(t => t.pod.hostNet)
          ? `<span><i class="hm-sw" style="background:repeating-linear-gradient(45deg, ${HEAT[6]} 0 4px, #0d1015 4px 7px)"></i>host network (node-wide)</span>` : ""}</div>`;
    }
    const top = ranked(d, key, 8);
    groups.forEach((g, i) => {
      const p = tiles[i].pod, c = tileRgb(p, key, scale), hex = g.firstElementChild;
      hex.style.fill = rgb(c);
      hex.classList.toggle("nodata", key !== "health" && valueOf(p, key) == null);
      hex.classList.toggle("top", p === top[0]);
      if (glows(p, key, scale)) hex.setAttribute("filter", "url(#hm-glow)"); else hex.removeAttribute("filter");
      g.querySelector(".hatch")?.setAttribute("opacity", key === "network" ? "1" : "0");
      const alarm = g.querySelector(".alarm");
      if (alarm) alarm.style.opacity = key === "health" ? "0" : "1";
    });
    el.querySelector(".hm-side .title").textContent = key === "health" ? "Needs attention" : key === "deploy" ? "Most recently deployed"
      : key === "restarts" ? "Most restarts" : `Biggest by ${mode.label.toLowerCase()}`;
    side.innerHTML = top.length ? top.map(p => {
      const ns = tiles.find(t => t.pod === p)?.ns, l = podLabel(p, ns);
      return `<li><i class="hm-sw" style="background:${rgb(tileRgb(p, key, scale))}"></i>
        <span class="n">${esc(l.main)}${key === "health" && p.status ? ` <small>· ${esc(p.status)}</small>` : l.sub ? ` <small>· ${esc(l.sub)}</small>` : ""}</span>
        <span class="v">${key === "health" ? HEALTH_WORD[p.health] : fmt(valueOf(p, key), key)}${key === "network" && p.hostNet ? " *" : ""}</span></li>`;
    }).join("") : `<div class="empty">${key === "health" ? "Every pod is healthy." : key === "restarts" ? "No restarts." : "No data yet."}</div>`;
  }

  // ?mode=<key> pins a mode (previews and screenshots); otherwise cycle from Memory.
  const pinned = new URLSearchParams(location.search).get("mode");
  const start = Math.max(0, MODES.findIndex(m => m.key === pinned));
  let shown = -1;
  const t0 = performance.now();
  const step = () => {
    const i = pinned ? start : (start + Math.floor((performance.now() - t0) / modeMs)) % MODES.length;
    if (i !== shown) { shown = i; show(MODES[i].key); }
  };
  step();
  return { tick: () => { tickHeader(el); step(); } };
}
