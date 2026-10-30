// Quote of the day slide: one large quote and its author, same source as the daily report (ZenQuotes).
// Data: source "quote" -> { quote, author, source: "zenquotes" | "local" }
import { esc, headerHtml, tickHeader } from "../lib.js";

const CSS = `
.qt-slide { height: 100%; display: flex; flex-direction: column; }
.qt-body { flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: center; align-items: center; padding: 0 9vw 4vh; text-align: center; }
.qt-mark { font-family: ui-serif, "New York", Georgia, serif; font-size: 22vh; line-height: .6; color: var(--accent); opacity: .35; height: 9vh; }
.qt-text { font-family: ui-serif, "New York", Georgia, serif; font-weight: 400; line-height: 1.25; letter-spacing: -.01em; text-wrap: balance; max-width: 72vw; }
.qt-author { margin-top: 4.5vh; font-size: 3.2vh; color: var(--muted); letter-spacing: .04em; }
.qt-author::before { content: ""; display: inline-block; width: 4vw; height: 1px; background: var(--faint); vertical-align: middle; margin-right: 1.4vw; }
.qt-credit { position: absolute; right: 2.6vw; bottom: 1.6vh; font-size: 1.3vh; color: var(--faint); }
`;

export async function render(el, data, slide) {
  if (!document.getElementById("css-qt")) document.head.insertAdjacentHTML("beforeend", `<style id="css-qt">${CSS}</style>`);
  const n = data.quote.length;
  const size = n < 60 ? 8.5 : n < 110 ? 7 : n < 180 ? 5.6 : 4.6;   // vh; long quotes step down so they stay a few lines
  el.innerHTML = `<div class="qt-slide">${headerHtml(slide)}
    <div class="qt-body"><div class="qt-mark">“</div>
      <div class="qt-text" style="font-size:${size}vh">${esc(data.quote)}</div>
      <div class="qt-author">${esc(data.author)}</div></div>
    ${data.source === "zenquotes" ? `<div class="qt-credit">Quotes by ZenQuotes.io</div>` : ""}</div>`;
  tickHeader(el);
  return { tick: () => tickHeader(el) };
}
