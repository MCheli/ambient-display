// Cluster 3D slide (experimental, "Jurassic Park computer system"): the same pods as the Cluster map slide, as
// hexagonal columns standing on a dark grid floor, in the control page's honeycomb layout (web/hexmap.js). The
// camera drifts between namespaces like a screensaver while a terminal-style HUD says what is what.
//   height        memory in use (log scale, like the map's Memory mode)
//   colour        cycles every `colourSeconds` (12): CPU, Health, Network, Since deploy (the map's ramps)
//   red ring      fast double pulse at the foot: a pod restarting now (the control page's `restarting`, which leaves
//                 out the restarts a node boot causes); fixed rate, the same in every colour mode
//   teal ring     one slow ring: its workload was rolled out in the last 30 min (hexmap.js recentlyDeployed; not Job
//                 runs, not pods the node boot recreated). Healthy, settled pods have no ring.
//   beam         a light beam straight up from a pod that's not ready (amber) or failing (red)
//   ◆ marker      over a namespace that alerts mentioned in the last 24 h, with the count on its label; while the
//                 camera is on that namespace a panel lists its alerts (title, firing or recovered, when, the
//                 triage note from the control page if someone wrote one). Privacy mode shows only the count.
//   bright glow   the column is in the top of the colour scale (the map's glow)
// Nothing else moves on its own (no floor sweep, no scan bands up the columns): motion always means one of these.
// Data: source "servermap". Options: colourSeconds (12), focusSeconds (9, time per camera stop).
// three.js r170 is vendored in web/vendor/three (MIT), so it works offline. Everything is a handful of draw calls:
// columns, edges, rings, beams and floor pads are each one instanced draw. The render loop runs only while the slide
// is in the page and the page is visible, and everything is disposed when the slideshow takes the layer away.
// Previews: ?slide=server3d&t=<seconds> shows the timeline frozen at that point (camera position, colour mode).
import * as THREE from "../vendor/three/three.module.min.js";
import { esc, tickHeader, privacyOn } from "../lib.js";
import { MODES, STATUS, HEAT, FRESH, HEALTH_WORD, NO_DATA, sortedNamespaces, worldLayout, cameraStops, scaleFor, tileRgb,
  tileT, glows, valueAt, fmt, bytes, cores, podLabel, hexToRgb, ringKind } from "../hexmap.js";

const COLOURS = ["cpu", "health", "network", "deploy"];
const HEIGHT_MAX = 6, HEIGHT_MIN = 0.22;

const CSS = `
.s3-root { position: absolute; inset: 0; overflow: hidden; background: #020507; }
.s3-root canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
.s3-fx { position: absolute; inset: 0; pointer-events: none;
  background: repeating-linear-gradient(0deg, rgb(0 0 0 / 22%) 0 1px, transparent 1px 3px),
              radial-gradient(ellipse at center, transparent 55%, rgb(0 0 0 / 65%) 100%); }
.s3-hud { position: absolute; color: #6fe7ff; font-family: "SF Mono", Menlo, Monaco, monospace; text-shadow: 0 0 .6vh rgb(80 220 255 / 55%);
  letter-spacing: .04em; pointer-events: none; }
.s3-panel { background: rgb(2 12 16 / 80%); border: 1px solid rgb(90 220 255 / 35%); border-radius: .4vh; padding: 1.6vh 1.4vw;
  box-shadow: 0 0 2.4vh rgb(40 200 255 / 12%) inset; }
.s3-tl { left: 2.4vw; top: 3vh; font-size: 2vh; line-height: 1.55; }
.s3-tl .t { font-size: 3vh; font-weight: 700; color: #b8f5ff; letter-spacing: .08em; }
.s3-tl .cur { display: inline-block; width: 1.1vh; height: 2.4vh; background: #6fe7ff; vertical-align: -.4vh; margin-left: .4vw; animation: s3-blink 1s steps(1) infinite; }
@keyframes s3-blink { 50% { opacity: 0; } }
.s3-grid { display: grid; grid-template-columns: auto auto auto auto; gap: .2vh 1.6vw; margin-top: 1vh; }
.s3-grid span { color: #3fa9c4; }
.s3-grid b { color: #e6fbff; font-weight: 600; font-variant-numeric: tabular-nums; }
.s3-grid b.warn { color: #ffc24a; } .s3-grid b.bad { color: #ff6b5a; }
.s3-tr { right: 2.4vw; top: 3vh; text-align: right; }
.s3-tr .clock { font-size: 7vh; font-weight: 300; color: #d9fbff; line-height: 1; font-variant-numeric: tabular-nums; }
.s3-tr .clock .ampm { font-size: 2.4vh; margin-left: .4vw; color: #6fe7ff; }
.s3-tr .date { font-size: 2vh; margin-top: .8vh; }
.s3-tr .fps { font-size: 1.5vh; color: #2f7f94; margin-top: .6vh; }
.s3-stale { color: #ff6b5a; font-size: 2.2vh; margin-top: 1vh; animation: s3-blink 1.4s steps(1) infinite; }
.s3-bl { left: 2.4vw; bottom: 6vh; font-size: 2vh; line-height: 1.5; min-width: 30vw; }
.s3-bl .row { display: grid; grid-template-columns: 11vw 1fr; align-items: center; gap: 1vw; margin: .5vh 0; }
.s3-bl .k { color: #3fa9c4; }
.s3-bl .v { color: #e6fbff; font-weight: 600; }
.s3-bl .mode { font-size: 3.2vh; color: #fff; font-weight: 700; letter-spacing: .06em; }
.s3-ramp { height: 1.6vh; border-radius: .2vh; margin-top: .6vh; }
.s3-ticks { display: flex; justify-content: space-between; font-size: 1.7vh; color: #a9eefc; margin-top: .3vh; font-variant-numeric: tabular-nums; }
.s3-health { display: flex; gap: 1.2vw; font-size: 1.8vh; flex-wrap: wrap; margin-top: .4vh; }
.s3-sw { display: inline-block; width: 1.6vh; height: 1.6vh; border-radius: .2vh; vertical-align: -.25vh; margin-right: .4vw; }
.s3-keys { margin-top: 1vh; font-size: 1.75vh; color: #a9eefc; display: grid; gap: .3vh; }
.s3-keys i { font-style: normal; display: inline-block; width: 2.4vh; text-align: center; margin-right: .5vw; }
.s3-br { right: 2.4vw; bottom: 6vh; width: 30vw; font-size: 1.9vh; line-height: 1.5; }
.s3-br .k { color: #3fa9c4; font-size: 1.7vh; letter-spacing: .14em; }
.s3-br .ns { font-size: 3.6vh; font-weight: 700; color: #fff; letter-spacing: .04em; margin: .3vh 0 .8vh; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.s3-br .pod { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: 1vw; color: #cdf7ff; }
.s3-br .pod span:first-child { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.s3-br .pod span { font-variant-numeric: tabular-nums; }
.s3-br .bad { color: #ff6b5a; } .s3-br .warn { color: #ffc24a; }
.s3-br .in { animation: s3-in .7s ease-out; }
.s3-al { right: 2.4vw; top: 17vh; width: 36vw; font-size: 2vh; line-height: 1.4; border-color: rgb(255 194 74 / 45%);
  box-shadow: 0 0 2.4vh rgb(255 170 40 / 12%) inset; transition: opacity .6s; }
.s3-al.off { opacity: 0; }
.s3-al .k { color: #ffc24a; font-size: 1.8vh; letter-spacing: .14em; margin-bottom: .6vh; }
.s3-al .it { padding: 1vh 0; border-top: 1px solid rgb(255 194 74 / 18%); }
.s3-al .it:first-of-type { border-top: 0; padding-top: .2vh; }
.s3-al .ti { font-size: 2.5vh; color: #fff; font-weight: 600; letter-spacing: .02em; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; }
.s3-al .st { font-size: 1.9vh; margin-top: .3vh; color: #a9eefc; font-variant-numeric: tabular-nums; }
.s3-al .st b { font-weight: 700; letter-spacing: .08em; margin-right: .6vw; }
.s3-al .firing b { color: #ff6b5a; } .s3-al .recovered b { color: #5fe08a; } .s3-al .quiet b, .s3-al .alert b { color: #ffc24a; }
.s3-al .rv { color: #8fd8ff; }
.s3-al .nt { font-size: 2vh; color: #e6fbff; margin-top: .4vh; font-style: italic; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; }
.s3-al .more { color: #ffc24a; font-size: 1.8vh; margin-top: .4vh; }
.s3-al.in .it { animation: s3-in .7s ease-out both; }
@keyframes s3-in { from { opacity: 0; transform: translateY(.8vh); } to { opacity: 1; transform: none; } }
.s3-labels { position: absolute; inset: 0; pointer-events: none; }
.s3-label { position: absolute; left: 0; top: 0; font-family: "SF Mono", Menlo, monospace; color: #8ff0ff; font-size: 1.7vh; white-space: nowrap;
  text-align: center; text-shadow: 0 0 .5vh #000, 0 0 1vh rgb(60 200 255 / 60%); will-change: transform, opacity; transition: opacity .5s ease; }
.s3-label b { display: block; font-weight: 700; letter-spacing: .06em; color: #dffbff; }
.s3-label small { color: #49b3cf; font-size: 1.4vh; }
.s3-label.warn b { color: #ffc24a; } .s3-label.bad b { color: #ff6b5a; }
.s3-label .al { color: #ffc24a; }
.s3-label.focus b { font-size: 2.6vh; color: #fff; }
`;

// ------------------------------------------------------------------ shaders
const COLUMN_VS = `
attribute vec2 aPos; attribute float aH; attribute vec3 aCol; attribute vec2 aFx;
varying vec3 vCol; varying vec3 vN; varying float vY; varying vec3 vW; varying vec2 vFx;
void main() {
  vec3 p = position; vY = p.y; p.y *= aH;
  vW = vec3(p.x + aPos.x, p.y, p.z + aPos.y);
  vCol = aCol; vN = normal; vFx = aFx;
  gl_Position = projectionMatrix * viewMatrix * vec4(vW, 1.0);
}`;
const COLUMN_FS = `
uniform float uTime; uniform vec3 uCam; uniform vec3 uFog; uniform vec2 uFogRange;
varying vec3 vCol; varying vec3 vN; varying float vY; varying vec3 vW; varying vec2 vFx;
void main() {
  vec3 n = normalize(vN);
  float top = step(0.5, n.y);
  float diff = 0.38 + 0.62 * max(dot(n, normalize(vec3(0.45, 0.85, 0.3))), 0.0);
  vec3 c = vCol * diff * mix(0.35 + 0.65 * vY, 1.25, top);
  vec3 V = normalize(uCam - vW);
  c += vCol * pow(1.0 - max(dot(n, V), 0.0), 3.0) * 0.55;
  c += vCol * vFx.x * (0.35 + 0.25 * sin(uTime * 3.0));
  c *= mix(1.0, 0.45, vFx.y);
  float fog = smoothstep(uFogRange.x, uFogRange.y, length(uCam - vW));
  gl_FragColor = vec4(mix(c, uFog, fog), 1.0);
}`;
const EDGE_VS = `
attribute vec2 aPos; attribute float aH; attribute vec3 aCol; attribute vec2 aFx;
varying vec3 vCol; varying vec3 vW; varying float vY;
void main() {
  vec3 p = position; vY = p.y; p.y *= aH;
  vW = vec3(p.x * 1.004 + aPos.x, p.y, p.z * 1.004 + aPos.y);
  vCol = mix(aCol, vec3(1.0), 0.35) * mix(1.0, 0.5, aFx.y);
  gl_Position = projectionMatrix * viewMatrix * vec4(vW, 1.0);
}`;
const EDGE_FS = `
uniform vec3 uCam; uniform vec2 uFogRange;
varying vec3 vCol; varying vec3 vW; varying float vY;
void main() {
  float fog = smoothstep(uFogRange.x, uFogRange.y, length(uCam - vW));
  gl_FragColor = vec4(vCol * (0.35 + 0.65 * vY) * (1.0 - fog), 1.0);
}`;
// aRing: rate (cycles/s), phase, how far it grows; the slow teal ring fades in and out, the red one starts bright.
const RING_VS = `
attribute vec2 aPos; attribute vec3 aRing; attribute vec3 aCol;
uniform float uTime; varying float vA; varying vec3 vCol;
void main() {
  float k = fract(uTime * aRing.x + aRing.y);
  vA = aRing.z > 2.0 ? sin(3.14159 * k) : (1.0 - k) * (1.0 - k);
  vCol = aCol;
  vec3 p = position * (1.0 + k * aRing.z);
  gl_Position = projectionMatrix * viewMatrix * vec4(p.x + aPos.x, 0.04, p.z + aPos.y, 1.0);
}`;
const RING_FS = `
varying float vA; varying vec3 vCol;
void main() { gl_FragColor = vec4(vCol * vA, 1.0); }`;
// Red: two rings 0.4 s apart, 1.25 pulses/s. Teal: one ring every 4 s, growing further (as on the control page).
const RINGS = {
  restarting: { col: [1, 0.3, 0.2], rate: 1.25, grow: 1.5, phases: [0, 0.5] },
  deployed: { col: [0.15, 0.85, 0.75], rate: 0.25, grow: 2.6, phases: [0] },
};
const BEAM_VS = `
attribute vec2 aPos; attribute float aBase; attribute vec3 aCol; attribute float aR;
uniform float uTime; varying vec3 vCol; varying float vY;
void main() {
  vY = position.y;
  vCol = aCol;
  vec3 p = vec3(position.x * aR + aPos.x, aBase + position.y * 16.0, position.z * aR + aPos.y);
  gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.0);
}`;
const BEAM_FS = `
uniform float uTime; varying vec3 vCol; varying float vY;
void main() {
  float a = pow(1.0 - vY, 2.2) * (0.55 + 0.45 * sin(uTime * 4.0));
  gl_FragColor = vec4(vCol * a, 1.0);
}`;
const PAD_VS = `
attribute vec2 aPos; attribute vec3 aCol;
varying vec3 vCol; varying vec3 vW;
void main() {
  vCol = aCol; vW = vec3(position.x + aPos.x, 0.012, position.z + aPos.y);
  gl_Position = projectionMatrix * viewMatrix * vec4(vW, 1.0);
}`;
const PAD_FS = `
uniform vec3 uCam; uniform vec2 uFogRange; varying vec3 vCol; varying vec3 vW;
void main() {
  float fog = smoothstep(uFogRange.x, uFogRange.y, length(uCam - vW));
  gl_FragColor = vec4(vCol * (1.0 - fog), 1.0);
}`;
const FLOOR_VS = `
varying vec3 vW;
void main() { vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`;
const FLOOR_FS = `
uniform vec3 uFocus; uniform float uTime; uniform vec3 uBg; uniform float uFar;
varying vec3 vW;
float grid(vec2 p, float w) { vec2 g = abs(fract(p - 0.5) - 0.5) / fwidth(p); return 1.0 - min(min(g.x, g.y) / w, 1.0); }
void main() {
  float d = length(vW.xz - uFocus.xz);
  float fade = 1.0 - smoothstep(uFar * 0.25, uFar, d);
  float minor = grid(vW.xz / 2.0, 1.0), major = grid(vW.xz / 10.0, 1.4);
  vec3 c = uBg + vec3(0.05, 0.42, 0.5) * (minor * 0.22 + major * 0.5) * fade;
  gl_FragColor = vec4(c, 1.0);
}`;

// ------------------------------------------------------------------ helpers
const REVIEW_WORD = { investigating: "being looked at", resolved: "reviewed: resolved", ignored: "reviewed: ignored" };
const clockAt = sec => new Date(sec * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const ago = sec => {
  const m = Math.max(0, Math.round((Date.now() / 1000 - sec) / 60));
  return m < 60 ? `${m} min ago` : `${Math.round(m / 60)} h ago`;
};
// One line per alert: state, then when ("FIRING since 9:25 PM (2 h ago) · 6×", "RECOVERED 9:25 PM → 9:27 PM"); "not recovered" is an
// incident that went quiet without a recovery message.
export function alertWhen(a) {
  const n = a.count > 1 ? ` · ${a.count}×` : "";
  if (a.state === "recovered") return `<b>RECOVERED</b>${a.back && a.back > a.first ? `${clockAt(a.first)} → ${clockAt(a.back)}` : ago(a.back || a.last)}${n}`;
  if (a.state === "firing") return `<b>FIRING</b>since ${clockAt(a.first)} (${ago(a.first)})${n}`;
  if (a.state === "quiet") return `<b>NOT RECOVERED</b>last ${clockAt(a.last)} (${ago(a.last)})${n}`;
  return `<b>ALERT</b>${clockAt(a.last)} (${ago(a.last)})${n}`;
}
const col3 = rgb => rgb.map(v => v / 255);
const smooth = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));

export async function render(el, d, slide) {
  if (!document.getElementById("css-s3")) document.head.insertAdjacentHTML("beforeend", `<style id="css-s3">${CSS}</style>`);
  const colourS = slide.options?.colourSeconds || 12, focusS = slide.options?.focusSeconds || 9;
  const params = new URLSearchParams(location.search);
  const startAt = Math.max(0, Number(params.get("t")) || 0);
  const t = d.totals;

  el.style.padding = "0";
  el.innerHTML = `<div class="s3-root">
    <div class="s3-labels"></div><div class="s3-fx"></div>
    <div class="s3-hud s3-panel s3-tl">
      <div class="t">83RR-POWEREDGE ▸ CLUSTER<span class="cur"></span></div>
      <div class="s3-grid">
        <span>PODS</span><b>${t.pods}</b><span>NAMESPACES</span><b>${t.namespaces}</b>
        <span>MEMORY</span><b>${d.metricsAvailable ? bytes(t.mem) : "—"}</b><span>CPU</span><b>${d.metricsAvailable ? cores(t.cpu) + " cores" : "—"}</b>
        <span>RESTARTS</span><b class="${t.restarting ? "warn" : ""}">${t.restarts}</b><span>NOT READY</span><b class="${t.health.warn ? "warn" : ""}">${t.health.warn}</b>
        <span>ALERTS 24H</span><b class="${t.alertsHigh24h ? "bad" : t.alerts24h ? "warn" : ""}">${t.alerts24h}</b><span>FAILING</span><b class="${t.health.bad ? "bad" : ""}">${t.health.bad}</b>
      </div>
      ${d.stale ? `<div class="s3-stale">▲ SIGNAL STALE · ${d.age != null ? `MAP FROM ${Math.max(1, Math.round(d.age / 60))} MIN AGO` : "NO MAP"}</div>` : ""}
      ${d.fixture ? `<div class="s3-stale" style="color:#ffc24a;animation:none">SAMPLE DATA</div>` : ""}
    </div>
    <div class="s3-hud s3-tr"><div class="clock"><span data-clock></span><span class="ampm" data-ampm></span></div><div class="date" data-date></div><div class="fps"></div></div>
    <div class="s3-hud s3-panel s3-bl">
      <div class="row"><span class="k">HEIGHT</span><span class="v">MEMORY · log scale</span></div>
      <div class="row"><span class="k"></span><span class="s3-ticks hgt"></span></div>
      <div class="row" style="margin-top:1vh"><span class="k">COLOUR</span><span class="mode"></span></div>
      <div class="row"><span class="k"></span><span class="legend"></span></div>
      <div class="s3-keys">
        <span><i style="color:#ff5a3c">◎</i>fast red ring at the foot = restarting now</span>
        <span><i style="color:#2fd9bf">◎</i>slow teal ring = deployed in the last 30 min</span>
        <span><i style="color:#ffc24a">┃</i>light beam = not ready (amber) or failing (red)</span>
        <span><i style="color:#ffc24a">◆</i>alerts naming the namespace, last 24 h</span>
      </div>
    </div>
    <div class="s3-hud s3-panel s3-al off"></div>
    <div class="s3-hud s3-panel s3-br"><div class="track"></div></div>
  </div>`;
  tickHeader(el);
  const root = el.querySelector(".s3-root");

  // ---- renderer and scene
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.setClearColor(0x020507, 1);
  root.prepend(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 16 / 9, 0.5, 600);
  const resize = () => {
    const w = root.clientWidth || innerWidth, h = root.clientHeight || innerHeight;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  };
  resize();

  const layout = worldLayout(sortedNamespaces(d));
  const cells = layout.clusters.flatMap(c => c.cells.map(q => ({ ...q, cluster: c })));
  const n = cells.length;
  const far = Math.max(80, Math.hypot(layout.width, layout.height) * 1.5);   // floor size; fog and fades follow the overview below
  const common = { uTime: { value: 0 }, uCam: { value: new THREE.Vector3() }, uFog: { value: new THREE.Vector3(0.008, 0.02, 0.028) },
    uFogRange: { value: new THREE.Vector2(far * 0.35, far * 1.1) } };
  const disposables = [];
  const keep = x => (disposables.push(x), x);

  // Floor
  const floorMat = keep(new THREE.ShaderMaterial({ vertexShader: FLOOR_VS, fragmentShader: FLOOR_FS,
    uniforms: { uFocus: { value: new THREE.Vector3() }, uTime: common.uTime, uBg: { value: new THREE.Vector3(0.008, 0.02, 0.028) }, uFar: { value: far } } }));
  const floor = new THREE.Mesh(keep(new THREE.PlaneGeometry(far * 4, far * 4)), floorMat);
  floor.rotation.x = -Math.PI / 2;
  scene.add(floor);

  // Per-pod instance data, shared by columns and their edges
  const aPos = new Float32Array(n * 2), aH = new Float32Array(n), aCol = new Float32Array(n * 3), aFx = new Float32Array(n * 2);
  const hTarget = new Float32Array(n), colTarget = new Float32Array(n * 3), delay = new Float32Array(n);
  const memScale = scaleFor(d, "memory");
  cells.forEach((c, i) => {
    aPos[i * 2] = c.x; aPos[i * 2 + 1] = c.z;
    const tm = tileT(c.pod, "memory", memScale);
    hTarget[i] = tm == null ? HEIGHT_MIN : HEIGHT_MIN + 0.3 + tm * (HEIGHT_MAX - HEIGHT_MIN - 0.3);
    delay[i] = Math.hypot(c.x, c.z) * 0.035;
    aFx[i * 2 + 1] = c.pod.health === "done" ? 1 : 0;
    aCol.set(col3(hexToRgb(NO_DATA)), i * 3);
  });
  const attrs = {
    aPos: new THREE.InstancedBufferAttribute(aPos, 2), aH: new THREE.InstancedBufferAttribute(aH, 1),
    aCol: new THREE.InstancedBufferAttribute(aCol, 3), aFx: new THREE.InstancedBufferAttribute(aFx, 2),
  };
  const instanced = (base, names) => {
    const g = keep(new THREE.InstancedBufferGeometry().copy(base));
    for (const k of names) g.setAttribute(k, attrs[k]);
    g.instanceCount = n;
    return g;
  };
  const prism = keep(new THREE.CylinderGeometry(0.86, 0.86, 1, 6, 1).translate(0, 0.5, 0).toNonIndexed());
  prism.computeVertexNormals();
  const columns = new THREE.Mesh(instanced(prism, ["aPos", "aH", "aCol", "aFx"]),
    keep(new THREE.ShaderMaterial({ vertexShader: COLUMN_VS, fragmentShader: COLUMN_FS, uniforms: common })));
  const edges = new THREE.LineSegments(instanced(keep(new THREE.EdgesGeometry(prism, 30)), ["aPos", "aH", "aCol", "aFx"]),
    keep(new THREE.ShaderMaterial({ vertexShader: EDGE_VS, fragmentShader: EDGE_FS, uniforms: common, transparent: true,
      blending: THREE.AdditiveBlending, depthWrite: false })));
  for (const m of [columns, edges]) { m.frustumCulled = false; scene.add(m); }

  // Floor pads: a faint hexagon under every pod, amber for namespaces alerts mentioned
  {
    const pc = new Float32Array(n * 3);
    cells.forEach((c, i) => pc.set(c.cluster.ns.alerts ? [0.22, 0.14, 0.02] : [0.03, 0.14, 0.17], i * 3));
    const g = keep(new THREE.InstancedBufferGeometry().copy(keep(new THREE.CircleGeometry(1, 6, Math.PI / 2).rotateX(-Math.PI / 2))));
    g.setAttribute("aPos", attrs.aPos); g.setAttribute("aCol", new THREE.InstancedBufferAttribute(pc, 3)); g.instanceCount = n;
    const pads = new THREE.Mesh(g, keep(new THREE.ShaderMaterial({ vertexShader: PAD_VS, fragmentShader: PAD_FS, uniforms: common,
      transparent: true, blending: THREE.AdditiveBlending, depthWrite: false })));
    pads.frustumCulled = false; scene.add(pads);
  }

  // Rings (hexmap.js ringKind, the same in every colour mode): red and fast for a pod restarting now, one slow teal
  // ring for a workload rolled out in the last 30 min; none for the rest
  const ringList = cells.flatMap((c, i) => {
    const kind = ringKind(c.pod, d.boot);
    return kind ? RINGS[kind].phases.map(ph => ({ c, ring: RINGS[kind], ph: ph + (i * 0.137) % 1 })) : [];
  });
  if (ringList.length) {
    const m = ringList.length, rp = new Float32Array(m * 2), rr = new Float32Array(m * 3), rc = new Float32Array(m * 3);
    ringList.forEach(({ c, ring, ph }, j) => { rp.set([c.x, c.z], j * 2); rr.set([ring.rate, ph, ring.grow], j * 3); rc.set(ring.col, j * 3); });
    const g = keep(new THREE.InstancedBufferGeometry().copy(keep(new THREE.RingGeometry(0.92, 1.04, 6, 1, Math.PI / 2).rotateX(-Math.PI / 2))));
    g.setAttribute("aPos", new THREE.InstancedBufferAttribute(rp, 2)); g.setAttribute("aRing", new THREE.InstancedBufferAttribute(rr, 3));
    g.setAttribute("aCol", new THREE.InstancedBufferAttribute(rc, 3)); g.instanceCount = m;
    const rings = new THREE.Mesh(g, keep(new THREE.ShaderMaterial({ vertexShader: RING_VS, fragmentShader: RING_FS,
      uniforms: { uTime: common.uTime }, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide })));
    rings.frustumCulled = false; scene.add(rings);
  }

  // Beams over pods that are not ready or failing: a bright core and a soft halo each
  const troubled = cells.map((c, i) => ({ c, i })).filter(({ c }) => c.pod.health === "bad" || c.pod.health === "warn");
  let beamBase = null, beamAttr = null;
  const beamIdx = [];
  if (troubled.length) {
    const m = troubled.length * 2, bp = new Float32Array(m * 2), bc = new Float32Array(m * 3), br = new Float32Array(m);
    beamBase = new Float32Array(m);
    troubled.forEach(({ c, i }, k) => {
      const colr = col3(hexToRgb(c.pod.health === "bad" ? "#ff4a3a" : "#ffb21e"));
      for (const [j, r, s] of [[k * 2, 0.12, 1], [k * 2 + 1, 0.55, 0.25]]) {
        bp[j * 2] = c.x; bp[j * 2 + 1] = c.z; br[j] = r; bc.set(colr.map(v => v * s), j * 3); beamIdx[j] = i;
      }
    });
    const g = keep(new THREE.InstancedBufferGeometry().copy(keep(new THREE.CylinderGeometry(1, 1, 1, 6, 1, true).translate(0, 0.5, 0))));
    g.setAttribute("aPos", new THREE.InstancedBufferAttribute(bp, 2)); g.setAttribute("aCol", new THREE.InstancedBufferAttribute(bc, 3));
    beamAttr = new THREE.InstancedBufferAttribute(beamBase, 1);
    g.setAttribute("aR", new THREE.InstancedBufferAttribute(br, 1)); g.setAttribute("aBase", beamAttr);
    g.instanceCount = m;
    const beams = new THREE.Mesh(g, keep(new THREE.ShaderMaterial({ vertexShader: BEAM_VS, fragmentShader: BEAM_FS, uniforms: { uTime: common.uTime },
      transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide })));
    beams.frustumCulled = false; scene.add(beams);
  }

  // Alert markers: a spinning wireframe diamond over each namespace alerts mentioned
  const markerGeo = keep(new THREE.OctahedronGeometry(0.55));
  const markerMat = keep(new THREE.MeshBasicMaterial({ color: 0xffc24a, wireframe: true, transparent: true, opacity: 0.95 }));
  const markerCore = keep(new THREE.MeshBasicMaterial({ color: 0x7a4a00, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
  const markers = [];

  // Namespace labels (HTML, projected every frame) and their anchor points
  const labelsEl = el.querySelector(".s3-labels");
  const anchors = layout.clusters.map(c => {
    const maxH = Math.max(...c.cells.map(q => { const i = cells.findIndex(x => x.pod === q.pod); return hTarget[i]; }));
    const bad = c.ns.pods.some(p => p.health === "bad"), warn = c.ns.pods.some(p => p.health === "warn");
    const mem = c.ns.pods.reduce((s, p) => s + (p.mem || 0), 0);
    const div = document.createElement("div");
    div.className = `s3-label${bad ? " bad" : warn ? " warn" : ""}`;
    div.innerHTML = `<b>${esc(c.ns.name)}</b><small>${c.ns.pods.length} pod${c.ns.pods.length === 1 ? "" : "s"}${mem ? ` · ${bytes(mem)}` : ""}</small>${c.ns.alerts ? ` <span class="al">◆ ${c.ns.alerts}</span>` : ""}`;
    labelsEl.appendChild(div);
    const pos = new THREE.Vector3(c.x, maxH + 1.0, c.z);
    if (c.ns.alerts) {
      const g = new THREE.Group();
      g.add(new THREE.Mesh(markerGeo, markerMat), new THREE.Mesh(markerGeo, markerCore));
      g.position.set(c.x, maxH + 2.9, c.z);
      g.userData.y = maxH + 2.9;
      scene.add(g); markers.push(g);
    }
    return { c, div, pos };
  });

  // ---- colour modes
  const legendEl = el.querySelector(".s3-bl .legend"), modeEl = el.querySelector(".s3-bl .mode");
  el.querySelector(".s3-ticks.hgt").innerHTML = [0, 0.5, 1].map(x => `<span>${fmt(valueAt(x, memScale), "memory")}</span>`).join("");
  let colourIdx = -1;
  function setColour(k) {
    const key = COLOURS[k % COLOURS.length], scale = scaleFor(d, key);
    cells.forEach((c, i) => {
      colTarget.set(col3(tileRgb(c.pod, key, scale)), i * 3);
      aFx[i * 2] = glows(c.pod, key, scale) ? 1 : 0;
    });
    attrs.aFx.needsUpdate = true;
    modeEl.textContent = MODES.find(m => m.key === key).label.toUpperCase();
    if (key === "health") {
      legendEl.innerHTML = `<div class="s3-health">${["ok", "warn", "bad", "done"].map(h =>
        `<span><i class="s3-sw" style="background:${STATUS[h]}"></i>${HEALTH_WORD[h]} ${t.health[h] || 0}</span>`).join("")}</div>`;
    } else {
      const ramp = key === "deploy" ? FRESH : HEAT;
      legendEl.innerHTML = `<div class="s3-ramp" style="background:linear-gradient(90deg, ${ramp.join(", ")})"></div>
        <div class="s3-ticks">${[0, 0.5, 1].map(x => `<span>${fmt(valueAt(x, scale), key)}</span>`).join("")}</div>`;
    }
  }

  // ---- camera: drifts between namespaces, pulls back to an overview every fifth stop
  const stops = cameraStops(layout.clusters);
  // The overview frames the whole field (with room for the HUD panels); a stop frames one namespace and its neighbours.
  const tanHalf = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  const overview = { x: 0, z: 0, dist: Math.max(layout.width / camera.aspect, layout.height) / (2 * tanHalf) * 1.05 + 10, el: 0.88, name: null };
  const stopAt = k => {
    if (k % 5 === 0 || !stops.length) return overview;
    const c = stops[(k - 1 - Math.floor(k / 5)) % stops.length];
    return { x: c.x, z: c.z, dist: Math.min(40, Math.max(24, 18 + c.radius * 3)), el: 0.6, name: c.ns.name, c };
  };
  common.uFogRange.value.set(overview.dist * 0.9, overview.dist * 2.4);
  floorMat.uniforms.uFar.value = overview.dist * 1.6;
  const labelFar = overview.dist * 1.4;
  const cam = { x: 0, z: 0, dist: overview.dist * 1.25, el: 0.9 };
  let sim = 0, stopIdx = -1;
  const trackEl = el.querySelector(".s3-br .track");
  function setTrack(stop) {
    if (!stop.c) {
      trackEl.innerHTML = `<div class="in"><div class="k">SURVEY</div><div class="ns">ALL NAMESPACES</div>
        <div class="pod"><span>pods healthy</span><span>${t.health.ok}/${t.pods}</span><span></span></div>
        <div class="pod"><span>apps by memory</span><span>${esc(stops.slice(0, 3).map(s => s.ns.name).join(", "))}</span><span></span></div></div>`;
      return;
    }
    const pods = [...stop.c.ns.pods].sort((a, b) => (b.mem || 0) - (a.mem || 0)).slice(0, 5);
    trackEl.innerHTML = `<div class="in"><div class="k">TRACKING NAMESPACE</div><div class="ns">${esc(stop.name)}</div>
      ${pods.map(p => `<div class="pod"><span class="${p.health === "bad" ? "bad" : p.health === "warn" ? "warn" : ""}">${esc(podLabel(p, stop.name).main)}${p.health !== "ok" ? ` · ${esc(p.status || HEALTH_WORD[p.health])}` : ""}</span>
        <span>${bytes(p.mem)}</span><span>${cores(p.cpu)}${p.restarts ? ` · ↻${p.restarts}` : ""}</span></div>`).join("")}
      ${stop.c.ns.alerts ? `<div class="pod warn"><span>◆ ${stop.c.ns.alerts} alert${stop.c.ns.alerts === 1 ? "" : "s"} in the last 24 h</span><span></span><span></span></div>` : ""}</div>`;
  }

  // ---- the alerts of the namespace the camera is on (top right, under the clock)
  const alEl = el.querySelector(".s3-al");
  let alStop = null;
  function setAlerts(stop) {
    alStop = stop;
    const ns = stop?.c?.ns, list = ns?.alertList || [];
    if (!ns || !ns.alerts) { alEl.classList.add("off"); return; }
    const head = `<div class="k">◆ ALERTS NAMING ${esc(ns.name.toUpperCase())} · 24 H</div>`;
    if (privacyOn() || !list.length) {
      alEl.innerHTML = `${head}<div class="st">${ns.alerts} alert${ns.alerts === 1 ? "" : "s"}${privacyOn() ? " · details hidden in privacy mode" : ""}</div>`;
    } else {
      alEl.innerHTML = head + list.map(a => `<div class="it"><div class="ti">${esc(a.title)}</div>
        <div class="st ${esc(a.state)}">${alertWhen(a)}${a.review ? ` <span class="rv">· ${esc(REVIEW_WORD[a.review] || a.review)}</span>` : ""}</div>
        ${a.note ? `<div class="nt">“${esc(a.note)}”</div>` : ""}</div>`).join("")
        + (ns.alertMore ? `<div class="more">+ ${ns.alertMore} more on the control page</div>` : "");
    }
    alEl.classList.remove("off", "in"); void alEl.offsetWidth; alEl.classList.add("in");
  }
  const onPriv = () => setAlerts(alStop);
  document.addEventListener("ambient-privacy", onPriv);

  const look = new THREE.Vector3();
  function advance(dt) {
    sim += dt;
    const k = Math.floor(sim / focusS), stop = stopAt(k);
    if (k !== stopIdx) { stopIdx = k; setTrack(stop); setAlerts(stop); anchors.forEach(a => a.div.classList.toggle("focus", a.c === stop.c)); }
    const ci = Math.floor(sim / colourS);
    if (ci !== colourIdx) { colourIdx = ci; setColour(ci); }
    cam.x = smooth(cam.x, stop.x, 0.75, dt); cam.z = smooth(cam.z, stop.z, 0.75, dt);
    cam.dist = smooth(cam.dist, stop.dist, 0.6, dt); cam.el = smooth(cam.el, stop.el + 0.08 * Math.sin(sim * 0.09), 0.5, dt);
    // columns rise from the floor at the start, outward from the middle; colours ease between modes
    let moving = false;
    for (let i = 0; i < n; i++) {
      if (sim > delay[i] && Math.abs(aH[i] - hTarget[i]) > 1e-3) { aH[i] = smooth(aH[i], hTarget[i], 2.4, dt); moving = true; }
      for (let j = i * 3; j < i * 3 + 3; j++) {
        if (Math.abs(aCol[j] - colTarget[j]) > 1e-3) { aCol[j] = smooth(aCol[j], colTarget[j], 2.2, dt); moving = true; }
      }
    }
    if (moving) { attrs.aH.needsUpdate = true; attrs.aCol.needsUpdate = true; }
    if (beamAttr && moving) { beamIdx.forEach((i, j) => beamBase[j] = aH[i]); beamAttr.needsUpdate = true; }   // beams start on the column tops
  }
  function place() {
    const az = 0.7 + sim * 0.045;
    camera.position.set(cam.x + Math.sin(az) * Math.cos(cam.el) * cam.dist, Math.sin(cam.el) * cam.dist, cam.z + Math.cos(az) * Math.cos(cam.el) * cam.dist);
    look.set(cam.x, 1.2, cam.z);
    camera.lookAt(look);
    common.uCam.value.copy(camera.position);
    common.uTime.value = sim;
    floorMat.uniforms.uFocus.value.set(cam.x, 0, cam.z);
  }

  // ---- labels follow their namespaces on screen; where two would overlap, the more interesting one wins
  const v = new THREE.Vector3();
  const rank = new Map(stops.map((c, i) => [c, i]));
  for (const a of anchors) { a.w = a.div.offsetWidth; a.h = a.div.offsetHeight; a.op = -1; }
  const byRank = [...anchors].sort((a, b) => rank.get(a.c) - rank.get(b.c));
  function placeLabels() {
    const w = root.clientWidth, h = root.clientHeight, placed = [];
    const order = [...byRank.filter(a => a.div.classList.contains("focus")), ...byRank.filter(a => !a.div.classList.contains("focus"))];
    for (const a of order) {
      v.copy(a.pos).project(camera);
      let op = 0;
      if (v.z <= 1 && Math.abs(v.x) <= 1.2 && Math.abs(v.y) <= 1.2) {
        const x = (v.x * 0.5 + 0.5) * w, y = (-v.y * 0.5 + 0.5) * h;
        const r = [x - a.w / 2 - 6, y - a.h - 4, x + a.w / 2 + 6, y + 4];
        if (!placed.some(p => r[0] < p[2] && p[0] < r[2] && r[1] < p[3] && p[1] < r[3])) {
          placed.push(r);
          op = a.div.classList.contains("focus") ? 1 : Math.max(0, Math.min(1, 1.25 - camera.position.distanceTo(a.pos) / labelFar));
          a.div.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -100%)`;
        }
      }
      if (Math.abs(op - a.op) > 0.01) { a.op = op; a.div.style.opacity = op.toFixed(2); }
    }
  }

  // Start the timeline at ?t= (previews and screenshots): simulate up to it in fixed steps.
  for (let s = 0; s < startAt; s += 1 / 30) advance(1 / 30);
  if (!startAt) advance(0);

  // ---- render loop, alive only while the slide is in the page and the page is visible
  const fpsEl = el.querySelector(".s3-tr .fps");
  let raf = 0, running = false, disposed = false, last = 0, frames = 0, fpsAt = 0;
  const stats = { fps: 0 };
  window.__server3d = stats;
  function frame(now) {
    raf = requestAnimationFrame(frame);
    const dt = Math.min(0.1, (now - last) / 1000 || 0);
    last = now;
    if (!startAt) advance(dt);   // ?t= pins the timeline (previews, screenshots)
    for (const m of markers) { m.rotation.y = sim * 1.4; m.position.y = m.userData.y + Math.sin(sim * 2) * 0.25; }
    place();
    renderer.render(scene, camera);
    placeLabels();
    frames++;
    if (now - fpsAt >= 1000) { stats.fps = Math.round(frames * 1000 / (now - fpsAt)); frames = 0; fpsAt = now; fpsEl.textContent = `${stats.fps} FPS · ${n} PODS`; }
  }
  function start() {
    if (running || disposed || document.hidden || !el.isConnected) return;
    running = true; last = performance.now(); fpsAt = last; frames = 0;
    raf = requestAnimationFrame(frame);
  }
  function stop() { running = false; cancelAnimationFrame(raf); }
  const onVis = () => (document.hidden ? stop() : start());
  function dispose() {
    if (disposed) return;
    disposed = true; stop();
    document.removeEventListener("visibilitychange", onVis);
    document.removeEventListener("ambient-privacy", onPriv);
    window.removeEventListener("resize", resize);
    gone.disconnect();
    for (const x of disposables) x.dispose?.();
    renderer.dispose(); renderer.forceContextLoss();
    renderer.domElement.remove();
    if (window.__server3d === stats) delete window.__server3d;
  }
  document.addEventListener("visibilitychange", onVis);
  window.addEventListener("resize", resize);
  const gone = new MutationObserver(() => { if (!el.isConnected) dispose(); });
  if (el.parentElement) gone.observe(el.parentElement, { childList: true });

  // First frame now, so the slide fades in with the picture already drawn.
  place(); renderer.render(scene, camera); placeLabels();
  start();
  return { tick: () => tickHeader(el) };
}
