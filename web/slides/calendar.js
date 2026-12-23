// Calendar slide: big date and clock, this month plus the next two, coming-up list, 6-day weather.
// Data: source "calendar" -> { events: [{start, title, allDay, kind}] }
import { MONTHS, DOW, esc, sameDay, parseStart, clockParts, isoWeek, weather, wmo, nowWeatherHtml } from "../lib.js";

const CSS = `
.cal-slide { height: 100%; display: grid; grid-template-columns: 1.15fr 1fr; grid-template-rows: auto 1fr; gap: 2.4vh 2.2vw; }
.cal-slide .hero { grid-column: 1 / 3; display: flex; align-items: flex-end; justify-content: space-between; border-bottom: 1px solid var(--line); padding-bottom: 2vh; }
.cal-slide .weekday { font-size: 3.4vh; color: var(--muted); letter-spacing: .02em; }
.cal-slide .bigdate { font-size: 11vh; font-weight: 600; line-height: .95; letter-spacing: -.02em; }
.cal-slide .bigdate .yr { color: var(--faint); font-weight: 300; }
.cal-slide .monthbar { margin-top: 1.4vh; width: 34vw; height: .7vh; background: var(--line); border-radius: 1vh; overflow: hidden; }
.cal-slide .monthbar > div { height: 100%; background: linear-gradient(90deg, var(--accent), var(--today)); border-radius: 1vh; }
.cal-slide .monthnote { margin-top: .8vh; font-size: 2vh; color: var(--muted); }
.cal-slide .clockbox { text-align: right; }
.cal-slide .clock { font-size: 13vh; font-weight: 200; line-height: .9; font-variant-numeric: tabular-nums; letter-spacing: -.03em; }
.cal-slide .ampm { font-size: 4vh; color: var(--muted); margin-left: .6vw; font-weight: 300; }
.cal-slide .nowweather { font-size: 3vh; color: var(--muted); margin-top: 1vh; }
.cal-slide .nowweather b { color: var(--text); font-weight: 500; }
.cal-slide .cals { display: grid; grid-template-rows: 1.55fr 1fr; gap: 2.4vh; min-height: 0; }
.cal-slide .cal { background: var(--panel); border: 1px solid var(--line); border-radius: 1.6vh; padding: 2vh 1.6vw; display: flex; flex-direction: column; min-height: 0; }
.cal-slide .cal h2 { margin: 0 0 1.2vh; font-size: 3vh; font-weight: 600; }
.cal-slide .cal h2 span { color: var(--faint); font-weight: 400; }
.cal-slide .grid { display: grid; grid-template-columns: repeat(7, 1fr); gap: .5vh .4vw; flex: 1; align-content: stretch; }
.cal-slide .dow { font-size: 1.6vh; color: var(--faint); text-transform: uppercase; letter-spacing: .08em; text-align: center; }
.cal-slide .d { position: relative; display: flex; align-items: flex-start; justify-content: flex-end; padding: .6vh .5vw; border-radius: 1vh; font-size: 2.4vh; font-variant-numeric: tabular-nums; background: var(--panel-2); }
.cal-slide .d.out { background: transparent; color: transparent; }
.cal-slide .d.past { color: var(--faint); background: transparent; }
.cal-slide .d.wk { color: var(--muted); }
.cal-slide .d.today { background: var(--today); color: #111; font-weight: 700; }
.cal-slide .d .dots { position: absolute; left: .5vw; bottom: .6vh; display: flex; gap: .25vw; }
.cal-slide .d .dot { width: .8vh; height: .8vh; border-radius: 50%; background: var(--accent); }
.cal-slide .d .dot.bday { background: var(--bday); }
.cal-slide .small { display: grid; grid-template-columns: 1fr 1fr; gap: 2.4vh 1.6vw; min-height: 0; }
.cal-slide .small .cal { padding: 1.6vh 1.2vw; }
.cal-slide .small .cal h2 { font-size: 2.3vh; margin-bottom: .8vh; }
.cal-slide .small .d { font-size: 1.7vh; padding: .3vh .3vw; border-radius: .7vh; justify-content: center; align-items: center; }
.cal-slide .small .dow { font-size: 1.2vh; }
.cal-slide .small .d .dots { left: 50%; transform: translateX(-50%); bottom: .15vh; }
.cal-slide .small .d .dot { width: .55vh; height: .55vh; }
.cal-slide .right { display: grid; grid-template-rows: 1.25fr 1fr; gap: 2.4vh; min-height: 0; }
.cal-slide .events { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 1.5vh; overflow: hidden; }
.cal-slide .ev { display: grid; grid-template-columns: 10.5vw 1fr auto; align-items: baseline; gap: 1vw; font-size: 2.6vh; }
.cal-slide .ev .when { color: var(--muted); font-variant-numeric: tabular-nums; font-size: 2.1vh; white-space: nowrap; }
.cal-slide .ev .when b { color: var(--text); font-weight: 600; }
.cal-slide .ev .what { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cal-slide .ev .tag { font-size: 1.7vh; color: var(--faint); }
.cal-slide .ev.bday .what::before { content: "🎂 "; }
.cal-slide .ev.anniv .what::before { content: "💍 "; }
.cal-slide .ev.bday .what, .cal-slide .ev.anniv .what { color: var(--bday); }
.cal-slide .ev.hol .what { color: var(--good-text); }
.cal-slide .ev.soon .when b { color: var(--today); }
.cal-slide .divider { font-size: 1.6vh; color: var(--faint); text-transform: uppercase; letter-spacing: .1em; margin-top: .6vh; border-top: 1px solid var(--line); padding-top: .9vh; }
.cal-slide .wx-days { display: grid; grid-template-columns: repeat(6, 1fr); gap: .8vw; flex: 1; }
.cal-slide .wx-day { background: var(--panel-2); border-radius: 1.2vh; padding: 1.4vh .6vw; text-align: center; display: flex; flex-direction: column; justify-content: space-between; }
.cal-slide .wx-day .n { font-size: 1.9vh; color: var(--muted); }
.cal-slide .wx-day .i { font-size: 4.4vh; line-height: 1; }
.cal-slide .wx-day .t { font-size: 2.4vh; font-variant-numeric: tabular-nums; }
.cal-slide .wx-day .t span { color: var(--faint); }
.cal-slide .wx-day .p { font-size: 1.6vh; color: var(--accent); }
/* Small wall screens (10-inch, 600 to 800 px high): one month instead of three, and bigger small print. */
@media (max-height: 820px) and (orientation: landscape) {
  .cal-slide .cals { grid-template-rows: 1fr; } .cal-slide .small, .cal-slide .monthnote, .cal-slide .bigdate .yr { display: none; }
  .cal-slide .bigdate, .cal-slide .nowweather { white-space: nowrap; }
  .cal-slide .d { font-size: 3.6vh; } .cal-slide .dow { font-size: 2.6vh; } .cal-slide .cal h2 { font-size: 4vh; }
  .cal-slide .ev { font-size: 3.6vh; grid-template-columns: 17vw 1fr; } .cal-slide .ev .when { font-size: 2.9vh; } .cal-slide .ev .tag { display: none; }
  .cal-slide .right { grid-template-rows: 1.15fr 1fr; } .cal-slide .right .card h3 { font-size: 2.6vh; } .cal-slide .divider { font-size: 2.4vh; }
  .cal-slide .wx-days { grid-template-columns: repeat(6, minmax(0, 1fr)); gap: .5vw; } .cal-slide .wx-day { padding: 1.4vh .1vw; }
  .cal-slide .wx-day .n { font-size: 2.7vh; } .cal-slide .wx-day .t { font-size: 3vh; } .cal-slide .wx-day .p { font-size: 2vh; white-space: nowrap; } .cal-slide .nowweather { font-size: 3.2vh; }
}
`;

export async function render(el, data, slide) {
  if (!document.getElementById("css-calendar")) document.head.insertAdjacentHTML("beforeend", `<style id="css-calendar">${CSS}</style>`);
  const events = data.events || [];
  const wx = await weather();
  el.innerHTML = `<div class="cal-slide">
    <section class="hero">
      <div><div class="weekday"></div><div class="bigdate"></div><div class="monthbar"><div></div></div><div class="monthnote"></div></div>
      <div class="clockbox"><div><span class="clock"></span><span class="ampm"></span></div><div class="nowweather">${nowWeatherHtml(wx)}</div></div>
    </section>
    <section class="cals"><div class="cal" data-m="0"></div><div class="small"><div class="cal" data-m="1"></div><div class="cal" data-m="2"></div></div></section>
    <section class="right">
      <div class="card"><h3>Coming up <span class="sub evsub"></span></h3><ul class="events"></ul></div>
      <div class="card"><h3>Weather <span class="sub">Ashland · next 6 days</span></h3><div class="wx-days">${forecast(wx)}</div></div>
    </section></div>`;

  const n = new Date();
  el.querySelectorAll(".cal[data-m]").forEach(c => { const t = new Date(n.getFullYear(), n.getMonth() + +c.dataset.m, 1); month(c, t.getFullYear(), t.getMonth(), c.dataset.m === "0", events); });
  comingUp(el, events);
  const tick = () => hero(el);
  tick();
  return { tick };
}

function hero(el) {
  const now = new Date(), c = clockParts(now), h = now.getHours(), m = now.getMinutes();
  el.querySelector(".clock").textContent = c.hm;
  el.querySelector(".ampm").textContent = c.ampm;
  el.querySelector(".weekday").textContent = now.toLocaleDateString("en-US", { weekday: "long" });
  el.querySelector(".bigdate").innerHTML = `${MONTHS[now.getMonth()]} ${now.getDate()}<span class="yr">, ${now.getFullYear()}</span>`;
  const dim = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
  el.querySelector(".monthbar > div").style.width = `${(((now.getDate() - 1 + (h * 60 + m) / 1440) / dim) * 100).toFixed(1)}%`;
  const left = dim - now.getDate(), doy = Math.floor((now - new Date(now.getFullYear(), 0, 0)) / 864e5);
  el.querySelector(".monthnote").textContent =
    `Day ${now.getDate()} of ${dim} · ${left === 0 ? "last day of the month" : left + (left === 1 ? " day" : " days") + " left"} · week ${isoWeek(now)} · day ${doy} of the year`;
}

function month(el, year, mon, big, events) {
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const first = new Date(year, mon, 1), dim = new Date(year, mon + 1, 0).getDate();
  let html = `<h2>${MONTHS[mon]} <span>${year}</span></h2><div class="grid">` + DOW.map(x => `<div class="dow">${big ? x : x[0]}</div>`).join("");
  for (let i = 0; i < first.getDay(); i++) html += `<div class="d out"></div>`;
  for (let day = 1; day <= dim; day++) {
    const dt = new Date(year, mon, day), evs = events.filter(e => sameDay(parseStart(e.start), dt));
    const cls = ["d", sameDay(dt, today) ? "today" : (dt < today ? "past" : ""), (dt.getDay() % 6 === 0) ? "wk" : ""].join(" ");
    const dots = evs.slice(0, 3).map(e => `<span class="dot ${e.kind === "birthday" || e.kind === "anniversary" ? "bday" : ""}"></span>`).join("");
    html += `<div class="${cls}">${day}${dots ? `<span class="dots">${dots}</span>` : ""}</div>`;
  }
  const cells = first.getDay() + dim, rows = Math.ceil(cells / 7);
  for (let i = cells; i < rows * 7; i++) html += `<div class="d out"></div>`;
  el.innerHTML = html + "</div>";
  el.querySelector(".grid").style.gridTemplateRows = `auto repeat(${rows}, 1fr)`;
}

function comingUp(el, events) {
  const now = new Date(), start = new Date(now); start.setHours(0, 0, 0, 0);
  const horizon = new Date(start); horizon.setDate(horizon.getDate() + 60);
  const evs = events.map(e => ({ ...e, dt: parseStart(e.start) }))
    .filter(e => e.dt >= start && e.dt < horizon && (e.allDay || e.dt > now - 36e5)).sort((a, b) => a.dt - b.dt).slice(0, 11);
  const ul = el.querySelector(".events");
  let divider = false;
  for (const e of evs) {
    const days = Math.round((new Date(e.dt).setHours(0, 0, 0, 0) - start) / 864e5);
    if (!divider && days > 14) { ul.insertAdjacentHTML("beforeend", `<li class="divider">Later</li>`); divider = true; }
    const rel = days === 0 ? "Today" : days === 1 ? "Tomorrow" : days < 7 ? DOW[e.dt.getDay()] : `${MONTHS[e.dt.getMonth()].slice(0, 3)} ${e.dt.getDate()}`;
    const time = e.allDay ? "" : e.dt.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
    const tag = days >= 2 && days < 7 ? `${MONTHS[e.dt.getMonth()].slice(0, 3)} ${e.dt.getDate()}` : (days >= 7 ? `in ${days} days` : "");
    const cls = ["ev", e.kind === "birthday" ? "bday" : "", e.kind === "anniversary" ? "anniv" : "", e.kind === "holiday" ? "hol" : "", days <= 1 ? "soon" : ""].join(" ");
    ul.insertAdjacentHTML("beforeend", `<li class="${cls}"><span class="when"><b>${rel}</b>${time ? " " + time : ""}</span><span class="what">${esc(e.title)}</span><span class="tag">${tag}</span></li>`);
  }
  const b = evs.filter(e => e.kind === "birthday" || e.kind === "anniversary").length;
  el.querySelector(".evsub").textContent = `next 60 days${b ? ` · ${b} birthday${b > 1 ? "s" : ""}` : ""}`;
}

export function forecast(wx) {
  if (!wx || !wx.daily) return `<div style="color:var(--faint)">Weather unavailable</div>`;
  const dy = wx.daily;
  return dy.time.map((t, i) => {
    const dt = new Date(t + "T12:00"), [ic] = wmo(dy.weather_code[i]);
    return `<div class="wx-day"><div class="n">${i === 0 ? "Today" : DOW[dt.getDay()]}</div><div class="i">${ic}</div>
      <div class="t">${Math.round(dy.temperature_2m_max[i])}° <span>${Math.round(dy.temperature_2m_min[i])}°</span></div>
      <div class="p">${Math.round(Number(dy.precipitation_probability_max?.[i]) || 0)}% rain</div></div>`;
  }).join("");
}
