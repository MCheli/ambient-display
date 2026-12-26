// Knowledge slide: the knowledge app's ambient page (a dreamy 3D graph of Mark's notes drifting through space) in a
// full-screen iframe, no header, no border.
// Data: source "knowledge" -> { src: "https://knowledge.markcheli.com/ambient#key=kn_…" }. The key is only ever in
// the fragment: the browser never sends a fragment anywhere, the page reads it and uses it as an X-API-Key header.
// On the wall server the address is the server's own "/ambient" with a stand-in key; the server adds the real one.
//
// Privacy: this slide is NOT "private" (Mark's call: the knowledge web stays up in privacy mode, just without the
// snippets of text). It follows the display's privacy state instead: `&privacy=1` in the fragment when the frame is
// made, and a postMessage {type: "privacy", value} to the page whenever the state changes afterwards (lib.js
// privacyOn / onPrivacy, fed by /api/config every 5 s), so no reload. The wall server also leaves the snippets out
// of the graph it hands over in privacy mode, so there the frame is made again when privacy mode ends.
//
// The iframe is made once and kept alive across rotations: it lives beside the layers in #stage and fades with
// this slide's layer (the page needs 2–3 s for its first layout, and the graph keeps drifting between showings).
// On the wall server's own copy the page is told when it is out of sight and stops drawing then: a Raspberry Pi has
// better things to do than fly a hidden camera. The Mac keeps it drifting.
// Moving an iframe in the DOM reloads it, so it is never moved; the layer itself stays empty (transparent).
import { onPrivacy, privacyOn } from "../lib.js";

const CSS = `
.kn-frame { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; background: transparent; opacity: 0;
  pointer-events: none; transition: opacity var(--fade, 1200ms) ease; }
.kn-frame.on { opacity: 1; }
`;

// The iframe address for the display's privacy state: privacy=1 added to (or dropped from) the fragment, the key
// left where it is. Nothing ever goes in a query string.
export function frameSrc(src, privacy) {
  const [base, frag = ""] = String(src).split(/#(.*)/s);
  const parts = frag.split("&").filter(p => p && !/^privacy=/.test(p));
  if (privacy) parts.push("privacy=1");
  return base + (parts.length ? "#" + parts.join("&") : "");
}
export const frameOrigin = (src, page = globalThis.location?.href) => new URL(src, page).origin;

export const pausesHidden = src => String(src).startsWith("/");   // only the wall server hands out a relative address

let frame = null, frameFor = null, told = null;   // the one iframe, the data.src it was made for, the privacy it was last told
let seen = null;                                  // ... and whether it was last told it is on screen

function tell(privacy) {
  if (!frame?.contentWindow || told === privacy) return;
  if (told === true && !privacy && pausesHidden(frameFor)) {
    // The wall server keeps the snippets out of the graph while privacy mode is on, so the page it loaded then
    // has none to show: a fresh frame fetches them.
    const stage = frame.parentElement, on = frame.classList.contains("on");
    makeFrame(frameFor, stage).classList.toggle("on", on);
    return;
  }
  told = privacy;
  frame.contentWindow.postMessage({ type: "privacy", value: privacy }, frameOrigin(frameFor));
}
function tellSeen(on) {
  if (!frame?.contentWindow || seen === on || !pausesHidden(frameFor)) return;
  seen = on;
  frame.contentWindow.postMessage({ type: "visible", value: on }, frameOrigin(frameFor));
}
if (typeof document !== "undefined") onPrivacy(tell);   // (node runs the pure helpers in tests)

function makeFrame(src, stage) {
  frame?.remove();
  frame = document.createElement("iframe");
  frame.className = "kn-frame";
  frame.setAttribute("tabindex", "-1");           // Space must keep reaching the slideshow, never the frame
  frame.setAttribute("referrerpolicy", "no-referrer");
  frame.setAttribute("allowtransparency", "true");
  frameFor = src;
  told = privacyOn();
  frame.src = frameSrc(src, told);
  // The page may have missed a message sent before it was listening: say it again once it has loaded.
  frame.addEventListener("load", () => { told = seen = null; tell(privacyOn()); tellSeen(frame.classList.contains("on")); });
  stage.appendChild(frame);
  return frame;
}

export async function render(el, data, slide) {
  if (!document.getElementById("css-kn")) document.head.insertAdjacentHTML("beforeend", `<style id="css-kn">${CSS}</style>`);
  const stage = el.parentElement || document.body;
  if (!frame || frameFor !== data.src || !frame.isConnected) makeFrame(data.src, stage);
  else tell(privacyOn());
  frame.style.setProperty("--fade", el.style.getPropertyValue("--fade") || "1200ms");
  // Follow this showing's layer: visible while the layer is "on", gone when the layer is taken down.
  const sync = () => tellSeen(frame.classList.toggle("on", el.classList.contains("on") && el.isConnected));
  const onClass = new MutationObserver(sync);
  onClass.observe(el, { attributes: true, attributeFilter: ["class"] });
  const onGone = new MutationObserver(() => { if (!el.isConnected) { sync(); onClass.disconnect(); onGone.disconnect(); } });
  if (el.parentElement) onGone.observe(el.parentElement, { childList: true });
  sync();
  return {};
}
