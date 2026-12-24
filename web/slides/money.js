// Spending slide (Tallied, money.markcheli.com): this month's running spending total against last month's,
// and last week's recap (spent vs the 4-week average, where it went, largest purchases).
// Only spending is shown; the server drops the recap's net worth and income before it gets here.
// Data: source "money" -> { pace: {month, last_month, days_in_month, this_month[], last_month_series[], this_total,
//   same_day_last_month, last_month_total}, week: {week_start, week_end, spending, prior_weekly_avg,
//   transaction_count, categories[{category,total,prior_avg}], largest[{date,merchant,category,amount}], upcoming_bills[]} }
import { MONTHS, esc, headerHtml, tickHeader, lineChart, niceTicks, usd, usdShort, parseStart } from "../lib.js";

const CSS = `
.mn-slide { height: 100%; display: flex; flex-direction: column; }
.mn-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 1.35fr 1fr; gap: 2.2vw; }
.mn-pace svg { width: 100%; flex: 1; display: block; min-height: 0; }
.mn-hero { display: flex; align-items: baseline; gap: 1.4vw; margin: .4vh 0 2vh; }
.mn-big { font-size: 9vh; font-weight: 600; letter-spacing: -.02em; line-height: 1; font-variant-numeric: tabular-nums; }
.mn-mid { font-size: 5.6vh; font-weight: 600; letter-spacing: -.01em; line-height: 1; font-variant-numeric: tabular-nums; }
.mn-note { font-size: 2.3vh; color: var(--muted); line-height: 1.35; }
.mn-note b { color: var(--text); font-weight: 600; }
.mn-sec { font-size: 1.7vh; font-weight: 600; color: var(--faint); text-transform: uppercase; letter-spacing: .1em; margin: 2.4vh 0 1.2vh; }
.mn-cat { margin-bottom: 1.3vh; }
.mn-cat .row { display: flex; justify-content: space-between; align-items: baseline; font-size: 2.2vh; margin-bottom: .6vh; }
.mn-cat .row span:first-child { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mn-cat .amt { font-variant-numeric: tabular-nums; font-weight: 500; white-space: nowrap; }
.mn-cat .amt small { color: var(--faint); font-weight: 400; font-size: 1.7vh; margin-left: .5vw; }
.mn-bar { position: relative; height: 1vh; border-radius: .5vh; background: var(--panel-2); }
.mn-bar i { position: absolute; inset: 0 auto 0 0; border-radius: .5vh; background: var(--s1); }
.mn-bar b { position: absolute; top: -.35vh; bottom: -.35vh; width: 3px; border-radius: 2px; background: var(--muted); }
.mn-buy { display: flex; justify-content: space-between; align-items: baseline; gap: 1vw; padding: .9vh 0; border-bottom: 1px solid var(--line); font-size: 2.2vh; }
.mn-buy:last-child { border-bottom: 0; }
.mn-buy div { min-width: 0; }
.mn-buy .m { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mn-buy .d { font-size: 1.6vh; color: var(--faint); margin-top: .2vh; }
.mn-buy .amt { font-variant-numeric: tabular-nums; font-weight: 500; }
/* A 10-inch wall screen: the smallest print would be under 14 px. */
@media (max-height: 820px) and (orientation: landscape) { .mn-sec, .mn-cat .amt small, .mn-buy .d { font-size: 1.95vh; }
  .mn-pace svg { overflow: visible; } .mn-sec { margin: 1.4vh 0 .8vh; } .mn-cat { margin-bottom: .8vh; } .mn-buy { padding: .6vh 0; } }
`;

const monthName = ym => MONTHS[Number(ym.slice(5, 7)) - 1];
const shortDay = d => parseStart(d).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
const weekLabel = (a, b) => {
  const s = parseStart(a), e = parseStart(b), m = d => d.toLocaleDateString("en-US", { month: "short" });
  return `${m(s)} ${s.getDate()} – ${m(e) === m(s) ? "" : m(e) + " "}${e.getDate()}`;
};

export async function render(el, data, slide) {
  if (!document.getElementById("css-mn")) document.head.insertAdjacentHTML("beforeend", `<style id="css-mn">${CSS}</style>`);
  const p = data.pace, w = data.week;
  const thisName = monthName(p.month), lastName = monthName(p.last_month);
  const diff = p.this_total - p.same_day_last_month, pct = p.same_day_last_month ? Math.round(Math.abs(diff) / p.same_day_last_month * 100) : null;
  const paceNote = pct == null ? "" : pct < 3 ? `About the same as this point in ${lastName}`
    : `<b>${pct}% ${diff < 0 ? "less" : "more"}</b> than this point in ${lastName} (${usd(p.same_day_last_month)})`;
  const wkDiff = w.prior_weekly_avg ? Math.round((w.spending - w.prior_weekly_avg) / w.prior_weekly_avg * 100) : null;
  const wkNote = wkDiff == null ? "" : Math.abs(wkDiff) < 3 ? `About the usual week (avg ${usd(w.prior_weekly_avg)})`
    : `<b>${Math.abs(wkDiff)}% ${wkDiff < 0 ? "under" : "over"}</b> the 4-week average of ${usd(w.prior_weekly_avg)}`;
  const maxCat = Math.max(1, ...w.categories.flatMap(c => [c.total, c.prior_avg]));
  slide = { ...slide, subtitle: slide.subtitle || `${thisName} so far, and last week` };

  el.innerHTML = `<div class="mn-slide">${headerHtml(slide)}
    <div class="mn-body">
      <div class="card mn-pace"><h3>Spending this month <span class="sub">running total by day</span></h3>
        <div class="mn-hero"><div class="mn-big">${usd(p.this_total)}</div><div class="mn-note">${paceNote}${p.this_month.length < p.last_month_series.length ? `<br>${lastName} ended at ${usd(p.last_month_total)}` : ""}</div></div>
        <svg></svg></div>
      <div class="card mn-week"><h3>Last week <span class="sub">${weekLabel(w.week_start, w.week_end)}</span></h3>
        <div class="mn-hero" style="margin-bottom:.6vh"><div class="mn-mid">${usd(w.spending)}</div>
          <div class="mn-note">${wkNote}<br>${esc(w.transaction_count)} purchases</div></div>
        <div class="mn-sec">Where it went <span style="text-transform:none;letter-spacing:0;font-weight:400">· tick = 4-week avg</span></div>
        ${w.categories.slice(0, 5).map(c => `<div class="mn-cat"><div class="row"><span>${esc(c.category)}</span>
          <span class="amt">${usd(c.total)}<small>avg ${usd(c.prior_avg)}</small></span></div>
          <div class="mn-bar"><i style="width:${(c.total / maxCat * 100).toFixed(1)}%"></i>${c.prior_avg > 0 ? `<b style="left:${(c.prior_avg / maxCat * 100).toFixed(1)}%"></b>` : ""}</div></div>`).join("")}
        <div class="mn-sec">Largest purchases</div>
        ${w.largest.slice(0, 4).map(t => `<div class="mn-buy"><div><div class="m">${esc(t.merchant)}</div><div class="d">${shortDay(t.date)} · ${esc(t.category || "")}</div></div>
          <span class="amt">${usd(t.amount, 2)}</span></div>`).join("")}
      </div>
    </div></div>`;
  tickHeader(el);
  // On a 10-inch wall screen the week's card can be a row too long: leave the last purchase out rather than cut it.
  const week = el.querySelector(".mn-week");
  if (innerHeight <= 820) while (week.scrollHeight > week.clientHeight + 1 && week.querySelectorAll(".mn-buy").length > 1) week.lastElementChild.remove();

  const svg = el.querySelector(".mn-pace svg");
  const { top, ticks } = niceTicks(Math.max(p.last_month_total, p.this_total));
  const xMax = Math.max(p.days_in_month, p.last_month_series.length);
  const pts = arr => arr.map((v, i) => [i + 1, v]);
  lineChart(svg, [
    { points: pts(p.last_month_series), color: "var(--faint)", width: 2.5, label: lastName, labelDx: -10, labelDy: -16, labelAnchor: "end" },
    { points: pts(p.this_month), color: "var(--s1)", width: 3.5, area: true, label: thisName },
  ], { xMin: 1, xMax, yMax: top, yTicks: ticks, yFmt: usdShort, pad: { r: 140 },
       xTicks: [1, 5, 10, 15, 20, 25, 30].filter(d => d <= xMax).map(d => [d, d === 1 ? `${thisName.slice(0, 3)} 1` : d]) });
  return { tick: () => tickHeader(el) };
}
