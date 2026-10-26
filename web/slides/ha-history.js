// Home Assistant history slide: a multi-series line chart over the last N hours, with night shading,
// and a "now" column (current value, low and high) that doubles as the legend.
// Data: source "ha_history" -> { start, end, bucketSeconds, unit, nights: [[t0,t1]], series: [{label, values, now, min, max}] }
// Colors: the categorical series slots --s1..--s8 in fixed order (validated on the panel surface).
import { esc, headerHtml, tickHeader } from "../lib.js";

const CSS = `
.hh-slide { height: 100%; display: flex; flex-direction: column; }
.hh-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 1fr 22vw; gap: 2.2vw; }
.hh-chart { padding: 2.4vh 1.6vw 1.6vh; }
.hh-chart svg { width: 100%; flex: 1; display: block; }
.hh-chart .axis { fill: var(--muted); font-size: 22px; font-variant-numeric: tabular-nums; }
.hh-chart .grid { stroke: var(--line); stroke-width: 1; }
.hh-chart .night { fill: #ffffff; fill-opacity: .05; }
.hh-chart .nightlabel { fill: var(--faint); font-size: 13px; letter-spacing: .08em; text-transform: uppercase; }
.hh-chart .line { fill: none; stroke-width: 3; stroke-linejoin: round; stroke-linecap: round; }
.hh-chart .end { stroke: var(--panel); stroke-width: 2; }
.hh-now { gap: 1.1vh; padding: 2.2vh 1.4vw; }
.hh-row { display: grid; grid-template-columns: 1.2vh 1fr auto; column-gap: .8vw; align-items: baseline; padding: .9vh 0; border-bottom: 1px solid var(--line); }
.hh-row:last-child { border-bottom: 0; }
.hh-sw { width: 1.2vh; height: 1.2vh; border-radius: 50%; align-self: center; }
.hh-name { font-size: 2.3vh; color: var(--text); }
.hh-val { font-size: 3.6vh; font-weight: 500; font-variant-numeric: tabular-nums; text-align: right; }
.hh-range { grid-column: 2 / 4; font-size: 1.6vh; color: var(--faint); font-variant-numeric: tabular-nums; }
`;

const fmtHour = t => { const d = new Date(t * 1000), h = d.getHours(); return h === 0 ? "12 AM" : h === 12 ? "Noon" : `${(h + 11) % 12 + 1} ${h < 12 ? "AM" : "PM"}`; };

export async function render(el, data, slide) {
  if (!document.getElementById("css-hh")) document.head.insertAdjacentHTML("beforeend", `<style id="css-hh">${CSS}</style>`);
  const unit = data.unit || "", series = data.series || [];
  const color = i => `var(--s${(i % 8) + 1})`;
  const fmt = v => v == null ? "—" : `${Math.round(v)}${unit.startsWith("°") ? "°" : " " + unit}`;
  el.innerHTML = `<div class="hh-slide">${headerHtml(slide)}
    <div class="hh-body">
      <div class="card hh-chart"><h3>${esc(slide.options?.chartLabel || "History")} <span class="sub">${unit ? esc(unit) + " · " : ""}${slide.options?.nightShading ? "shaded = night" : ""}</span></h3><svg></svg></div>
      <div class="card hh-now"><h3>Now <span class="sub">24 h low – high</span></h3>
        ${series.map((s, i) => `<div class="hh-row"><span class="hh-sw" style="background:${color(i)}"></span>
          <span class="hh-name">${esc(s.label)}</span><span class="hh-val">${fmt(s.now)}</span>
          <span class="hh-range">${fmt(s.min)} – ${fmt(s.max)}</span></div>`).join("")}
      </div>
    </div></div>`;
  tickHeader(el);
  drawChart(el.querySelector(".hh-chart svg"), data, color);
  return { tick: () => tickHeader(el) };
}

function drawChart(svg, data, color) {
  const W = Math.max(400, svg.clientWidth || svg.getBoundingClientRect().width), H = Math.max(200, svg.clientHeight || svg.getBoundingClientRect().height);
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const pad = { l: 70, r: 22, t: 14, b: 40 };
  const all = data.series.flatMap(s => s.values).filter(v => v != null);
  if (!all.length) { svg.innerHTML = `<text x="${W / 2}" y="${H / 2}" class="axis" text-anchor="middle">No data</text>`; return; }
  const step = 5, lo = Math.floor((Math.min(...all) - 1) / step) * step, hi = Math.ceil((Math.max(...all) + 1) / step) * step;
  const t0 = data.start, t1 = data.end, bs = data.bucketSeconds;
  const x = t => pad.l + (t - t0) / (t1 - t0) * (W - pad.l - pad.r);
  const y = v => pad.t + (hi - v) / (hi - lo) * (H - pad.t - pad.b);
  let g = "";
  for (const [a, b] of data.nights || []) {
    g += `<rect class="night" x="${x(a)}" y="${pad.t}" width="${Math.max(0, x(b) - x(a))}" height="${H - pad.t - pad.b}"/>`;
  }
  for (let v = lo; v <= hi; v += step) {
    g += `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/><text class="axis" x="${pad.l - 12}" y="${y(v) + 7}" text-anchor="end">${v}°</text>`;
  }
  // x ticks every 3 local hours, on the hour
  const firstHour = new Date(t0 * 1000); firstHour.setMinutes(0, 0, 0); firstHour.setHours(firstHour.getHours() + 1);
  while (firstHour.getHours() % 3) firstHour.setHours(firstHour.getHours() + 1);
  for (let t = firstHour.getTime() / 1000; t <= t1 - 1800; t += 10800) {
    g += `<line class="grid" x1="${x(t)}" x2="${x(t)}" y1="${H - pad.b}" y2="${H - pad.b + 5}"/><text class="axis" x="${x(t)}" y="${H - 8}" text-anchor="middle">${fmtHour(t)}</text>`;
  }
  data.series.forEach((s, i) => {
    let d = "", pen = false, last = null;
    s.values.forEach((v, k) => {
      if (v == null) { pen = false; return; }
      const px = x(t0 + k * bs), py = y(v);
      d += `${pen ? "L" : "M"}${px.toFixed(1)},${py.toFixed(1)}`; pen = true; last = [px, py];
    });
    if (d) g += `<path class="line" d="${d}" stroke="${color(i)}"/>`;
    if (last) g += `<circle class="end" cx="${last[0]}" cy="${last[1]}" r="7" fill="${color(i)}"/>`;
  });
  svg.innerHTML = g;
}
