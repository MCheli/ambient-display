// Cluster 3D slide: the 83rr control page's kiosk view (https://server.ops.markcheli.com/?view=3d&kiosk=1, its 3D
// cluster map with the auto tour, the info panel and the colour-mode cycle) full screen in an iframe. The 3D code
// lives only in MCheli/83rr-control (frontend/components/ClusterMap3D.vue); this slide just shows it.
// Data: source "control3d" -> { src } (slides.json options.url).
//
// Kept alive across rotations like the knowledge frame (beside the layers in #stage, never moved, fading with this
// slide's layer), so the camera tour carries on from where it was instead of starting over every showing. The page
// is told {type: "visible", value} as the slide comes and goes, and stops drawing and polling while off screen.
//
// Privacy: not a private slide. The display's privacy mode goes in as `privacy=1` on the address when the frame is
// made and as {type: "privacy", value} afterwards (no reload); the page then shows only the count of each
// namespace's alerts, no titles or triage notes (83rr-control utils/embed.ts).
//
// Offline: the control page is on the LAN. Every 20 s while the slide is up (and as it comes up) the page probes
// the control page's /api/map (no-cors, 8 s timeout). Unreachable: the frame is hidden and a plain "Control page
// unreachable" card shows instead of a frozen frame or Chrome's error page. Reachable again: the frame is reloaded.
import { esc, onPrivacy, privacyOn } from "../lib.js";

// The frame stops 5vh above the bottom (the layers' own bottom padding), so the slide names (#pips) never cover the
// control page's legend and status line.
const CSS = `
.c3-frame { position: absolute; inset: 0 0 5vh 0; width: 100%; height: calc(100% - 5vh); border: 0; background: #020507;
  opacity: 0; pointer-events: none; transition: opacity var(--fade, 1200ms) ease; }
.c3-frame.on { opacity: 1; }
.c3-down { position: absolute; inset: 0 0 5vh 0; display: grid; place-items: center; background: #020507; }
.c3-down .card { text-align: center; padding: 4vh 5vw; border: 1px solid rgb(255 107 90 / 45%); border-radius: 1.4vh;
  background: rgb(2 12 16 / 92%); font-family: "SF Mono", Menlo, monospace; color: #a9eefc; }
.c3-down .t { font-size: 4.2vh; font-weight: 700; color: #ff6b5a; letter-spacing: .04em; }
.c3-down .s { margin-top: 1.4vh; font-size: 2vh; }
.c3-down .w { margin-top: .8vh; font-size: 1.6vh; color: #49b3cf; }
`;
const PROBE_EVERY_MS = 20e3, PROBE_TIMEOUT_MS = 8e3;

/** The frame address for the display's privacy state: privacy=1 in the query added or dropped, the rest kept. */
export function frameSrc(src, privacy) {
  const u = new URL(src);
  if (privacy) u.searchParams.set("privacy", "1");
  else u.searchParams.delete("privacy");
  return u.toString();
}
/** What the probe fetches: the control page's map JSON (the frame's own data), on the frame's origin. */
export const probeUrl = src => new URL("/api/map", src).toString();
export const frameOrigin = src => new URL(src).origin;

/** The card text for an unreachable control page; `since` is when it was last reached (ms), or null. */
export function downText(src, since, now = Date.now()) {
  const host = new URL(src).host;
  if (since == null) return { title: "Control page unreachable", sub: host, when: "not reached since the display started" };
  const m = Math.round((now - since) / 60e3);
  return { title: "Control page unreachable", sub: host, when: m < 1 ? "last reached under a minute ago" : `last reached ${m} min ago` };
}

let frame = null, frameFor = null, told = {}, reachable = null, lastOk = null;

function tell(type, value) {
  if (!frame?.contentWindow || told[type] === value) return;
  told[type] = value;
  frame.contentWindow.postMessage({ type, value }, frameOrigin(frameFor));
}
if (typeof document !== "undefined") onPrivacy(p => tell("privacy", p));   // (node runs the pure helpers in tests)

function makeFrame(src, stage) {
  frame?.remove();
  frame = document.createElement("iframe");
  frame.className = "c3-frame";
  frame.setAttribute("tabindex", "-1");           // Space must keep reaching the slideshow, never the frame
  frame.setAttribute("referrerpolicy", "no-referrer");
  frameFor = src;
  told = { privacy: privacyOn() };
  frame.src = frameSrc(src, told.privacy);
  // Say it all again once the page is listening (it can't hear anything sent before it loaded).
  frame.addEventListener("load", () => { const v = told.visible; told = {}; tell("privacy", privacyOn()); if (v != null) tell("visible", v); });
  stage.appendChild(frame);
}

async function probe(src) {
  const ac = new AbortController();
  const t = setTimeout(() => ac.abort(), PROBE_TIMEOUT_MS);
  try {
    await fetch(probeUrl(src), { mode: "no-cors", cache: "no-store", signal: ac.signal });
    return true;
  } catch {
    return false;
  } finally {
    clearTimeout(t);
  }
}

export async function render(el, data, slide) {
  if (!document.getElementById("css-c3")) document.head.insertAdjacentHTML("beforeend", `<style id="css-c3">${CSS}</style>`);
  const stage = el.parentElement || document.body;
  const src = data.src;
  if (!frame || frameFor !== src || !frame.isConnected) makeFrame(src, stage);
  frame.style.setProperty("--fade", el.style.getPropertyValue("--fade") || "1200ms");

  const showDown = () => {
    const d = downText(src, lastOk);
    el.innerHTML = `<div class="c3-down"><div class="card"><div class="t">${esc(d.title)}</div>`
      + `<div class="s">${esc(d.sub)}</div><div class="w">${esc(d.when)} · Cluster 3D comes back by itself</div></div></div>`;
  };
  const check = async () => {
    const ok = await probe(src);
    if (ok) lastOk = Date.now();
    if (ok && reachable === false) makeFrame(src, stage);   // it showed Chrome's error page or a dead frame: reload
    reachable = ok;
    if (ok) el.innerHTML = ""; else showDown();
    sync();
  };
  // The frame shows while this showing's layer is on and the control page answers; the page draws only then.
  const sync = () => {
    const on = el.classList.contains("on") && el.isConnected && reachable !== false;
    frame.classList.toggle("on", on);
    tell("visible", on);
  };
  await check();
  const timer = setInterval(check, PROBE_EVERY_MS);
  const onClass = new MutationObserver(sync);
  onClass.observe(el, { attributes: true, attributeFilter: ["class"] });
  const onGone = new MutationObserver(() => {
    if (el.isConnected) return;
    clearInterval(timer); sync(); onClass.disconnect(); onGone.disconnect();
  });
  if (el.parentElement) onGone.observe(el.parentElement, { childList: true });
  sync();
  return {};
}
