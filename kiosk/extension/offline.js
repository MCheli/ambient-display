// Shown while a page can't be reached: a clock, a plain message, and a retry every 5 seconds.
const to = new URLSearchParams(location.search).get("to") === CFG.ha ? CFG.ha : CFG.slides;
const el = id => document.getElementById(id);
el("why").textContent = `Can't reach ${to === CFG.ha ? "Home Assistant" : "the house server"}. Trying again every few seconds.`;
const tick = () => {
  const now = new Date();
  el("time").textContent = now.toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit"}).replace(/\s?[AP]M/i, "");
  el("date").textContent = now.toLocaleDateString("en-US", {weekday: "long", month: "long", day: "numeric"});
};
tick();
setInterval(tick, 1000);
setInterval(async () => {
  try {
    await fetch(to, {mode: "no-cors", cache: "no-store", signal: AbortSignal.timeout(4000)});
    location.replace(to);
  } catch { /* still unreachable */ }
}, 5000);
// A tap goes to the other page, as on the pages themselves. Home Assistant's waiting page also gives way by itself.
const other = () => chrome.runtime.sendMessage(to === CFG.ha ? "close" : "open");
addEventListener("click", other);
if (to === CFG.ha) setInterval(() => { if (document.visibilityState === "visible") other(); }, 60000);
