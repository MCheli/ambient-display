// Shared by the two cluster slides (servermap.js flat, server3d.js 3D): the 83rr control page's honeycomb, ported
// from its frontend (utils/honeycomb.ts and components/ClusterMap.vue in ~/repos/83rr-control) so both draw the
// same hexagons with the same colours. Pure functions only (node runs them in tests/hexmap.test.mjs).
// Data: source "servermap" (server.py map_payload): namespaces [{name, apps, alerts, pods: [{uid, name, workload,
// health, status, restarts, bootRestart, restarting, mem, cpu, net, hostNet, deployAge, deployedAt, job}]}], boot
// {at, settle}, totals. `restarting` is the control page's flag (a back-off now or a restart in the last hour, not the
// restarts a node boot causes); `bootRestart` marks a pod whose last restart was the node booting.

// Colour modes, in the control page's order, with its wording.
export const MODES = [
  { key: "memory", label: "Memory", what: "Memory in use right now (working set). Brighter = more memory." },
  { key: "cpu", label: "CPU", what: "CPU used over the last 2 minutes, in cores. Brighter = busier." },
  { key: "network", label: "Network", what: "Traffic in + out over the last 2 minutes. Brighter = more traffic." },
  { key: "health", label: "Health", what: "Green = running and ready, amber = starting or not ready, red = crashing or failed." },
  { key: "restarts", label: "Restarts", what: "How many times the pod's containers have restarted, not counting the restart a node reboot caused. Brighter = more restarts." },
  { key: "deploy", label: "Since deploy", what: "Time since the running version was rolled out. Brighter = deployed more recently." },
];

// ------------------------------------------------------------------ geometry (honeycomb.ts)
const DIRS = [[1, 0], [1, -1], [0, -1], [-1, 0], [-1, 1], [0, 1]];   // axial neighbours, pointy-top hexagons

/** The first n cells of a hex spiral around (0, 0): ring 0, then ring 1, ... */
export function spiral(n) {
  const out = n > 0 ? [[0, 0]] : [];
  for (let k = 1; out.length < n; k++) {
    let q = -k, r = k;
    for (let d = 0; d < 6; d++) {
      for (let j = 0; j < k; j++) {
        if (out.length >= n) return out;
        out.push([q, r]);
        q += DIRS[d][0]; r += DIRS[d][1];
      }
    }
  }
  return out;
}

/** Centre of axial cell (q, r) for hexagons of circumradius size. */
export const cellCenter = (q, r, size) => [size * Math.sqrt(3) * (q + r / 2), size * 1.5 * r];

/** SVG points for a pointy-top hexagon. */
export function hexPoints(cx, cy, size) {
  const pts = [];
  for (let i = 0; i < 6; i++) {
    const a = (Math.PI / 180) * (60 * i - 30);
    pts.push(`${(cx + size * Math.cos(a)).toFixed(1)},${(cy + size * Math.sin(a)).toFixed(1)}`);
  }
  return pts.join(" ");
}

// ------------------------------------------------------------------ colour (honeycomb.ts)
// One-hue ramps, dim (near the dark stage) to bright: usage metrics in orange "heat", time since deploy in blue.
export const HEAT = ["#2b2420", "#4b2b1d", "#76341b", "#a6411c", "#d4561f", "#f27a3a", "#ffa66e", "#ffd3b0"];
export const FRESH = ["#1c2330", "#17304f", "#184170", "#1c5cab", "#2a78d6", "#5598e7", "#9ec5f4", "#d6e8fd"];
export const NO_DATA = "#23272e";
export const STATUS = { ok: "#0ca30c", warn: "#fab219", bad: "#d03b3b", done: "#4a505a" };

export function hexToRgb(h) {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** [r, g, b] (0-255) at t in [0, 1] along a ramp. */
export function rampRgb(ramp, t) {
  const x = Math.min(1, Math.max(0, t)) * (ramp.length - 1);
  const i = Math.min(ramp.length - 2, Math.floor(x)), f = x - i;
  const a = hexToRgb(ramp[i]), b = hexToRgb(ramp[i + 1]);
  return a.map((v, k) => Math.round(v + (b[k] - v) * f));
}
export const rampColor = (ramp, t) => `rgb(${rampRgb(ramp, t).join(", ")})`;

// Every scale is logarithmic (a few MiB to tens of GiB); restarts are shifted by one so zero sits at the bottom.
export function makeScale(values, metric) {
  const shift = metric === "restarts" ? 1 : 0, invert = metric === "deploy";
  const usable = values.map(v => v + shift).filter(v => v > 0);
  if (!usable.length) return { lo: 1, hi: 10, shift, invert };
  const lo = shift ? 1 : Math.min(...usable);
  let hi = Math.max(...usable);
  if (hi <= lo) hi = lo * 10;
  return { lo, hi, shift, invert };
}

/** Position of v on the scale, 0..1 (1 = stands out most). */
export function position(v, s) {
  const x = v + s.shift;
  let t = x <= 0 ? 0 : (Math.log(x) - Math.log(s.lo)) / (Math.log(s.hi) - Math.log(s.lo));
  t = Math.min(1, Math.max(0, t));
  return s.invert ? 1 - t : t;
}

/** Value at position t (legend ticks); inverse of position(). */
export function valueAt(t, s) {
  const u = s.invert ? 1 - t : t;
  return Math.exp(Math.log(s.lo) + u * (Math.log(s.hi) - Math.log(s.lo))) - s.shift;
}

// ------------------------------------------------------------------ rings (utils/map3d.ts on the control page)
// A rollout this recent gets the slow teal "just deployed" ring.
export const DEPLOY_RING_S = 30 * 60;

/** Restarts that count in the Restarts colour: the restart a node reboot caused is left out (never below 0). */
export const countedRestarts = p => Math.max(0, (p.restarts || 0) - (p.bootRestart ? 1 : 0));

/** Rolled out in the last 30 min. Not a finished Job, and not something the node boot recreated: anything created
 * inside the boot window (boot.at .. + boot.settle s) is skipped, as the map can't tell an image change there. */
export function recentlyDeployed(p, boot) {
  const age = p.deployAge;
  if (age == null || age < 0 || age > DEPLOY_RING_S || p.job || p.health === "done") return false;
  const bootAt = boot?.at ? Date.parse(boot.at) : NaN, at = p.deployedAt ? Date.parse(p.deployedAt) : NaN;
  if (Number.isFinite(bootAt)) {
    if (!Number.isFinite(at)) return false;
    if (at >= bootAt && at <= bootAt + (boot.settle ?? 900) * 1000) return false;
  }
  return true;
}

/** The ring at a pod's foot, the same in every colour mode; healthy, settled pods have none. "restarting": red, fast
 * (the control page's `restarting`); "deployed": one slow teal ring (recentlyDeployed). Beams and ◆ need no ring. */
export const ringKind = (p, boot) => p.restarting ? "restarting" : recentlyDeployed(p, boot) ? "deployed" : null;

// ------------------------------------------------------------------ values (ClusterMap.vue)
export function valueOf(p, m) {
  return { memory: p.mem, cpu: p.cpu, network: p.net, restarts: countedRestarts(p), deploy: p.deployAge }[m] ?? null;
}

// Host-network pods (Plex, the registry) report the whole node's traffic: left out of the network scale.
export const inScale = (p, m) => !(m === "network" && p.hostNet);

export const allPods = data => (data?.namespaces || []).flatMap(ns => ns.pods);

export function scaleFor(data, m) {
  if (m === "health") return null;
  return makeScale(allPods(data).filter(p => inScale(p, m)).map(p => valueOf(p, m)).filter(v => v != null), m);
}

/** 0..1 for the pod in mode m (null = no data; health has no scale). */
export function tileT(p, m, scale) {
  if (!scale) return null;
  const v = valueOf(p, m);
  if (v == null) return null;
  if (!inScale(p, m)) return 1;
  return position(v, scale);
}

/** [r, g, b] for the pod's tile in mode m. */
export function tileRgb(p, m, scale) {
  if (m === "health") return hexToRgb(STATUS[p.health] || NO_DATA);
  const t = tileT(p, m, scale);
  return t == null ? hexToRgb(NO_DATA) : rampRgb(m === "deploy" ? FRESH : HEAT, t);
}

export const glows = (p, m, scale) => m === "health" ? p.health === "bad"
  : (t => t != null && t >= 0.88 && inScale(p, m))(tileT(p, m, scale));

/** Top pods for mode m: biggest first (most recent first for deploys); for health, the ones that need attention. */
export function ranked(data, m, n = 8) {
  const pods = allPods(data);
  if (m === "health") {
    const order = { bad: 0, warn: 1 };
    return pods.filter(p => p.health in order).sort((a, b) => order[a.health] - order[b.health] || a.name.localeCompare(b.name)).slice(0, n);
  }
  const measured = pods.filter(p => valueOf(p, m) != null && (m !== "restarts" || countedRestarts(p) > 0));
  measured.sort((a, b) => m === "deploy" ? valueOf(a, m) - valueOf(b, m) : valueOf(b, m) - valueOf(a, m));
  return measured.slice(0, n);
}

// ------------------------------------------------------------------ formatting (utils/format.ts)
export function bytes(n) {
  if (n == null) return "—";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let i = 0, v = n;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v >= 100 || i === 0 ? v.toFixed(0) : v.toFixed(1)} ${units[i]}`;
}
export const rate = n => n == null ? "—" : `${bytes(n)}/s`;
export const cores = n => n == null ? "—" : n < 0.01 ? `${(n * 1000).toFixed(1)}m` : n < 1 ? `${(n * 1000).toFixed(0)}m` : n.toFixed(2);
export function duration(seconds) {
  if (seconds == null) return "—";
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h ${m % 60}m`;
  return `${Math.floor(h / 24)}d ${h % 24}h`;
}
export function fmt(v, m) {
  if (v == null) return "—";
  return { memory: bytes, cpu: cores, network: rate, restarts: x => String(Math.round(x)), deploy: duration }[m]?.(v) ?? String(v);
}
export const HEALTH_WORD = { ok: "Healthy", warn: "Not ready", bad: "Failing", done: "Completed" };

// "workload · namespace", leaving out the namespace when it adds nothing (ClusterMap.vue label()).
export function podLabel(p, ns) {
  const main = p.workload || p.name;
  return { main, sub: !ns || main.startsWith(ns) ? null : ns };
}

// ------------------------------------------------------------------ layout
/** Namespaces biggest first, then by name, so positions stay put between refreshes (ClusterMap.vue). */
export const sortedNamespaces = data => [...(data?.namespaces || [])].sort((a, b) => b.pods.length - a.pods.length || a.name.localeCompare(b.name));

/**
 * The control page's honeycomb (one spiral of hexagons per namespace, wrapped in rows like its flex layout), laid
 * out in one coordinate space: hexagon circumradius `size`, rows centred in `width`.
 *   opts: { gapX, gapY, captionH, textWidth(name) -> width of the namespace caption }
 * Returns { clusters: [{ ns, x, y, w, h, hexBottom, cells: [{ pod, cx, cy }] }], width, height }.
 */
export function pack(namespaces, size, width, opts = {}) {
  const { gapX = size * 0.9, gapY = size * 0.4, captionH = 0, textWidth = () => 0 } = opts;
  const pad = size * 1.12;
  const items = namespaces.map(ns => {
    const centers = spiral(ns.pods.length).map(([q, r]) => cellCenter(q, r, size));
    const xs = centers.map(c => c[0]), ys = centers.map(c => c[1]);
    const minX = Math.min(...xs) - pad, minY = Math.min(...ys) - pad;
    const hexW = Math.max(...xs) - Math.min(...xs) + 2 * pad, hexH = Math.max(...ys) - Math.min(...ys) + 2 * pad;
    const w = Math.max(hexW, textWidth(ns.name) + size * 0.4);
    return { ns, centers, minX, minY, hexW, hexH, w, h: hexH + captionH };
  });
  const rows = [];
  for (const it of items) {
    const row = rows.at(-1);
    if (row && row.w + gapX + it.w <= width) { row.items.push(it); row.w += gapX + it.w; }
    else rows.push({ items: [it], w: it.w });
  }
  const clusters = [];
  let y = 0;
  for (const row of rows) {
    const rowH = Math.max(...row.items.map(it => it.h));
    let x = (width - row.w) / 2;
    for (const it of row.items) {
      const top = y + rowH - it.h;   // hexagons sit on a common baseline per row, captions under them
      const ox = x + (it.w - it.hexW) / 2 - it.minX, oy = top - it.minY;
      clusters.push({ ns: it.ns, x, y: top, w: it.w, h: it.h, hexBottom: top + it.hexH,
        cells: it.ns.pods.map((pod, i) => ({ pod, cx: it.centers[i][0] + ox, cy: it.centers[i][1] + oy })) });
      x += it.w + gapX;
    }
    y += rowH + gapY;
  }
  return { clusters, width, height: Math.max(0, y - gapY) };
}

/** 3D slide: the honeycomb packed with hexagon radius 1 into roughly a 4:3 field, centred on the origin (x, z). */
export function worldLayout(namespaces) {
  const opts = { gapX: 1.6, gapY: 1.6, captionH: 0.6, textWidth: name => Math.min(6, name.length * 0.32) };
  let best = null;
  for (let w = 16; w <= 140; w += 2) {
    const p = pack(namespaces, 1, w, opts);
    const score = Math.abs(Math.log((p.height || 1) / w / 0.75));
    if (!best || score < best.score) best = { ...p, score };
  }
  const ox = best.width / 2, oz = best.height / 2;
  return {
    width: best.width, height: best.height,
    clusters: best.clusters.map(c => {
      const cells = c.cells.map(cell => ({ pod: cell.pod, x: cell.cx - ox, z: cell.cy - oz }));
      const x = cells.reduce((s, q) => s + q.x, 0) / cells.length, z = cells.reduce((s, q) => s + q.z, 0) / cells.length;
      const radius = Math.max(1.2, ...cells.map(q => Math.hypot(q.x - x, q.z - z) + 1));
      return { ns: c.ns, cells, x, z, radius };
    }),
  };
}

/** 3D slide camera stops in order of interest: trouble first (failing, not ready, alerts), then biggest by memory. */
export function cameraStops(clusters) {
  const score = c => {
    const bad = c.ns.pods.filter(p => p.health === "bad").length, warn = c.ns.pods.filter(p => p.health === "warn").length;
    return bad * 1e15 + warn * 1e14 + (c.ns.alerts || 0) * 1e13 + c.ns.pods.reduce((s, p) => s + (p.mem || 0), 0);
  };
  return [...clusters].sort((a, b) => score(b) - score(a));
}

/** The biggest hexagon size whose packed honeycomb fits in width x height. `opts(size)` gives pack()'s options. */
export function fit(namespaces, width, height, opts = () => ({}), lo = 4, hi = 120) {
  let best = pack(namespaces, lo, width, opts(lo)), bestSize = lo;
  for (let i = 0; i < 18; i++) {
    const mid = (lo + hi) / 2, p = pack(namespaces, mid, width, opts(mid));
    if (p.height <= height) { best = p; bestSize = mid; lo = mid; } else hi = mid;
  }
  return { ...best, size: bestSize };
}
