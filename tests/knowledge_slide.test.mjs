// The knowledge slide's iframe address: privacy in the fragment beside the key, never a query string.
// Run by tests/test_knowledge_source.py (node --test tests/knowledge_slide.test.mjs).
import { test } from "node:test";
import assert from "node:assert/strict";
import { frameSrc, frameOrigin, pausesHidden } from "../web/slides/knowledge.js";

const SRC = "https://knowledge.markcheli.com/ambient#key=kn_test123";

test("privacy off: the address is left alone", () => {
  assert.equal(frameSrc(SRC, false), SRC);
});

test("privacy on: privacy=1 joins the key in the fragment", () => {
  assert.equal(frameSrc(SRC, true), "https://knowledge.markcheli.com/ambient#key=kn_test123&privacy=1");
});

test("a privacy flag already there is replaced, not doubled", () => {
  assert.equal(frameSrc(SRC + "&privacy=1", true), SRC + "&privacy=1");
  assert.equal(frameSrc(SRC + "&privacy=1", false), SRC);
  assert.equal(frameSrc("https://k.example/ambient#privacy=1&key=kn_x", false), "https://k.example/ambient#key=kn_x");
});

test("the key never lands in the query string", () => {
  for (const priv of [true, false]) {
    const u = new URL(frameSrc(SRC, priv));
    assert.equal(u.search, "");
    assert.match(u.hash, /^#key=kn_test123/);
  }
});

test("the wall server's own copy of the page: a relative address works the same", () => {
  const src = "/ambient#key=kn_stand-in", page = "https://wall.example/";
  assert.equal(frameSrc(src, true), src + "&privacy=1");
  assert.equal(frameOrigin(src, page), "https://wall.example");
  assert.equal(pausesHidden(src), true);    // the wall's page stops drawing while hidden, the Mac's keeps drifting
  assert.equal(pausesHidden(SRC), false);
});

test("messages go to the page's origin only", () => {
  assert.equal(frameOrigin(SRC), "https://knowledge.markcheli.com");
  assert.equal(frameOrigin(frameSrc(SRC, true)), "https://knowledge.markcheli.com");
});
