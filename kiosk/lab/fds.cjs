// Real Chromium in kiosk mode on a virtual screen, driven over raw DevTools (no Playwright focus emulation).
const cp=require('child_process'),fs=require('fs');const wait=ms=>new Promise(r=>setTimeout(r,ms));
const S='http://127.0.0.1:8765/',H='http://127.0.0.1:8123/',P=+(process.env.PORT||9333);const log=(...a)=>console.log(new Date().toISOString().slice(14,22),...a);
const bin=cp.execSync('ls /ms-playwright/chromium-*/chrome-linux*/chrome').toString().trim();
const start=()=>cp.spawn('xvfb-run',['-a','-s','-screen 0 1024x600x24',bin,'--kiosk','--no-sandbox','--no-first-run','--noerrdialogs','--disable-infobars','--password-store=basic','--user-data-dir=/tmp/p','--load-extension=/ext','--disable-extensions-except=/ext','--remote-debugging-port='+P,'--window-size=1024,600','--touch-events=enabled','data:text/html,<body style=background:%230b0d10>'],{stdio:'ignore',detached:true});
const list=async()=>(await(await fetch(`http://127.0.0.1:${P}/json`)).json()).filter(t=>t.type==='page');
const cmd=(t,m,p={})=>new Promise((ok,no)=>{const w=new WebSocket(t.webSocketDebuggerUrl);w.onopen=()=>w.send(JSON.stringify({id:1,method:m,params:p}));w.onmessage=e=>{const d=JSON.parse(e.data);if(d.id===1){w.close();d.error?no(Error(JSON.stringify(d.error))):ok(d.result)}};w.onerror=()=>no(Error('ws'));setTimeout(()=>{no(Error('timeout '+m+' '+t.url));try{w.close()}catch{}},9000)});
const ev=async(t,x)=>(await cmd(t,'Runtime.evaluate',{expression:x,awaitPromise:true,returnByValue:true})).result.value;
const g=async u=>(await list()).find(t=>t.url.startsWith(u));
const front=async()=>{const o=[];for(const t of await list())if(await ev(t,'document.visibilityState').catch(e=>(log('  (no answer:',t.url,e.message.slice(0,40)+')'),''))==='visible')o.push(t.url.includes('offline')?'waiting page':t.url.startsWith(S)?'slides':t.url.startsWith(H)?'HA':t.url);return o.join('+')};
const tap=async(t,x,y)=>{const w=new WebSocket(t.webSocketDebuggerUrl);await new Promise(r=>w.onopen=r);w.send(JSON.stringify({id:1,method:'Input.dispatchTouchEvent',params:{type:'touchStart',touchPoints:[{x,y}]}}));w.send(JSON.stringify({id:2,method:'Input.dispatchTouchEvent',params:{type:'touchEnd',touchPoints:[]}}));await wait(300);w.close()};
const shot=async(t,n)=>fs.writeFileSync('/shots/'+n,Buffer.from((await cmd(t,'Page.captureScreenshot')).data,'base64'));
const fds=()=>cp.execSync("pgrep -f '[t]ype=renderer'").toString().trim().split('\n').map(q=>{let n=0,d=0;try{for(const f of fs.readdirSync('/proc/'+q+'/fd')){n++;try{if(fs.readlinkSync('/proc/'+q+'/fd/'+f).includes('(deleted)')||fs.readlinkSync('/proc/'+q+'/fd/'+f).includes('/dev/shm'))d++}catch{}}}catch{}return q+':'+n+'/'+d}).join(' ');
(async()=>{let p=start();for(let k=0;k<40;k++){await wait(1500);if(await g(S).catch(()=>0))break}await wait(6000);
const pip=async()=>ev(await g(S),'document.querySelector("#pips .on")?.textContent+" iframe:"+(!!document.querySelector("iframe"))');
log('start',fds(),await pip());
for(let i=0;i<48;i++){await ev(await g(S),'document.dispatchEvent(new KeyboardEvent("keydown",{code:"Space"}))');await wait(3200);if(i<8||i%8==7)log(i+1,fds(),await pip())}
await cmd(await g(S),'HeapProfiler.collectGarbage').catch(()=>{});await wait(3000);log('after gc',fds());
process.kill(-p.pid,'SIGKILL');process.exit(0)})().catch(e=>{console.log('ERR',e.stack);process.exit(1)})
