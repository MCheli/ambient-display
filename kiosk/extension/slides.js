// On the slideshow: answer the watchdog, and turn a tap anywhere into "open Home Assistant".
// Answer the watchdog, but in front only once a new picture was drawn: a page can stop drawing while its code runs on.
chrome.runtime.onMessage.addListener((m, _, reply) => {
  if (m !== "ping") return false;
  if (document.visibilityState !== "visible") reply("pong");
  else requestAnimationFrame(() => reply("pong"));
  return true;   // the reply comes with the next picture, or never
});

// A clear sheet over the whole page takes the touch, because a slide can hold another site's page
// (the 3D cluster map) and a touch in there never reaches this one.
const sheet = document.createElement("div");
sheet.id = "kiosk-sheet";
sheet.style.cssText = "position:fixed;inset:0;z-index:2147483647;cursor:none;touch-action:none";
// "click" and not "pointerdown": the finger is up again by then, so Home Assistant can't get half a touch.
sheet.addEventListener("click", () => chrome.runtime.sendMessage("open"));
const put = () => document.body && !sheet.isConnected && document.body.append(sheet);
document.addEventListener("DOMContentLoaded", put);
setInterval(put, 2000);
