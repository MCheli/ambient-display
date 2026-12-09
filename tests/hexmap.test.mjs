// The cluster slides' honeycomb (web/hexmap.js, ported from the 83rr control page): geometry, scales, colours, the
// ranked list and the packed layout. Run by tests/test_servermap_source.py (node --test tests/hexmap.test.mjs).
import { test } from "node:test";
import assert from "node:assert/strict";
import { spiral, cellCenter, makeScale, position, valueAt, rampColor, HEAT, STATUS, NO_DATA, hexToRgb, tileRgb, scaleFor,
  ranked, pack, fit, fmt, glows, worldLayout, cameraStops, sortedNamespaces, ringKind, recentlyDeployed, countedRestarts,
  valueOf, DEPLOY_RING_S } from "../web/hexmap.js";

const pod = (name, o = {}) => ({ uid: name, name, workload: name, health: "ok", restarts: 0, mem: 1e8, cpu: 0.1, net: 1e3, hostNet: false, deployAge: 3600, ...o });
const DATA = { namespaces: [
  { name: "big", pods: [pod("a", { mem: 4e9 }), pod("b", { mem: 1e7 }), pod("c", { health: "bad", status: "CrashLoopBackOff", restarts: 9 })] },
  { name: "plex", pods: [pod("plex", { hostNet: true, net: 1e9 })] },
  { name: "x", pods: [pod("x", { mem: null, health: "warn" })] },
] };

test("spiral: rings around the centre, no repeats", () => {
  assert.deepEqual(spiral(1), [[0, 0]]);
  assert.equal(spiral(7).length, 7);
  assert.equal(new Set(spiral(19).map(String)).size, 19);
  const ring1 = spiral(7).slice(1).map(([q, r]) => cellCenter(q, r, 10)).map(([x, y]) => Math.hypot(x, y));
  ring1.forEach(dist => assert.ok(Math.abs(dist - 10 * Math.sqrt(3)) < 1e-9));
});

test("log scales like the control page", () => {
  const s = makeScale([1e6, 1e9], "memory");
  assert.equal(position(1e6, s), 0);
  assert.equal(position(1e9, s), 1);
  assert.ok(Math.abs(position(Math.sqrt(1e15), s) - 0.5) < 1e-9);
  assert.ok(Math.abs(valueAt(0.5, s) - Math.sqrt(1e15)) / 1e7 < 1e-3);
  const r = makeScale([0, 0, 9], "restarts");
  assert.equal(position(0, r), 0);
  assert.equal(position(9, r), 1);
  const d = makeScale([60, 6000], "deploy");
  assert.equal(position(60, d), 1, "the newest deploy is the brightest");
});

test("colours: ramps, health, no data, host network", () => {
  assert.equal(rampColor(HEAT, 0), "rgb(43, 36, 32)");
  assert.equal(rampColor(HEAT, 1), "rgb(255, 211, 176)");
  const [, , c] = DATA.namespaces[0].pods;
  assert.deepEqual(tileRgb(c, "health", null), hexToRgb(STATUS.bad));
  assert.deepEqual(tileRgb(DATA.namespaces[2].pods[0], "memory", scaleFor(DATA, "memory")), hexToRgb(NO_DATA));
  const net = scaleFor(DATA, "network");
  assert.ok(net.hi < 1e9, "host-network pods stay out of the network scale");
  assert.deepEqual(tileRgb(DATA.namespaces[1].pods[0], "network", net), hexToRgb(HEAT.at(-1)));
  assert.equal(glows(c, "health", null), true);
});

test("ranked: biggest first, trouble for health, restarts only when there are some", () => {
  assert.deepEqual(ranked(DATA, "memory").map(p => p.name)[0], "a");
  assert.deepEqual(ranked(DATA, "health").map(p => p.name), ["c", "x"]);
  assert.deepEqual(ranked(DATA, "restarts").map(p => p.name), ["c"]);
  assert.equal(fmt(4e9, "memory"), "3.7 GiB");
  assert.equal(fmt(0.25, "cpu"), "250m");
  assert.equal(fmt(90000, "deploy"), "25h 0m");
});

test("pack: biggest namespace first, nothing overlaps, rows fit the width", () => {
  const ns = sortedNamespaces(DATA);
  assert.equal(ns[0].name, "big");
  const p = pack(ns, 20, 200, { textWidth: () => 30, captionH: 10 });
  for (const c of p.clusters) assert.ok(c.x >= -1e-9 && c.x + c.w <= 200 + 1e-9);
  const boxes = p.clusters.map(c => [c.x, c.y, c.x + c.w, c.y + c.h]);
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const [a, b] = [boxes[i], boxes[j]];
    assert.ok(a[2] <= b[0] + 1e-9 || b[2] <= a[0] + 1e-9 || a[3] <= b[1] + 1e-9 || b[3] <= a[1] + 1e-9, "clusters overlap");
  }
  const f = fit(ns, 800, 300, () => ({ captionH: 10 }));
  assert.ok(f.height <= 300 && f.size > 10);
});

test("3D layout: centred, and the camera visits trouble first", () => {
  const w = worldLayout(sortedNamespaces(DATA));
  const xs = w.clusters.flatMap(c => c.cells.map(q => q.x));
  assert.ok(Math.abs(Math.min(...xs) + Math.max(...xs)) < w.width);
  assert.equal(w.clusters.flatMap(c => c.cells).length, 5);
  assert.deepEqual(cameraStops(w.clusters).map(c => c.ns.name), ["big", "x", "plex"]);
});

// Rings (as on the control page, utils/map3d.ts): Dec 9 2026, node booted 12:41:51, map read at 18:19.
const BOOT = { at: "2026-12-09T12:41:51Z", settle: 900 };
const at = (iso, now = "2026-12-09T18:19:00Z") => ({ deployedAt: iso, deployAge: Math.round((Date.parse(now) - Date.parse(iso)) / 1000) });
const settled = pod("ntfy", { restarts: 1, bootRestart: true, restarting: false, ...at("2026-12-07T14:12:22Z") });

test("rings: none on a healthy pod, whatever restarted at the boot", () => {
  assert.equal(ringKind(settled, BOOT), null);
  assert.equal(ringKind({ ...settled, restarts: 3 }, BOOT), null);
  assert.equal(ringKind(pod("old"), null), null);   // no restarting field, an hour since deploy
});

test("rings: restarting now is red, also when just deployed", () => {
  assert.equal(ringKind({ ...settled, restarts: 7, bootRestart: false, restarting: true }, BOOT), "restarting");
  assert.equal(ringKind({ ...settled, restarting: true, ...at("2026-12-09T18:10:00Z") }, BOOT), "restarting");
});

test("rings: a rollout in the last 30 minutes is teal", () => {
  const fresh = { ...settled, restarts: 0, bootRestart: false, ...at("2026-12-09T17:52:22Z") };
  assert.equal(ringKind(fresh, BOOT), "deployed");
  assert.equal(recentlyDeployed({ ...fresh, deployAge: DEPLOY_RING_S + 1 }, BOOT), false);
  assert.equal(recentlyDeployed(fresh, null), true);
});

test("rings: pods the reboot recreated and Job runs are not deploys", () => {
  assert.equal(ringKind({ ...settled, ...at("2026-12-09T12:44:00Z", "2026-12-09T12:59:00Z") }, BOOT), null);
  assert.equal(ringKind({ ...settled, ...at("2026-12-09T12:58:00Z", "2026-12-09T13:10:00Z") }, BOOT), "deployed");
  assert.equal(ringKind(pod("dump", { job: true, health: "done", ...at("2026-12-09T18:00:00Z") }), BOOT), null);
  assert.equal(recentlyDeployed(pod("x", { deployAge: 60 }), BOOT), false);   // boot known, deploy time not
});

test("Restarts colour leaves out the restart a boot caused", () => {
  assert.deepEqual([[1, true], [3, true], [0, true], [4, false]].map(([restarts, bootRestart]) => countedRestarts({ restarts, bootRestart })), [0, 2, 0, 4]);
  assert.equal(valueOf({ restarts: 1, bootRestart: true }, "restarts"), 0);
  const d = { namespaces: [{ name: "n", pods: [pod("booted", { restarts: 1, bootRestart: true }), pod("crashy", { restarts: 3, bootRestart: true })] }] };
  assert.deepEqual(ranked(d, "restarts").map(p => p.name), ["crashy"]);
});
