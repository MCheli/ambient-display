const to=new URLSearchParams(location.search).get("to"); const name=to.includes(":8123")?"Home Assistant":"the house server";
m.textContent=`Can't reach ${name}. Trying again every few seconds.`;
const f=()=>{const n=new Date();c.textContent=n.toLocaleTimeString("en-US",{hour:"numeric",minute:"2-digit"}).replace(/ .M/,"");d.textContent=n.toLocaleDateString("en-US",{weekday:"long",month:"long",day:"numeric"});};f();setInterval(f,1000);
setInterval(async()=>{try{await fetch(to,{mode:"no-cors",cache:"no-store",signal:AbortSignal.timeout(4000)});location.replace(to);}catch{}},5000);
