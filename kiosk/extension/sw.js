// Two tabs, kept open: the slideshow in front and Home Assistant warm behind it.
// A tap on the slides brings Home Assistant to the front; a quiet spell or its button brings the slides back.
importScripts("config.js");

const WAITING = chrome.runtime.getURL("offline.html");
const waitingFor = (url, why = "") => `${WAITING}?to=${encodeURIComponent(url)}&why=${encodeURIComponent(why)}`;
const shows = (tab, url) => {
  const at = tab.pendingUrl || tab.url || "";
  return at.startsWith(url) || at.startsWith(waitingFor(url));
};

// Find or open both tabs and close everything else. One run at a time, or two callers would each open a pair.
let running = null;
const ensure = () => running ??= (async () => {
  const tabs = await chrome.tabs.query({});
  const open = async (url, active) =>
    tabs.find(t => shows(t, url)) || await chrome.tabs.create({url, active});
  const slides = await open(CFG.slides, true);
  const ha = await open(CFG.ha, false);
  for (const t of [slides, ha]) await chrome.tabs.update(t.id, {autoDiscardable: false}).catch(() => {});
  for (const t of tabs)
    if (t.id !== slides.id && t.id !== ha.id) await chrome.tabs.remove(t.id).catch(() => {});
  return {slides, ha};
})().finally(() => { running = null; });

const show = async which => chrome.tabs.update((await ensure())[which].id, {active: true});

chrome.runtime.onStartup.addListener(() => show("slides"));
chrome.runtime.onInstalled.addListener(() => show("slides"));
chrome.runtime.onMessage.addListener((m, _, reply) => {
  if (m !== "open" && m !== "close") return false;
  show(m === "open" ? "ha" : "slides").then(() => reply(true), () => reply(false));
  return true;   // the reply comes later
});

// A page that can't load (server down, network not up yet) becomes the local waiting page, which retries.
chrome.webNavigation.onErrorOccurred.addListener(d => {
  if (d.frameId !== 0 || d.error === "net::ERR_ABORTED" || !/^https?:/.test(d.url)) return;
  const url = d.url.startsWith(CFG.ha) ? CFG.ha : CFG.slides;
  chrome.tabs.update(d.tabId, {url: waitingFor(url, d.error)}).catch(() => {});
});

// Watchdog, every 30 s: a page that stops answering (frozen, crashed, no longer drawing) is replaced, and the slides
// come to the front.
// One that is still loading after 75 s (the server took the connection and went quiet) becomes the waiting page.
const STUCK_MS = 75000;
const AGAIN_MS = 300000;   // with the monitor off no page draws: don't replace one after the other
const answers = tab => Promise.race([
  chrome.tabs.sendMessage(tab.id, "ping").then(r => r === "pong", () => false),
  new Promise(done => setTimeout(() => done(false), 5000)),
]);
const check = async () => {
  const tabs = await ensure();
  // loading: tab id -> since when. Kept in the session, because this worker naps between checks.
  let {loading = {}, replacedAt = 0} = await chrome.storage.session.get(["loading", "replacedAt"]);
  for (const which of ["slides", "ha"]) {
    const tab = tabs[which];
    if ((tab.url || "").startsWith(WAITING)) continue;
    const stuck = tab.status === "loading";
    if (!stuck) delete loading[tab.id];
    else if (Date.now() - (loading[tab.id] ??= Date.now()) < STUCK_MS) continue;
    if (await answers(tab) || await answers(tab)) continue;
    if (!stuck && Date.now() - replacedAt < AGAIN_MS) continue;
    if (!stuck) replacedAt = Date.now();
    console.warn(stuck ? "stuck loading, replacing" : "not answering, replacing", which);
    const fresh = await chrome.tabs.create({url: stuck ? waitingFor(CFG[which], "stuck loading") : CFG[which], active: false});
    if (tab.active) await chrome.tabs.update(which === "slides" ? fresh.id : tabs.slides.id, {active: true});
    await chrome.tabs.remove(tab.id).catch(() => {});
    delete loading[tab.id];
  }
  await chrome.storage.session.set({loading, replacedAt});
};
chrome.alarms.create("check", {periodInMinutes: 0.5});
chrome.alarms.onAlarm.addListener(check);
