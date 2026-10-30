// Home Assistant timeline slide: on/off history (locks, motion, occupancy) as one row per entity over the
// last N hours, like HA's History view but grouped and calmer. Colored = the "active" state (unlocked,
// motion, occupied); the thin track is the resting state; hatched = unavailable. Night is shaded.
// Data: source "ha_timeline" -> { start, end, nights: [[t0,t1]], groups: [{label, rows: [{label, spans: [[t0,t1,state]], state, events, activeMinutes}]}] }
// Colors: one categorical slot per group, in fixed order (--s1, --s2, ...), or options.groups[i].color.
import { esc, headerHtml, tickHeader } from "../lib.js";

const CSS = `
.tl-slide { height: 100%; display: flex; flex-direction: column; }
.tl-card { flex: 1; min-height: 0; padding: 2.4vh 1.6vw 1.6vh; }
.tl-card svg { width: 100%; flex: 1; display: block; }
.tl-card .axis { fill: var(--muted); font-size: 22px; font-variant-numeric: tabular-nums; }
.tl-card .grid { stroke: var(--line); stroke-width: 1; }
.tl-card .night { fill: #ffffff; fill-opacity: .05; }
.tl-card .track { stroke: var(--line); stroke-width: 2; }
.tl-card .group { fill: var(--muted); font-size: 19px; font-weight: 600; letter-spacing: .1em; text-transform: uppercase; }
.tl-card .name { fill: var(--text); font-size: 25px; }
.tl-card .state { font-size: 22px; font-variant-numeric: tabular-nums; }
.tl-card .state.on { fill: var(--text); font-weight: 600; }
.tl-card .state.off { fill: var(--faint); }
.tl-card .count { fill: var(--faint); font-size: 18px; font-variant-numeric: tabular-nums; }
.tl-card .nowline { stroke: var(--muted); stroke-width: 2; stroke-dasharray: 3 5; }
.tl-key { display: flex; gap: 1.6vw; font-size: 1.8vh; color: var(--muted); text-transform: none; letter-spacing: 0; font-weight: 400; }
.tl-key span { display: inline-flex; align-items: center; gap: .5vw; }
.tl-key i { width: 2.2vh; height: 1vh; border-radius: .5vh; display: inline-block; }
`;

const ACTIVE = new Set(["on", "unlocked", "open", "home", "detected", "playing"]);
const WORDS = { on: "Active", off: "Clear", unlocked: "Unlocked", locked: "Locked", home: "Home", not_home: "Away",
  open: "Open", closed: "Closed", unavailable: "Offline", unknown: "Unknown" };
const fmtHour = t => { const d = new Date(t * 1000), h = d.getHours(); return h === 0 ? "12 AM" : h === 12 ? "Noon" : `${(h + 11) % 12 + 1} ${h < 12 ? "AM" : "PM"}`; };

export async function render(el, data, slide) {
  if (!document.getElementById("css-tl")) document.head.insertAdjacentHTML("beforeend", `<style id="css-tl">${CSS}</style>`);
  const opts = slide.options || {};
  const color = gi => opts.groups?.[gi]?.color || `var(--s${(gi % 8) + 1})`;
  const words = gi => ({ ...WORDS, ...(opts.groups?.[gi]?.words || {}) });
  const hours = Math.round((data.end - data.start) / 3600);
  el.innerHTML = `<div class="tl-slide">${headerHtml(slide)}
    <div class="card tl-card"><h3>Last ${hours} hours
      <span class="tl-key">${data.groups.map((g, gi) => `<span><i style="background:${color(gi)}"></i>${esc(opts.groups?.[gi]?.activeLabel || g.label)}</span>`).join("")}
      ${opts.nightShading ? `<span><i style="background:#ffffff14;border:1px solid var(--line)"></i>Night</span>` : ""}</span></h3>
      <svg></svg></div></div>`;
  tickHeader(el);
  draw(el.querySelector(".tl-card svg"), data, color, words);
  return { tick: () => tickHeader(el) };
}

function draw(svg, data, color, words) {
  const W = Math.max(600, svg.clientWidth || svg.getBoundingClientRect().width), H = Math.max(300, svg.clientHeight || svg.getBoundingClientRect().height);
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const pad = { l: 300, r: 210, t: 6, b: 40 };
  const nRows = data.groups.reduce((n, g) => n + g.rows.length, 0), nGroups = data.groups.length;
  const groupGap = 46, rowH = Math.min(64, (H - pad.t - pad.b - nGroups * groupGap) / Math.max(1, nRows));
  const barH = Math.max(10, Math.round(rowH * 0.46));
  const t0 = data.start, t1 = data.end, plotW = W - pad.l - pad.r;
  const x = t => pad.l + (t - t0) / (t1 - t0) * plotW;
  const bottom = pad.t + nGroups * groupGap + nRows * rowH;
  let g = "";
  for (const [a, b] of data.nights || []) g += `<rect class="night" x="${x(a)}" y="${pad.t}" width="${Math.max(0, x(b) - x(a))}" height="${bottom - pad.t}"/>`;
  // hour ticks every 2 local hours
  const h0 = new Date(t0 * 1000); h0.setMinutes(0, 0, 0); h0.setHours(h0.getHours() + 1);
  while (h0.getHours() % 2) h0.setHours(h0.getHours() + 1);
  for (let t = h0.getTime() / 1000; t <= t1 - 1200; t += 7200) {
    g += `<line class="grid" x1="${x(t)}" x2="${x(t)}" y1="${pad.t}" y2="${bottom + 6}"/><text class="axis" x="${x(t)}" y="${bottom + 32}" text-anchor="middle">${fmtHour(t)}</text>`;
  }
  let y = pad.t;
  data.groups.forEach((grp, gi) => {
    y += groupGap;
    g += `<text class="group" x="0" y="${y - 14}">${esc(grp.label)}</text>`;
    const w = words(gi);
    for (const r of grp.rows) {
      const cy = y + rowH / 2;
      g += `<text class="name" x="0" y="${cy + 9}">${esc(r.label)}</text>`;
      g += `<line class="track" x1="${pad.l}" x2="${pad.l + plotW}" y1="${cy}" y2="${cy}"/>`;
      for (const [a, b, s] of r.spans) {
        if (!ACTIVE.has(s) && s !== "unavailable") continue;
        const xa = x(a), wd = Math.max(4, x(b) - xa);   // short motion blips stay visible
        const fill = s === "unavailable" ? "url(#tl-hatch)" : color(gi);
        g += `<rect x="${xa.toFixed(1)}" y="${cy - barH / 2}" width="${wd.toFixed(1)}" height="${barH}" rx="${Math.min(4, wd / 2)}" fill="${fill}"/>`;
      }
      const on = ACTIVE.has(r.state);
      g += `<text class="state ${on ? "on" : "off"}" x="${W - pad.r + 24}" y="${cy + 2}">${esc(w[r.state] || r.state || "—")}</text>`;
      g += `<text class="count" x="${W - pad.r + 24}" y="${cy + 24}">${r.events ? `${r.events}× · ${r.activeMinutes < 90 ? r.activeMinutes + " min" : (r.activeMinutes / 60).toFixed(1) + " h"}` : "quiet"}</text>`;
      y += rowH;
    }
  });
  g += `<line class="nowline" x1="${x(t1)}" x2="${x(t1)}" y1="${pad.t}" y2="${bottom}"/>`;
  svg.innerHTML = `<defs><pattern id="tl-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
    <line x1="0" y1="0" x2="0" y2="8" stroke="var(--faint)" stroke-width="3"/></pattern></defs>` + g;
}
