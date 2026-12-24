// Tasks slide: open tasks from tasks.markcheli.com in four quadrants, Personal and Professional across,
// Mark's own list ("Mine") and the agents' list below each other.
// Data: source "tasks" -> { personal: { mine: [{title, daysOpen, pushed, status?}], agents: [...], done, since },
//                           professional: {...}, fixture? }
// Agent items carry a status when the app knows one: open (hollow dot), in progress (half-filled, accent), blocked (red).
import { esc, headerHtml, tickHeader } from "../lib.js";

const CSS = `
.tk-slide { height: 100%; display: flex; flex-direction: column; }
.tk-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 1fr 1fr; grid-template-rows: 1fr 1fr; gap: 2vh 2.2vw; }
.tk-col { padding: 1.8vh 1.6vw 1.4vh; }
.tk-col h3 { margin-bottom: 1vh; font-size: 2vh; }
.tk-col h3 .who { color: var(--text); margin-left: .6vw; }
.tk-col h3 .who::before { content: "·"; color: var(--faint); margin-right: .6vw; }
.tk-count { font-size: 1.9vh; color: var(--faint); text-transform: none; letter-spacing: 0; font-weight: 400; white-space: nowrap; }
.tk-list { list-style: none; margin: 0; padding: 0; flex: 1; min-height: 0; display: flex; flex-direction: column; gap: calc(var(--tk-size) * .5); overflow: hidden; }
.tk-list li { display: grid; grid-template-columns: calc(var(--tk-size) * .8) 1fr auto; gap: .8vw; align-items: baseline; font-size: var(--tk-size); line-height: 1.2; }
.tk-list li > span:first-of-type { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tk-list li::before { content: ""; width: calc(var(--tk-size) * .65); height: calc(var(--tk-size) * .65); border: 2px solid var(--faint); border-radius: .5vh; transform: translateY(.3vh); }
.tk-list li.ag::before { border-radius: 50%; }
.tk-list li.st-in_progress::before { border-color: var(--accent); background: linear-gradient(90deg, var(--accent) 50%, transparent 50%); }
.tk-list li.st-blocked::before { border-color: var(--bad-text); }
.tk-age { font-size: calc(var(--tk-size) * .55); color: var(--faint); white-space: nowrap; font-variant-numeric: tabular-nums; }
.tk-age.old { color: var(--warn); }
.tk-age .st { text-transform: uppercase; letter-spacing: .08em; font-size: .85em; }
.tk-age .st.in_progress { color: var(--accent); }
.tk-age .st.blocked { color: var(--bad-text); }
.tk-more { color: var(--faint); font-size: calc(var(--tk-size) * .7); }
.tk-more::before { visibility: hidden; }
.tk-empty { flex: 1; display: flex; align-items: center; color: var(--faint); font-size: calc(var(--tk-size) * .9); padding-bottom: 2vh; }
/* A 10-inch wall screen: the ages, statuses and counts would be 9 to 11 px. */
@media (max-height: 820px) and (orientation: landscape) {
  .tk-age { font-size: calc(var(--tk-size) * .72); } .tk-age .st { font-size: .95em; letter-spacing: .04em; }
  .tk-count { font-size: 2.1vh; }
}
`;

const STATUS = { in_progress: "in progress", blocked: "blocked" };   // "open" is the default and says nothing

// How many of `items` a quadrant lists when it may show `max` rows: the rest is folded into one "+ N more" row.
export function quadrantRows(items, max) {
  const n = items.length;
  const shown = n <= max ? n : Math.max(0, max - 1);   // the "+ N more" row takes one of the slots
  return { shown, more: n - shown };
}

function quadrant(cat, who, agents, items, done, max) {
  const { shown, more } = quadrantRows(items, max);
  const age = t => {
    const parts = [t.daysOpen > 0 ? `${t.daysOpen}d` : "new", t.pushed ? `↻${t.pushed}` : ""];
    if (agents && STATUS[t.status]) parts.unshift(`<span class="st ${t.status}">${STATUS[t.status]}</span>`);
    return `<span class="tk-age ${t.pushed >= 2 || t.daysOpen >= 14 ? "old" : ""}">${parts.filter(Boolean).join(" · ")}</span>`;
  };
  const li = t => `<li class="${agents ? "ag" : ""} ${agents && t.status ? `st-${esc(t.status)}` : ""}"><span>${esc(t.title)}</span>${age(t)}</li>`;
  return `<div class="card tk-col" data-total="${items.length}"><h3><span>${cat}<span class="who">${who}</span></span>
      <span class="tk-count">${items.length ? `${items.length} open` : ""}${done ? `${items.length ? " · " : ""}${done} done this cycle` : ""}</span></h3>
    ${items.length ? `<ul class="tk-list">${items.slice(0, shown).map(li).join("")}
      ${more > 0 ? `<li class="tk-more"><span>+ ${more} more</span></li>` : ""}</ul>` : `<div class="tk-empty">Nothing open</div>`}
  </div>`;
}

// After layout: a list taller than its card loses rows from the bottom until it fits, and the "+ N more" row
// says how many went. Keeps long lists from clipping whatever the font size came out as.
function fit(el) {
  for (const ul of el.querySelectorAll(".tk-list")) {
    const total = +ul.closest(".tk-col").dataset.total;
    let rows = [...ul.children].filter(li => !li.classList.contains("tk-more"));
    const fits = () => ul.scrollHeight <= ul.clientHeight + 1;
    if (fits() || !rows.length) continue;
    let more = ul.querySelector(".tk-more");
    if (!more) { ul.insertAdjacentHTML("beforeend", `<li class="tk-more"><span></span></li>`); more = ul.lastElementChild; }
    while (rows.length > 1 && !fits()) { rows.pop().remove(); }
    more.firstElementChild.textContent = `+ ${total - rows.length} more`;
  }
}

export async function render(el, data, slide) {
  if (!document.getElementById("css-tk")) document.head.insertAdjacentHTML("beforeend", `<style id="css-tk">${CSS}</style>`);
  const max = slide.options?.maxPerQuadrant ?? 8;
  const cats = [["personal", "Personal"], ["professional", "Professional"]];
  const lists = cats.flatMap(([k]) => [data[k]?.mine || [], data[k]?.agents || []]);
  // bigger text when the lists are short, so a quiet week still reads from across the room
  const longest = Math.min(max, Math.max(...lists.map(l => l.length), 1));
  el.style.setProperty("--tk-size", longest <= 3 ? "3.4vh" : longest <= 5 ? "3vh" : "2.5vh");
  if (data.fixture) slide = { ...slide, subtitle: "Sample data" };
  // Personal on the left, Professional on the right; Mine on the top row, Agents below.
  el.innerHTML = `<div class="tk-slide">${headerHtml(slide)}<div class="tk-body">
    ${cats.map(([k, name]) => quadrant(name, "Mine", false, data[k]?.mine || [], data[k]?.done, max)).join("")}
    ${cats.map(([k, name]) => quadrant(name, "Agents", true, data[k]?.agents || [], 0, max)).join("")}
  </div></div>`;
  fit(el);
  tickHeader(el);
  return { tick: () => tickHeader(el) };
}
