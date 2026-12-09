// The Cluster 3D slide's iframe (web/slides/control3d.js): the control page's kiosk address with the display's
// privacy state, the probe it uses to tell an unreachable control page, and that card's text.
// Run by tests/test_servermap_source.py (node --test tests/control3d_slide.test.mjs).
import { test } from "node:test";
import assert from "node:assert/strict";
import { frameSrc, frameOrigin, probeUrl, downText } from "../web/slides/control3d.js";

const SRC = "https://server.ops.markcheli.com/?view=3d&kiosk=1";

test("privacy goes in the query, off leaves the address alone", () => {
  assert.equal(frameSrc(SRC, false), SRC);
  assert.equal(frameSrc(SRC, true), SRC + "&privacy=1");
  assert.equal(frameSrc(SRC + "&privacy=1", true), SRC + "&privacy=1", "not doubled");
  assert.equal(frameSrc(SRC + "&privacy=1", false), SRC);
});

test("messages and the probe stay on the control page's origin", () => {
  assert.equal(frameOrigin(SRC), "https://server.ops.markcheli.com");
  assert.equal(probeUrl(SRC), "https://server.ops.markcheli.com/api/map");
});

test("the unreachable card says when it was last reached", () => {
  const now = Date.parse("2026-12-09T20:00:00Z");
  assert.deepEqual(downText(SRC, null, now),
    { title: "Control page unreachable", sub: "server.ops.markcheli.com", when: "not reached since the display started" });
  assert.equal(downText(SRC, now - 20e3, now).when, "last reached under a minute ago");
  assert.equal(downText(SRC, now - 7 * 60e3, now).when, "last reached 7 min ago");
});
