// Values that come from outside (weather, Wikipedia) reach the page as numbers or escaped text, never as markup.
// Run by tests/test_onthisday_source.py (node --test tests/slide_text.test.mjs).
import { test } from "node:test";
import assert from "node:assert/strict";
import { forecast } from "../web/slides/calendar.js";
import { render } from "../web/slides/onthisday.js";

const daily = rain => ({ daily: { time: ["2026-12-19", "2026-12-20"], weather_code: [0, 3],
  temperature_2m_max: [40.4, 38], temperature_2m_min: [28, 25.6], precipitation_probability_max: rain } });

test("forecast: rain chance is a whole number", () => {
  const html = forecast(daily([12.4, 80]));
  assert.match(html, />12% rain</);
  assert.match(html, />80% rain</);
});

test("forecast: a missing or non-numeric rain chance shows 0, not the value", () => {
  for (const rain of [[null, undefined], ["<img src=x onerror=1>", "<b>9</b>"], undefined]) {
    const html = forecast({ daily: { ...daily([]).daily, precipitation_probability_max: rain } });
    assert.equal((html.match(/>0% rain</g) || []).length, 2);
    assert.ok(!html.includes("<img") && !html.includes("<b>"));
  }
});

// Just enough of a DOM for onthisday.render: it writes el.innerHTML, then measures and tidies a few nodes.
function fakeDom() {
  const styles = {};
  const node = () => ({ style: { setProperty: (k, v) => { styles[k] = v; } }, clientHeight: 400, offsetTop: 0, offsetHeight: 0,
    complete: true, naturalWidth: 10, querySelectorAll: () => [], closest: () => node() });
  globalThis.document = { getElementById: () => ({}), head: { insertAdjacentHTML() {} } };
  globalThis.getComputedStyle = () => ({ lineHeight: "20px" });
  const el = { innerHTML: "", querySelector: () => node(), querySelectorAll: () => [] };
  return { el, styles };
}

const event = extra => ({ year: 1969, text: "Sample event", title: "Sample", description: "", extract: "Sample text.",
  related: [], image: null, ...extra });

test("on this day: the year is written as text", async () => {
  const { el } = fakeDom();
  await render(el, { month: 12, day: 19, events: [event({ year: "<i>1969</i>" })] }, { title: "On this day" });
  assert.ok(el.innerHTML.includes("&lt;i&gt;1969&lt;/i&gt;"));
  assert.ok(!el.innerHTML.includes("<i>1969</i>"));
});

test("on this day: the picture address is not written into a style attribute", async () => {
  const { el, styles } = fakeDom();
  const src = "https://upload.wikimedia.org/a');color:red;x:url('b.jpg";
  await render(el, { month: 12, day: 19, events: [event({ image: { src, w: 1000, h: 800, title: "Sample" } })] }, { title: "On this day" });
  assert.ok(!/style="[^"]*background-image/.test(el.innerHTML));
  assert.equal(styles["background-image"], `url(${JSON.stringify(src)})`);
});
