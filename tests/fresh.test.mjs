// 회화 다음 날 복습 시험. 실행: node --test tests/fresh.test.mjs
// index.html 의 본 스크립트를 가짜 브라우저(vm)에 올려 실제 함수를 부른다. 네트워크·DB 쓰기 없음.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)]
  .map(m => m[1]).sort((a, b) => b.length - a.length)[0];
const NOTE = readFileSync(new URL("./drill-note.txt", import.meta.url), "utf8");

function loadApp() {
  const stub = new Proxy(function () {}, {
    get: (t, k) => k === Symbol.toPrimitive ? () => ""
      : k === "then" ? undefined
      : k === Symbol.iterator ? function* () {} : stub,
    apply: () => stub, construct: () => stub,
  });
  const auth = () => ({ onAuthStateChanged() {}, setPersistence: () => new Promise(() => {}) });
  auth.Auth = { Persistence: { LOCAL: "local" } };
  const ctx = {
    console, URL, URLSearchParams, document: stub, window: stub, navigator: stub, location: stub,
    history: stub, screen: stub, speechSynthesis: stub, Audio: stub, AudioContext: stub,
    MutationObserver: stub, innerWidth: 400, innerHeight: 800, devicePixelRatio: 1,
    performance: { now: () => 0 }, matchMedia: () => stub,
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    firebase: { initializeApp() {}, firestore: Object.assign(() => stub, { FieldValue: { arrayUnion: (...v) => ({ union: v }) } }), auth },
    setTimeout: () => 0, setInterval: () => 0, clearTimeout() {}, clearInterval() {},
    requestAnimationFrame: () => 0, addEventListener() {}, scrollTo() {},
    fetch: () => new Promise(() => {}),
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  // 값은 JSON 으로 주고받는다 (vm 은 다른 realm 이라 deepEqual 이 어긋난다)
  const run = code => {
    const out = vm.runInContext(`JSON.stringify((() => { ${code} })())`, ctx);
    return out === undefined ? undefined : JSON.parse(out);
  };
  const call = (name, ...args) => run(`return ${name}(...${JSON.stringify(args)})`);
  const setCards = cards => run(`expressions = ${JSON.stringify(cards)}; today = "2026-12-10";`);
  return { run, call, setCards };
}

const app = loadApp();
const card = (id, over = {}) => ({ id, source: "chatgpt-review", expression: "I live here.", ko: "저 여기 살아요.",
  learnedDate: "2026-12-09", studied: true, studiedAt: "2026-12-09", stage: 0, nextReview: "2026-12-10", ...over });
const olds = n => Array.from({ length: n }, (_, i) => card("o" + i, { stage: 2, studiedAt: "2026-11-01" }));
const ids = code => app.run(`return ${code}.map(e => e.id)`);

test("가져오기: 새 노트 카드는 내일 바로 복습, 드릴은 그대로", () => {
  app.setCards([]);
  const d = app.run(`return buildImportDoc({ expression: "a", learnedDate: "2026-12-10" }, "note", {})`);
  assert.deepEqual([d.studied, d.fresh, d.stage, d.studiedAt, d.nextReview],
    [true, true, 0, "2026-12-10", "2026-12-11"]);
  const x = app.run(`return buildImportDoc({ expression: "a" }, CAT_DRILL, {})`);
  assert.equal(x.fresh, undefined);
});

test("어제 회화는 상한 없이, 예전 복습과 따로", () => {
  const fresh = Array.from({ length: 15 }, (_, i) => card("f" + i, { fresh: true }));
  app.setCards([...fresh, ...olds(20)]);
  assert.equal(ids("freshItems()").length, 15);
  assert.equal(ids("oldItems()").length, 20);
  assert.equal(app.run("return DAILY_CAP"), 12);
  const moved = app.run("return planRebalance().map(m => m.e.id)");
  assert.equal(moved.length, 8);
  assert.ok(moved.every(id => id.startsWith("o")));
});

test("어제 회화는 새 표현 하루 몫과 여유 계산에 안 들어간다", () => {
  app.setCards(Array.from({ length: 15 }, (_, i) => card("f" + i, { fresh: true, studiedAt: "2026-12-10" })));
  assert.equal(app.run("return studiedToday()"), 0);
  assert.equal(app.run("return newCapToday()"), 3);
});

test("첫 확인: 알아는 7일 뒤 마지막 확인, 애매·몰라는 반복 복습", () => {
  const f = card("f", { fresh: true });
  const next = kind => app.run(`return nextStep(${JSON.stringify(f)}, "${kind}")`);
  assert.deepEqual(next("good"), { stage: 4, nextReview: "2026-12-17" });
  assert.deepEqual(next("hard"), { stage: 1, nextReview: "2026-12-11" });
  assert.deepEqual(next("bad"), { stage: 0, nextReview: "2026-12-11" });
  const last = app.run(`return nextStep(${JSON.stringify(card("g", { stage: 4 }))}, "good")`);
  assert.deepEqual(last, { stage: 5, nextReview: "9999-12-31" });
});

test("듣기 「오늘」에는 오늘 가져온 회화도 들어간다", () => {
  app.setCards([card("t", { fresh: true, nextReview: "2026-12-11" })]);
  assert.deepEqual(ids('abPool("today")'), ["t"]);
});
