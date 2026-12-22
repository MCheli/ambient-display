// Real Chromium in kiosk mode on a virtual screen, driven over raw DevTools (no Playwright focus emulation).
const cp=require('child_process'),fs=require('fs');const wait=ms=>new Promise(r=>setTimeout(r,ms));
const S='http://127.0.0.1:8765/',H='http://127.0.0.1:8123/',P=+(process.env.PORT||9333);const log=(...a)=>console.log(new Date().toISOString().slice(14,22),...a);
const bin=cp.execSync('ls /ms-playwright/chromium-*/chrome-linux*/chrome').toString().trim();
const start=()=>cp.spawn('xvfb-run',['-a','-s','-screen 0 1024x600x24',bin,'--kiosk',S,'--no-sandbox','--no-first-run','--noerrdialogs','--disable-infobars','--password-store=basic','--user-data-dir=/tmp/p','--load-extension=/ext','--disable-extensions-except=/ext','--remote-debugging-port='+P,'--window-size=1024,600','--touch-events=enabled'],{stdio:'ignore',detached:true});
const list=async()=>(await(await fetch(`http://127.0.0.1:${P}/json`)).json()).filter(t=>t.type==='page');
const cmd=(t,m,p={})=>new Promise((ok,no)=>{const w=new WebSocket(t.webSocketDebuggerUrl);w.onopen=()=>w.send(JSON.stringify({id:1,method:m,params:p}));w.onmessage=e=>{const d=JSON.parse(e.data);if(d.id===1){w.close();d.error?no(Error(JSON.stringify(d.error))):ok(d.result)}};w.onerror=()=>no(Error('ws'));setTimeout(()=>{no(Error('timeout '+m+' '+t.url));try{w.close()}catch{}},9000)});
const ev=async(t,x)=>(await cmd(t,'Runtime.evaluate',{expression:x,awaitPromise:true,returnByValue:true})).result.value;
const g=async u=>(await list()).find(t=>t.url.startsWith(u));
const front=async()=>{const o=[];for(const t of await list())if(await ev(t,'document.visibilityState').catch(e=>(log('  (no answer:',t.url,e.message.slice(0,40)+')'),''))==='visible')o.push(t.url.includes('offline')?'waiting page':t.url.startsWith(S)?'slides':t.url.startsWith(H)?'HA':t.url);return o.join('+')};
const tap=async(t,x,y)=>{const w=new WebSocket(t.webSocketDebuggerUrl);await new Promise(r=>w.onopen=r);w.send(JSON.stringify({id:1,method:'Input.dispatchTouchEvent',params:{type:'touchStart',touchPoints:[{x,y}]}}));w.send(JSON.stringify({id:2,method:'Input.dispatchTouchEvent',params:{type:'touchEnd',touchPoints:[]}}));await wait(300);w.close()};
const shot=async(t,n)=>fs.writeFileSync('/shots/'+n,Buffer.from((await cmd(t,'Page.captureScreenshot')).data,'base64'));
(async()=>{let p=start();await wait(9000);log('boot, nothing touched ->',await front(),'| tabs',(await list()).length);
let h=await g(H);log('HA behind it, signed in as',await ev(h,`JSON.stringify([document.querySelector('home-assistant')?.hass?.user?.name,document.querySelector('home-assistant')?.hass?.user?.is_admin])`));
await shot(await g(S),'flow-1-slides.png');await ev(h,'sessionStorage.kioskQuietMs=6000;location.reload()');await wait(4000);
let a=Date.now();await tap(await g(S),500,300);while(await front()!=='HA'&&Date.now()-a<5000)await wait(20);log('tap ->',await front(),'after',Date.now()-a,'ms');await wait(1000);await shot(await g(H),'flow-2-ha.png');
await wait(3000);await tap(await g(H),700,500);await wait(4000);log('touched again, 4 s later ->',await front());await wait(3500);log('quiet 6 s (test value) ->',await front());
await tap(await g(S),500,300);await wait(1000);log('tap ->',await front());const r=JSON.parse(await ev(await g(H),`JSON.stringify((r=>[r.x+r.width/2,r.y+r.height/2])(document.querySelector('#kiosk-back').getBoundingClientRect()))`));await tap(await g(H),...r);await wait(500);log('back button ->',await front());
if(process.env.OFF){fs.writeFileSync('/lab/stop','1');await wait(2500);await ev(await g(S),'location.reload()').catch(()=>{});await wait(3000);log('server stopped ->',await front());const o=(await list()).find(t=>t.url.includes('offline'));if(o)await shot(o,'flow-3-offline.png');fs.rmSync('/lab/stop');await wait(10000);log('server back ->',await front());}
process.kill(-p.pid,'SIGKILL');await wait(1500);p=start();await wait(9000);log('killed and restarted (power cut) ->',await front(),'| tabs',(await list()).length,'| HA user',await ev(await g(H),`document.querySelector('home-assistant')?.hass?.user?.name`));
process.kill(-p.pid,'SIGKILL');process.exit(0)})().catch(e=>{console.log('ERR',e.stack);process.exit(1)});
