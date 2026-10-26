// Tasks slide: open tasks from tasks.markcheli.com, Personal and Professional side by side.
// Data: source "tasks" -> { personal: [{title, daysOpen, pushed}], professional: [...], personalDone, professionalDone }
import { esc, headerHtml, tickHeader } from "../lib.js";

const CSS = `
.tk-slide { height: 100%; display: flex; flex-direction: column; }
.tk-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 2.2vw; }
.tk-col { padding: 2.6vh 2vw; }
.tk-col h3 { font-size: 2.4vh; }
.tk-count { font-size: 2.2vh; color: var(--muted); text-transform: none; letter-spacing: 0; font-weight: 400; }
.tk-list { list-style: none; margin: 1vh 0 0; padding: 0; display: flex; flex-direction: column; gap: calc(var(--tk-size) * .55); overflow: hidden; }
.tk-list li { display: grid; grid-template-columns: calc(var(--tk-size) * .8) 1fr auto; gap: 1vw; align-items: baseline; font-size: var(--tk-size); line-height: 1.2; }
.tk-list li::before { content: ""; width: calc(var(--tk-size) * .65); height: calc(var(--tk-size) * .65); border: 2px solid var(--faint); border-radius: .5vh; transform: translateY(.3vh); }
.tk-age { font-size: calc(var(--tk-size) * .55); color: var(--faint); white-space: nowrap; font-variant-numeric: tabular-nums; }
.tk-age.old { color: var(--warn); }
.tk-more { color: var(--faint); font-size: 2.2vh; }
.tk-more::before { visibility: hidden; }
.tk-empty { font-size: 3vh; color: var(--muted); }
`;

function column(title, items, done, max) {
  const shown = items.slice(0, max), more = items.length - shown.length;
  const age = t => {
    const parts = [t.daysOpen > 0 ? `${t.daysOpen}d` : "new", t.pushed ? `↻${t.pushed}` : ""].filter(Boolean).join(" · ");
    return `<span class="tk-age ${t.pushed >= 2 || t.daysOpen >= 14 ? "old" : ""}">${parts}</span>`;
  };
  return `<div class="card tk-col"><h3>${title} <span class="tk-count">${items.length} open${done ? ` · ${done} done this cycle` : ""}</span></h3>
    ${items.length ? `<ul class="tk-list">${shown.map(t => `<li><span>${esc(t.title)}</span>${age(t)}</li>`).join("")}
      ${more > 0 ? `<li class="tk-more"><span>+ ${more} more</span></li>` : ""}</ul>` : `<div class="tk-empty">Nothing open 🎉</div>`}
  </div>`;
}

export async function render(el, data, slide) {
  if (!document.getElementById("css-tk")) document.head.insertAdjacentHTML("beforeend", `<style id="css-tk">${CSS}</style>`);
  const max = slide.options?.maxPerColumn ?? 11;
  // bigger text when the lists are short, so a quiet week still reads from across the room
  const longest = Math.min(max + 1, Math.max((data.personal || []).length, (data.professional || []).length, 1));
  el.style.setProperty("--tk-size", longest <= 4 ? "4.4vh" : longest <= 7 ? "3.6vh" : "3vh");
  el.innerHTML = `<div class="tk-slide">${headerHtml(slide)}<div class="tk-body">
    ${column("Personal", data.personal || [], data.personalDone, max)}
    ${column("Professional", data.professional || [], data.professionalDone, max)}
  </div></div>`;
  tickHeader(el);
  return { tick: () => tickHeader(el) };
}
