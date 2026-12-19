// "On this day in history" slide: one of Wikipedia's curated events for today's date, a different one each
// time the slide comes round (no repeats until all have been shown), with the main article's summary and image.
// Data: source "onthisday" -> { month, day, events: [{year, text, title, description, extract, image: {src, w, h, title}, related: [{title, description}]}] }
import { MONTHS, esc, headerHtml, tickHeader } from "../lib.js";

const CSS = `
.od-slide { height: 100%; display: flex; flex-direction: column; }
.od-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 1.15fr 1fr; gap: 2.6vw; }
.od-text { display: flex; flex-direction: column; min-height: 0; }
.od-when { display: flex; align-items: baseline; gap: 1.6vw; }
.od-year { font-size: 13vh; font-weight: 700; letter-spacing: -.03em; line-height: .95; font-variant-numeric: tabular-nums; }
.od-ago { font-size: 3.2vh; color: var(--today); font-weight: 500; }
.od-event { font-size: 4.1vh; line-height: 1.28; margin: 3vh 0 3.2vh; text-wrap: pretty; }
.od-about { flex: 1; min-height: 0; }
.od-about h3 { margin-bottom: 1vh; }
.od-title { font-size: 2.8vh; font-weight: 600; color: var(--text); margin-bottom: .4vh; }
.od-desc { font-size: 2vh; color: var(--faint); margin-bottom: 1.4vh; }
.od-extract { font-size: 2.4vh; line-height: 1.5; color: var(--muted); overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; }
.od-rel { margin-top: auto; padding-top: 1.6vh; border-top: 1px solid var(--line); font-size: 1.9vh; color: var(--faint); line-height: 1.5; }
.od-rel b { color: var(--muted); font-weight: 500; }
.od-pic { padding: 0; position: relative; display: flex; align-items: center; justify-content: center; }
.od-pic .bg { position: absolute; inset: 0; background-size: cover; background-position: center; filter: blur(40px) brightness(.35); transform: scale(1.2); }
.od-pic img { position: relative; width: 100%; height: 100%; object-fit: contain; }
.od-pic .cap { position: absolute; left: 0; right: 0; bottom: 0; padding: 4vh 1.6vw 1.6vh; font-size: 1.7vh; color: var(--muted); background: linear-gradient(transparent, rgba(0,0,0,.75)); }
.od-none { display: flex; align-items: center; justify-content: center; color: var(--faint); font-size: 2.4vh; }
.od-credit { position: absolute; right: 2.6vw; bottom: 1.6vh; font-size: 1.3vh; color: var(--faint); }
`;

let shown = new Set(), shownDay = "";

function pick(events, dayKey) {
  if (shownDay !== dayKey) { shown = new Set(); shownDay = dayKey; }
  let left = events.filter(e => !shown.has(e.year + e.title));
  if (!left.length) { shown = new Set(); left = events; }
  const e = left[Math.floor(Math.random() * left.length)];
  shown.add(e.year + e.title);
  return e;
}

export async function render(el, data, slide) {
  if (!document.getElementById("css-od")) document.head.insertAdjacentHTML("beforeend", `<style id="css-od">${CSS}</style>`);
  if (!data.events?.length) throw new Error("no events for today");
  const e = pick(data.events, `${data.month}-${data.day}`);
  const ago = new Date().getFullYear() - Number(e.year);
  slide = { ...slide, subtitle: `${MONTHS[data.month - 1]} ${data.day} in history` };
  const rel = e.related.filter(r => r.description).slice(0, 2);
  el.innerHTML = `<div class="od-slide">${headerHtml(slide)}
    <div class="od-body">
      <div class="od-text">
        <div class="od-when"><div class="od-year">${esc(e.year)}</div><div class="od-ago">${ago === 1 ? "1 year ago" : `${ago.toLocaleString()} years ago`}</div></div>
        <div class="od-event">${esc(e.text)}</div>
        <div class="card od-about"><h3>Background</h3>
          <div class="od-title">${esc(e.title)}</div>${e.description ? `<div class="od-desc">${esc(e.description)}</div>` : ""}
          <div class="od-extract">${esc(e.extract)}</div>
          ${rel.length ? `<div class="od-rel">${rel.map(r => `<b>${esc(r.title)}</b> · ${esc(r.description)}`).join("<br>")}</div>` : ""}
        </div>
      </div>
      ${e.image ? `<div class="card od-pic"><div class="bg"></div>
          <img src="${esc(e.image.src)}" alt=""${e.image.w && e.image.w < 800 ? ` style="max-width:${e.image.w * 2}px;max-height:${e.image.h * 2}px"` : ""}>
          ${e.image.title !== e.title ? `<div class="cap">${esc(e.image.title)}</div>` : ""}</div>`
        : `<div class="card od-none">No picture for this one</div>`}
    </div>
    <div class="od-credit">From Wikipedia's “On this day”</div></div>`;
  // Clamp the summary to whole lines that fit the card.
  const ex = el.querySelector(".od-extract"), card = el.querySelector(".od-about");
  const room = card.clientHeight - (ex.offsetTop - card.offsetTop) - (el.querySelector(".od-rel")?.offsetHeight || 0) - 24;
  ex.style.webkitLineClamp = Math.max(2, Math.floor(room / parseFloat(getComputedStyle(ex).lineHeight)));
  // If the picture fails, try the full-size original, then drop the picture rather than show a broken box.
  const img = el.querySelector(".od-pic img");
  // The blurred backdrop's address is set as a style property, not written into the markup: HTML escaping doesn't
  // make a string safe inside CSS url().
  el.querySelector(".od-pic .bg")?.style.setProperty("background-image", `url(${JSON.stringify(String(e.image?.src || ""))})`);
  if (img) {
    const loaded = () => new Promise(r => { if (img.complete) return r(img.naturalWidth > 0); img.onload = () => r(true); img.onerror = () => r(false); setTimeout(() => r(img.naturalWidth > 0), 6000); });
    let ok = await loaded();
    if (!ok && e.image.fallback && img.src !== e.image.fallback) { img.src = e.image.fallback; ok = await loaded(); }
    if (!ok) img.closest(".od-pic").outerHTML = `<div class="card od-none">No picture for this one</div>`;
  }
  tickHeader(el);
  return { tick: () => tickHeader(el) };
}
