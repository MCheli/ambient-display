// Overflow in a To do quadrant: how many items are listed and how many fold into "+ N more".
// Run by tests/test_tasks_source.py (node --test tests/tasks_slide.test.mjs).
import { test } from "node:test";
import assert from "node:assert/strict";
import { quadrantRows } from "../web/slides/tasks.js";

const items = n => Array.from({ length: n }, (_, i) => ({ title: `t${i}` }));

test("everything fits: nothing folded", () => {
  assert.deepEqual(quadrantRows(items(0), 8), { shown: 0, more: 0 });
  assert.deepEqual(quadrantRows(items(3), 8), { shown: 3, more: 0 });
  assert.deepEqual(quadrantRows(items(8), 8), { shown: 8, more: 0 });
});

test("one over: the more row takes a slot, so two are folded", () => {
  assert.deepEqual(quadrantRows(items(9), 8), { shown: 7, more: 2 });
});

test("well over: count adds up to the total", () => {
  const r = quadrantRows(items(23), 8);
  assert.deepEqual(r, { shown: 7, more: 16 });
  assert.equal(r.shown + r.more, 23);
});

test("tiny quadrant never shows a negative count", () => {
  assert.deepEqual(quadrantRows(items(5), 1), { shown: 0, more: 5 });
});
