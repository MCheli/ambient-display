// Server slide: 83rr-poweredge at a glance, a calmer take on the Grafana "Infrastructure Overview" board.
// Four headline numbers, CPU and memory over the last 6 hours (both %, one axis), network, disks, and the
// busiest containers. Data: source "server" (Prometheus results written every minute by probe-metrics.sh).
import { esc, headerHtml, tickHeader, lineChart } from "../lib.js";

const CSS = `
.sv-slide { height: 100%; display: flex; flex-direction: column; }
.sv-tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 1.6vw; margin-bottom: 2.2vh; }
.sv-tile { padding: 2vh 1.6vw; }
.sv-tile .k { font-size: 1.9vh; color: var(--muted); text-transform: uppercase; letter-spacing: .1em; font-weight: 600; }
.sv-tile .v { font-size: 7vh; font-weight: 600; letter-spacing: -.02em; line-height: 1.1; font-variant-numeric: tabular-nums; margin-top: .6vh; }
.sv-tile .v small { font-size: 3.4vh; color: var(--muted); font-weight: 400; margin-left: .3vw; }
.sv-tile .s { font-size: 1.9vh; color: var(--faint); margin-top: .4vh; font-variant-numeric: tabular-nums; }
.sv-meter { height: .8vh; border-radius: .4vh; background: var(--panel-2); margin-top: 1.2vh; overflow: hidden; }
.sv-meter i { display: block; height: 100%; border-radius: .4vh; }
.sv-grid { flex: 1; min-height: 0; display: grid; grid-template-columns: 1.15fr 1fr 1fr; grid-template-rows: 1.25fr 1fr; gap: 2.2vh 1.6vw; }
.sv-grid svg { width: 100%; flex: 1; min-height: 0; display: block; }
.sv-key { display: flex; gap: 1.2vw; font-size: 1.7vh; color: var(--muted); text-transform: none; letter-spacing: 0; font-weight: 400; }
.sv-key span { display: inline-flex; align-items: center; gap: .4vw; }
.sv-key i { width: 1.8vh; height: .5vh; border-radius: .25vh; display: inline-block; }
.sv-row { margin-bottom: 1.5vh; }
.sv-row .top { display: flex; justify-content: space-between; align-items: baseline; font-size: 2.2vh; margin-bottom: .55vh; }
.sv-row .top span:last-child { font-variant-numeric: tabular-nums; color: var(--text); font-weight: 500; }
.sv-row .top small { color: var(--faint); font-weight: 400; font-size: 1.7vh; margin-left: .4vw; }
.sv-bar { height: .9vh; border-radius: .45vh; background: var(--panel-2); overflow: hidden; }
.sv-bar i { display: block; height: 100%; border-radius: .45vh; }
.sv-stale { color: var(--warn); }
`;

const bytes = (v, d = 0) => { const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0; while (v >= 1000 && i < 4) { v /= 1000; i++; } return `${v.toFixed(i >= 3 ? 1 : d)} ${u[i]}`; };
const rate = v => v == null ? "—" : bytes(v * 8, 0).replace("B", "b") + "/s";      // bits per second, like the router
const pctColor = v => v >= 90 ? "var(--bad)" : v >= 75 ? "var(--warn)" : "var(--s1)";
const uptimeText = s => { const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600); return d ? `${d} day${d === 1 ? "" : "s"}` : `${h} h`; };
const fmtHour = t => { const d = new Date(t * 1000), h = d.getHours(); return h === 0 ? "12 AM" : h === 12 ? "Noon" : `${(h + 11) % 12 + 1} ${h < 12 ? "AM" : "PM"}`; };

export async function render(el, d, slide) {
  if (!document.getElementById("css-sv")) document.head.insertAdjacentHTML("beforeend", `<style id="css-sv">${CSS}</style>`);
  const memUsed = d.memTotal * d.mem / 100;
  const age = Math.round((Date.now() / 1000 - d.at) / 60);
  slide = { ...slide, subtitle: `${slide.subtitle || "83rr-poweredge"} · up ${uptimeText(d.uptime)}` };
  const tile = (k, v, s, meter) => `<div class="card sv-tile"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div>
    ${meter != null ? `<div class="sv-meter"><i style="width:${Math.min(100, meter)}%;background:${pctColor(meter)}"></i></div>` : ""}</div>`;
  const maxCpu = Math.max(100, ...d.topCpu.map(c => c.value));
  const maxMem = Math.max(1, ...d.topMem.map(c => c.value));
  const targetsOk = !d.targetsDown;

  el.innerHTML = `<div class="sv-slide">${headerHtml(slide)}
    <div class="sv-tiles">
      ${tile("CPU", `${Math.round(d.cpu)}<small>%</small>`, `${d.cores} cores · load ${d.load[0]?.toFixed(1)}`, d.cpu)}
      ${tile("Memory", `${Math.round(d.mem)}<small>%</small>`, `${bytes(memUsed)} of ${bytes(d.memTotal)}`, d.mem)}
      ${tile("Containers", `${d.containers}`, targetsOk ? `all ${d.targetsUp} monitoring targets up` : `${d.targetsDown} monitoring target${d.targetsDown > 1 ? "s" : ""} down`)}
      ${tile("Network", `${rate(d.netIn).split(" ")[0]}<small>${rate(d.netIn).split(" ")[1]} in</small>`, `${rate(d.netOut)} out`)}
    </div>
    <div class="sv-grid">
      <div class="card" style="grid-row: 1 / 3"><h3>Last 6 hours <span class="sv-key"><span><i style="background:var(--s1)"></i>CPU</span><span><i style="background:var(--s2)"></i>Memory</span></span></h3><svg class="sv-load"></svg>
        <h3 style="margin-top:2vh">Network <span class="sv-key"><span><i style="background:var(--s3)"></i>In</span><span><i style="background:var(--s7)"></i>Out</span></span></h3><svg class="sv-net"></svg></div>
      <div class="card"><h3>Disks</h3>
        ${d.disks.map(k => `<div class="sv-row"><div class="top"><span>${esc(k.label)}<small>${bytes(k.sizeBytes)}</small></span><span>${Math.round(k.usedPct)}%</span></div>
          <div class="sv-bar"><i style="width:${k.usedPct}%;background:${pctColor(k.usedPct)}"></i></div></div>`).join("")}</div>
      <div class="card"><h3>Busiest <span class="sub">CPU, % of one core</span></h3>
        ${d.topCpu.slice(0, 4).map(c => `<div class="sv-row"><div class="top"><span>${esc(c.name)}</span><span>${Math.round(c.value)}%</span></div>
          <div class="sv-bar"><i style="width:${(c.value / maxCpu * 100).toFixed(1)}%;background:var(--s1)"></i></div></div>`).join("")}</div>
      <div class="card" style="grid-column: 2 / 4"><h3>Most memory <span class="sub">${age > 5 ? `<span class="sv-stale">data from ${age} min ago</span>` : ""}</span></h3>
        <div style="display:grid;grid-template-columns:1fr 1fr;column-gap:2vw">
        ${d.topMem.map(c => `<div class="sv-row"><div class="top"><span>${esc(c.name)}</span><span>${bytes(c.value, 1)}</span></div>
          <div class="sv-bar"><i style="width:${(c.value / maxMem * 100).toFixed(1)}%;background:var(--s2)"></i></div></div>`).join("")}</div></div>
    </div></div>`;
  tickHeader(el);

  const s = d.series, t0 = s.cpu[0]?.[0] ?? Date.now() / 1000 - 21600, t1 = s.cpu.at(-1)?.[0] ?? Date.now() / 1000;
  const xTicks = [];
  const h = new Date(t0 * 1000); h.setMinutes(0, 0, 0); h.setHours(h.getHours() + 1);
  while (h.getHours() % 2) h.setHours(h.getHours() + 1);
  for (let t = h.getTime() / 1000; t <= t1 - 900; t += 7200) xTicks.push([t, fmtHour(t)]);
  lineChart(el.querySelector(".sv-load"), [
    { points: s.mem, color: "var(--s2)", width: 3 },
    { points: s.cpu, color: "var(--s1)", width: 3 },
  ], { xMin: t0, xMax: t1, yMax: 100, yTicks: [0, 25, 50, 75, 100], yFmt: v => v + "%", xTicks, pad: { l: 104 } });
  const netMax = Math.max(1, ...s.netIn.map(p => p[1]), ...s.netOut.map(p => p[1])) * 8;
  const step = [1e3, 1e4, 1e5, 1e6, 1e7, 1e8, 1e9].find(v => v * 4 >= netMax) || 1e9;
  const bitsTicks = [0, step, 2 * step, 3 * step, 4 * step].filter(v => v <= Math.max(step, netMax * 1.05) + step);
  lineChart(el.querySelector(".sv-net"), [
    { points: s.netIn.map(([t, v]) => [t, v * 8]), color: "var(--s3)", width: 3 },
    { points: s.netOut.map(([t, v]) => [t, v * 8]), color: "var(--s7)", width: 3 },
  ], { xMin: t0, xMax: t1, yMax: bitsTicks.at(-1), yTicks: bitsTicks, yFmt: v => v ? bytes(v).replace("B", "b") + "/s" : "0", xTicks, pad: { l: 104 } });
  return { tick: () => tickHeader(el) };
}
