// 드래그해서 복사할 때 카드가 접히거나 창이 닫히지 않는지. 실행: node --test tests/drag.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const part = html.slice(html.indexOf("// ── 드래그와 클릭 구분"), html.indexOf("// ── 드래그와 클릭 구분 끝"));

function load(selection = null) {
  const downs = [];
  const ctx = { Math,
    document: { addEventListener: (n, fn) => { if (n === "pointerdown") downs.push(fn); } },
    window: { getSelection: () => selection } };
  vm.createContext(ctx);
  vm.runInContext(part, ctx);
  const press = (target, x, y) => downs.forEach(fn => fn({ target, clientX: x, clientY: y }));
  return { ctx, press };
}
const box = () => {
  const el = { shown: true, contains: n => n === el.text, text: {} };
  el.classList = { remove: () => { el.shown = false; } };
  el.addEventListener = (n, fn) => { el.click = fn; };
  return el;
};

test("제자리에서 누른 것은 클릭이다", () => {
  const { ctx, press } = load();
  press({}, 10, 10);
  assert.equal(ctx.isDragClick({ clientX: 12, clientY: 11 }, box()), false);
});

test("끌었거나 카드 안 글자가 선택돼 있으면 클릭으로 보지 않는다", () => {
  const a = load();
  a.press({}, 10, 10);
  assert.equal(a.ctx.isDragClick({ clientX: 90, clientY: 12 }, box()), true);
  const el = box();
  const b = load({ isCollapsed: false, anchorNode: el.text });
  b.press({}, 10, 10);
  assert.equal(b.ctx.isDragClick({ clientX: 10, clientY: 10 }, el), true);
});

test("다른 곳에 남은 선택은 카드 클릭을 막지 않는다", () => {
  const a = load({ isCollapsed: false, anchorNode: {} });
  a.press({}, 10, 10);
  assert.equal(a.ctx.isDragClick({ clientX: 10, clientY: 10 }, box()), false);
});

test("창 바깥: 안에서 시작해 밖에서 뗀 드래그는 닫지 않고, 바깥을 누르면 닫는다", () => {
  const { ctx, press } = load();
  const bg = box();
  ctx.closeOnBackdrop(bg);
  press({}, 100, 100);                              // 창 안에서 누름
  bg.click({ target: bg, clientX: 102, clientY: 101 });
  assert.equal(bg.shown, true);
  press(bg, 5, 5);                                  // 바깥에서 누름
  bg.click({ target: bg, clientX: 5, clientY: 5 });
  assert.equal(bg.shown, false);
});

test("네 개의 창과 카드가 이 판정을 쓴다", () => {
  for (const id of ["modalBg", "spBg", "impBg", "edBg"]) assert.ok(html.includes(`closeOnBackdrop(${id});`), id);
  assert.doesNotMatch(html, /target === (modalBg|spBg|impBg|edBg)\)/);
  assert.match(html, /isDragClick\(ev, card\)\) return;/);
  assert.match(html, /ev\.detail > 1\) \{ card\.classList\.toggle\("open", openBefore\); return; \}/);
});
