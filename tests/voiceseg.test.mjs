// 복습·귀로 복습 화면의 음성 선택 시험. 실행: node --test tests/voiceseg.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)]
  .map(m => m[1]).sort((a, b) => b.length - a.length)[0];

function load() {
  const stub = new Proxy(function () {}, {
    get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "then" ? undefined
      : k === Symbol.iterator ? function* () {} : stub,
    apply: () => stub, construct: () => stub,
  });
  const auth = () => ({ onAuthStateChanged() {}, setPersistence: () => new Promise(() => {}) });
  auth.Auth = { Persistence: { LOCAL: "local" } };
  const stored = new Map();
  const ctx = {
    console, URL, URLSearchParams, document: stub, window: stub, navigator: stub, location: stub,
    history: stub, screen: stub, speechSynthesis: stub, Audio: stub, AudioContext: stub,
    MutationObserver: stub, innerWidth: 400, innerHeight: 800, devicePixelRatio: 1,
    performance: { now: () => 0 }, matchMedia: () => stub,
    localStorage: { getItem: k => stored.get(k) ?? null, setItem: (k, v) => stored.set(k, v), removeItem() {} },
    firebase: { initializeApp() {}, firestore: Object.assign(() => stub, { FieldValue: { arrayUnion: () => ({}) } }), auth },
    setTimeout: () => 0, setInterval: () => 0, clearTimeout() {}, clearInterval() {},
    requestAnimationFrame: () => 0, addEventListener() {}, scrollTo() {}, fetch: () => new Promise(() => {}),
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  const run = code => vm.runInContext(code, ctx);
  run(`var loaded = 0, dropped = 0; abLoadItem = () => { loaded++; }; abResetPlayback = () => {};
    abDropNextCache = () => { dropped++; }; abPaint = () => {}; paintVoices = () => {}; stopLoop = () => {}; stopSayLoop = () => {};`);
  return run;
}

test("복습 탭과 귀로 복습 화면에 음성 선택 자리가 있다", () => {
  assert.equal((html.match(/data-voiceseg/g) || []).length >= 2, true);
  assert.match(html, /id="abGo"[\s\S]{0,300}data-voiceseg/);
  assert.match(html, /<div class="ab-opts">[\s\S]*?data-voiceseg[\s\S]*?<\/div>\s*<\/div>\s*<\/div>/);
});

test("버튼은 설정 음성 셋이고 지금 고른 것이 표시된다", () => {
  const run = load();
  const h = run(`voiceSegHtml()`);
  assert.deepEqual([...h.matchAll(/data-pick="(\w+)"/g)].map(m => m[1]), ["Enceladus", "Sadaltager", "Algenib"]);
  assert.match(h, /class="on" data-pick="Enceladus"/);
});

test("고르면 설정에 저장되고, 재생 중인 귀로 복습은 새 목소리로 다시 튼다", () => {
  const run = load();
  run(`ab = { id: 1, ready: false, items: [1], i: 0 }; abPaused = false; chooseVoice("Algenib")`);
  assert.equal(run("voiceKey()"), "srv:Algenib");
  assert.equal(run("loaded"), 1);
  assert.equal(run("dropped"), 1);
});

test("일시정지 중에 바꾸면 재생하지 않고 다음 ▶ 에서 새 목소리로 시작한다", () => {
  const run = load();
  run(`ab = { id: 1, ready: false, items: [1], i: 0, s: 3, steps: [{ phase: "follow" }], marks: [1] }; abPaused = true; chooseVoice("Sadaltager")`);
  assert.equal(run("JSON.stringify([ab.s, ab.steps, ab.marks])"), "[0,[],null]");
  assert.equal(run("loaded"), 0);
  assert.equal(run("ab.ready"), true);
});
