// Shared helpers for slides.
export const MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
export const DOW = ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"];
export const LAT = 42.2611, LON = -71.4636;  // Ashland, MA

export const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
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
