// Shared helpers for slides.
export const MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
export const DOW = ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"];
export const LAT = 42.2611, LON = -71.4636;  // Ashland, MA

// Privacy mode as the page last heard it from /api/config (index.html keeps it on <html data-privacy> and fires an
// "ambient-privacy" event, detail {privacy}, when it changes). Private slides never get this far; it's for slides
// that stay on screen in privacy mode but show less, like knowledge.
export const privacyOn = () => document.documentElement.dataset.privacy === "1";
export const onPrivacy = fn => document.addEventListener("ambient-privacy", e => fn(!!e.detail?.privacy));

export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const sameDay = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
// Date-only strings ("2026-10-31") are local days, not UTC midnight.
export function parseStart(s) {
  if (/^\d{4}-\d\d-\d\d$/.test(s)) { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); }
  return new Date(s);
}
export function clockParts(d = new Date()) {
  const h = d.getHours(), m = d.getMinutes();
  return { hm: `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")}`, ampm: h < 12 ? "AM" : "PM" };
}
export function isoWeek(dt) {
  const t = new Date(Date.UTC(dt.getFullYear(), dt.getMonth(), dt.getDate())); const n = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - n); const y = new Date(Date.UTC(t.getUTCFullYear(), 0, 1));
  return Math.ceil(((t - y) / 864e5 + 1) / 7);
}

const WMO = { 0:["☀️","Clear"],1:["🌤️","Mostly clear"],2:["⛅","Partly cloudy"],3:["☁️","Cloudy"],45:["🌫️","Fog"],48:["🌫️","Fog"],
  51:["🌦️","Drizzle"],53:["🌦️","Drizzle"],55:["🌦️","Drizzle"],61:["🌧️","Rain"],63:["🌧️","Rain"],65:["🌧️","Heavy rain"],
  66:["🌧️","Freezing rain"],67:["🌧️","Freezing rain"],71:["🌨️","Snow"],73:["🌨️","Snow"],75:["❄️","Heavy snow"],77:["🌨️","Snow"],
  80:["🌦️","Showers"],81:["🌧️","Showers"],82:["⛈️","Heavy showers"],85:["🌨️","Snow showers"],86:["🌨️","Snow showers"],95:["⛈️","Thunderstorm"],96:["⛈️","Thunderstorm"],99:["⛈️","Thunderstorm"] };
export const wmo = c => WMO[c] || ["·", ""];

// Weather straight from Open-Meteo (public, no key); shared by all slides, refreshed every 15 min.
let WX = null, wxAt = 0;
export async function weather() {
  if (WX && Date.now() - wxAt < 15 * 60e3) return WX;
  try {
    const u = `https://api.open-meteo.com/v1/forecast?latitude=${LAT}&longitude=${LON}&current=temperature_2m,weather_code,apparent_temperature&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&temperature_unit=fahrenheit&timezone=America%2FNew_York&forecast_days=6`;
    WX = await (await fetch(u)).json(); wxAt = Date.now();
  } catch (e) { /* keep the last good value */ }
  return WX;
}
export function nowWeatherHtml(wx) {
  if (!wx || !wx.current) return "&nbsp;";
  const c = wx.current, [icon, label] = wmo(c.weather_code), dy = wx.daily;
  return `${icon} <b>${Math.round(c.temperature_2m)}°</b> ${label} · feels ${Math.round(c.apparent_temperature)}° · H ${Math.round(dy.temperature_2m_max[0])}° L ${Math.round(dy.temperature_2m_min[0])}°`;
}

// Standard header for slides other than the calendar: title on the left, clock and date on the right.
export function headerHtml(slide) {
  return `<header class="slide-head">
    <div><div class="slide-title">${esc(slide.title || "")}</div>${slide.subtitle ? `<div class="slide-sub">${esc(slide.subtitle)}</div>` : ""}</div>
    <div class="slide-clock"><span data-clock></span><span class="ampm" data-ampm></span><div class="slide-date" data-date></div></div>
  </header>`;
}
export function tickHeader(el) {
  const c = clockParts(), d = new Date();
  el.querySelectorAll("[data-clock]").forEach(x => x.textContent = c.hm);
  el.querySelectorAll("[data-ampm]").forEach(x => x.textContent = c.ampm);
  el.querySelectorAll("[data-date]").forEach(x => x.textContent = d.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" }));
}

// Simple multi-line SVG chart shared by the money and server slides. One y-axis only.
//   series: [{ points: [[x, y], ...], color, width?, dash?, label?, dot? }]
//   opts: { xMin, xMax, yMin?, yMax, yTicks: [values], yFmt, xTicks: [[x, label]], pad?, area? }
// Text stays in text tokens; color is only on the marks. A series with `label` gets a direct label at its end.
export function lineChart(svg, series, o) {
  const W = Math.max(300, svg.clientWidth || svg.getBoundingClientRect().width), H = Math.max(120, svg.clientHeight || svg.getBoundingClientRect().height);
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const pad = { l: 90, r: 24, t: 14, b: 38, ...(o.pad || {}) };
  const yMin = o.yMin ?? 0, x = v => pad.l + (v - o.xMin) / ((o.xMax - o.xMin) || 1) * (W - pad.l - pad.r);
  const y = v => pad.t + (o.yMax - v) / ((o.yMax - yMin) || 1) * (H - pad.t - pad.b);
  let g = "";
  for (const v of o.yTicks || []) g += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/>` +
    `<text x="${pad.l - 12}" y="${y(v) + 7}" text-anchor="end" fill="var(--muted)" font-size="20" style="font-variant-numeric:tabular-nums">${o.yFmt ? o.yFmt(v) : v}</text>`;
  for (const [v, label] of o.xTicks || []) g += `<line x1="${x(v)}" x2="${x(v)}" y1="${H - pad.b}" y2="${H - pad.b + 5}" stroke="var(--line)"/>` +
    `<text x="${x(v)}" y="${H - 8}" text-anchor="middle" fill="var(--muted)" font-size="20">${label}</text>`;
  for (const s of series) {
    const pts = s.points.filter(p => p[1] != null);
    if (!pts.length) continue;
    const d = pts.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
    if (s.area) g += `<path d="${d}L${x(pts.at(-1)[0]).toFixed(1)},${y(yMin)}L${x(pts[0][0]).toFixed(1)},${y(yMin)}Z" fill="${s.color}" fill-opacity=".12"/>`;
    g += `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${s.width || 3}" stroke-linejoin="round" stroke-linecap="round"${s.dash ? ` stroke-dasharray="${s.dash}"` : ""}/>`;
    const [lx, ly] = pts.at(-1);
    if (s.dot !== false) g += `<circle cx="${x(lx)}" cy="${y(ly)}" r="7" fill="${s.color}" stroke="var(--panel)" stroke-width="2"/>`;
    if (s.label) g += `<text x="${x(lx) + (s.labelDx ?? 14)}" y="${y(ly) + (s.labelDy ?? 7)}" fill="var(--text)" font-size="21"${s.labelAnchor ? ` text-anchor="${s.labelAnchor}"` : ""}>${s.label}</text>`;
  }
  svg.innerHTML = g;
  return { x, y, W, H, pad };
}

// Round a max up to a "nice" axis top and return evenly spaced ticks.
export function niceTicks(max, n = 4) {
  if (!(max > 0)) return { top: 1, ticks: [0, 1] };
  const raw = max / n, mag = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw);
  const top = Math.ceil(max / step) * step;
  return { top, ticks: Array.from({ length: Math.round(top / step) + 1 }, (_, i) => +(i * step).toFixed(6)) };
}
export const usd = (v, digits = 0) => v == null ? "—" : (v < 0 ? "−" : "") + "$" + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
export const usdShort = v => v >= 1000 ? `$${(v / 1000).toFixed(v % 1000 ? 1 : 0)}k` : `$${Math.round(v)}`;
