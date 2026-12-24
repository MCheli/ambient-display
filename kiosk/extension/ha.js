// On Home Assistant: answer the watchdog, show the way back, and go back by itself after a quiet spell.
// Answer the watchdog, but in front only once a new picture was drawn: a page can stop drawing while its code runs on.
chrome.runtime.onMessage.addListener((m, _, reply) => {
  if (m !== "ping") return false;
  if (document.visibilityState !== "visible") reply("pong");
  else requestAnimationFrame(() => reply("pong"));
  return true;   // the reply comes with the next picture, or never
});

const quiet = () => Number(sessionStorage.kioskQuietMs) || CFG.quietMs;   // the test sets a short one
let last = Date.now();
const touched = () => { last = Date.now(); };
for (const e of ["pointerdown", "pointermove", "keydown", "wheel", "touchmove"])
  addEventListener(e, touched, {capture: true, passive: true});
document.addEventListener("visibilitychange", touched);

const back = () => chrome.runtime.sendMessage("close");
setInterval(async () => {
  if (document.visibilityState !== "visible" || Date.now() - last <= quiet()) return;
  touched();
  await back();
  // Nobody is here: start over behind the slides, so the next tap opens the first page and not a half-open dialog.
  if (!location.pathname.startsWith("/auth/")) location.replace(CFG.ha);
}, 1000);

const button = document.createElement("button");
button.id = "kiosk-back";
button.textContent = "Show display";
button.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:2147483647;padding:14px 20px;border:0;" +
  "border-radius:24px;font:600 16px system-ui,sans-serif;color:#0b0d10;background:#7cc0ff;box-shadow:0 2px 8px #0006";
button.addEventListener("click", back);
const put = () => document.body && !button.isConnected && document.body.append(button);
document.addEventListener("DOMContentLoaded", put);
setInterval(put, 2000);
