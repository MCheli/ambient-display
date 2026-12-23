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
// Home Assistant down with its tab in front: a tap or a minute goes back to the slides.
const back = () => { if (to === CFG.ha) chrome.runtime.sendMessage("close"); };
addEventListener("click", back);
setInterval(() => { if (document.visibilityState === "visible") back(); }, 60000);
