// Two tabs, kept open: the slideshow (in front) and Home Assistant (warm, behind). Tap: HA in front. Quiet spell: slides back.
importScripts("config.js");
const own=chrome.runtime.getURL("offline.html");
const is=(t,u)=>{const x=t.pendingUrl||t.url||"";return x.startsWith(u)||x.startsWith(own+"?to="+encodeURIComponent(u))};
let busy=null;
const ensure=()=>busy??=(async()=>{
  let tabs=await chrome.tabs.query({}),s=tabs.find(t=>is(t,CFG.slides)),h=tabs.find(t=>is(t,CFG.ha));
  if(!s) s=await chrome.tabs.create({url:CFG.slides,active:true});
  if(!h) h=await chrome.tabs.create({url:CFG.ha,active:false});
  for(const t of tabs) if(t.id!==s.id&&t.id!==h.id) await chrome.tabs.remove(t.id).catch(()=>{});
  return {s,h};
})().finally(()=>busy=null);
const show=async w=>chrome.tabs.update((await ensure())[w].id,{active:true});
chrome.runtime.onStartup.addListener(()=>show("s")); chrome.runtime.onInstalled.addListener(()=>show("s"));
chrome.runtime.onMessage.addListener(m=>{ if(m==="open") show("h"); if(m==="close") show("s"); });
// A page that can't load (server down, Wi-Fi not up yet) becomes the local waiting page, which retries.
chrome.webNavigation.onErrorOccurred.addListener(d=>{ if(d.frameId===0&&d.error!=="net::ERR_ABORTED"&&/^https?:/.test(d.url))
  chrome.tabs.update(d.tabId,{url:own+"?to="+encodeURIComponent(d.url.startsWith(CFG.ha)?CFG.ha:CFG.slides)}).catch(()=>{}); });
// Watchdog: a page that stops answering (frozen, crashed, stuck in a dialog) is replaced, and the slides come to the front.
const answers=t=>Promise.race([chrome.tabs.sendMessage(t.id,"ping").then(r=>r==="pong",()=>false),new Promise(r=>setTimeout(()=>r(false),5000))]);
const check=async()=>{ const both=await ensure();
  for(const [k,u] of [["s",CFG.slides],["h",CFG.ha]]){ const t=both[k]; if((t.url||"").startsWith(own)||t.status==="loading"||await answers(t)||await answers(t)) continue;
    console.warn("not answering, replacing",u); const n=await chrome.tabs.create({url:u,active:false});
    if(t.active) await chrome.tabs.update(k==="s"?n.id:both.s.id,{active:true}); await chrome.tabs.remove(t.id).catch(()=>{}); } };
chrome.alarms.create("check",{periodInMinutes:0.5}); chrome.alarms.onAlarm.addListener(check);
