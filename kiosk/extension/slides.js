chrome.runtime.onMessage.addListener((m,_,r)=>{ if(m==="ping") r("pong"); });
