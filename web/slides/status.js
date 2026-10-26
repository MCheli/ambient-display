// Status slide: Home Assistant snapshot and homelab health as tiles. Off by default in config/slides.json.
// Data: source "status" -> { home: {inside, people, power, doors, doorsOk, nas, nasPct}, homelab: {containers, monitors, backup, storage, ...Ok} }
import { esc, headerHtml, tickHeader } from "../lib.js";

const CSS = `
.st-slide { height: 100%; display: flex; flex-direction: column; }
.st-body { flex: 1; min-height: 0; display: grid; grid-template-rows: auto auto; align-content: start; gap: 3vh; }
.st-tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 1.6vh 1.2vw; flex: 1; }
.st-tile { min-height: 15vh; background: var(--panel-2); border-radius: 1.2vh; padding: 2vh 1.2vw; display: flex; flex-direction: column; justify-content: space-between; }
.st-k { font-size: 2.2vh; color: var(--muted); }
.st-v { font-size: 5.4vh; font-weight: 500; font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.st-v.ok { color: var(--good-text); } .st-v.bad { color: var(--bad-text); }
`;
const tile = (k, v, ok) => `<div class="st-tile"><div class="st-k">${esc(k)}</div><div class="st-v ${ok === undefined ? "" : ok ? "ok" : "bad"}">${esc(v ?? "—")}</div></div>`;

export async function render(el, data, slide) {
  if (!document.getElementById("css-st")) document.head.insertAdjacentHTML("beforeend", `<style id="css-st">${CSS}</style>`);
  const h = data.home || {}, l = data.homelab || {};
  el.innerHTML = `<div class="st-slide">${headerHtml(slide)}<div class="st-body">
    <div class="card"><h3>Home <span class="sub">Home Assistant</span></h3><div class="st-tiles">
      ${tile("Inside", h.inside)}${tile("Who's home", h.people)}${tile("Power now", h.power)}
      ${tile("Doors", h.doors, h.doorsOk)}${tile("NAS", h.nas, h.nasPct == null ? undefined : h.nasPct <= 85)}${tile("Server storage", l.storage)}</div></div>
    <div class="card"><h3>Homelab <span class="sub">83rr-poweredge</span></h3><div class="st-tiles">
      ${tile("Containers", l.containers, l.containersOk)}${tile("Monitors up", l.monitors, l.monitorsOk)}${tile("Last backup", l.backup, l.backupOk)}</div></div>
  </div></div>`;
  tickHeader(el);
  return { tick: () => tickHeader(el) };
}
