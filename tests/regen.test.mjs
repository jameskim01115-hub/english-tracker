// 🔊 길게 눌러 다시 만들기 시험. 실행: node --test tests/regen.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)]
  .map(m => m[1]).sort((a, b) => b.length - a.length)[0];

function load({ ok = true, status = 200, answer = true } = {}) {
  const stub = new Proxy(function () {}, {
    get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "then" ? undefined
      : k === Symbol.iterator ? function* () {} : stub,
    apply: () => stub, construct: () => stub,
  });
  const handlers = {};
  const doc = new Proxy({}, { get: (t, k) => k === "addEventListener"
    ? (n, fn) => { (handlers[n] = handlers[n] || []).push(fn); } : stub[k] });
  const auth = () => ({ onAuthStateChanged() {}, setPersistence: () => new Promise(() => {}) });
  auth.Auth = { Persistence: { LOCAL: "local" } };
  const stored = new Map(), timers = [], calls = [];
  const ctx = {
    console, URL, URLSearchParams, Math, document: doc, window: stub, navigator: stub, location: stub,
    history: stub, screen: stub, speechSynthesis: stub, Audio: stub, AudioContext: stub,
    MutationObserver: stub, innerWidth: 400, innerHeight: 800, devicePixelRatio: 1,
    performance: { now: () => 0 }, matchMedia: () => stub, confirm: () => answer,
    localStorage: { getItem: k => stored.get(k) ?? null, setItem: (k, v) => stored.set(k, v), removeItem() {} },
    firebase: { initializeApp() {}, firestore: Object.assign(() => stub, { FieldValue: { arrayUnion: () => ({}) } }), auth },
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; }, setInterval: () => 0,
    clearTimeout: id => { if (timers[id - 1]) timers[id - 1].off = true; }, clearInterval() {},
    requestAnimationFrame: () => 0, addEventListener() {}, scrollTo() {}, fetch: () => new Promise(() => {}),
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  const run = code => vm.runInContext(code, ctx);
  ctx.fetch = async (url, opt) => { calls.push({ url, method: opt && opt.method }); return { ok, status }; };
  run(`var said = []; toast = m => { said.push(m); }; stopLoop = () => {};`);
  const btn = { dataset: { say: "Honestly, it's late." }, closest: sel => sel.includes("spk") ? btn : null };
  const fire = (name, ev) => (handlers[name] || []).forEach(fn => fn(ev));
  const press = () => fire("pointerdown", { target: btn, clientX: 10, clientY: 10 });
  const holdTimer = () => timers.filter(t => t.ms === 700 && !t.off).pop();
  const click = () => {
    const ev = { target: btn, stopped: false, preventDefault() {}, stopImmediatePropagation() { this.stopped = true; }, stopPropagation() {} };
    fire("click", ev); return ev.stopped;
  };
  return { run, btn, fire, press, holdTimer, click, calls };
}
const tick = () => new Promise(r => setImmediate(r));

test("짧게 누르면 아무것도 바뀌지 않는다 (타이머 취소, 클릭 통과)", () => {
  const a = load();
  a.press();
  a.fire("pointerup", { target: a.btn });
  assert.equal(a.holdTimer(), undefined);
  assert.equal(a.click(), false);
});

test("길게 누르면 다시 만들고, 손을 뗄 때의 클릭은 재생으로 이어지지 않는다", async () => {
  const a = load();
  a.press();
  a.holdTimer().fn();
  await tick();
  assert.equal(a.calls.length, 1);
  assert.equal(a.calls[0].method, "POST");
  assert.match(a.calls[0].url, /\/regen\?t=Honestly.*&v=Enceladus$/);
  assert.equal(a.click(), true);
  a.press(); a.fire("pointerup", { target: a.btn });
  assert.equal(a.click(), false);
});

test("누른 채 밀면(스크롤·드래그) 취소한다", () => {
  const a = load();
  a.press();
  a.fire("pointermove", { target: a.btn, clientX: 60, clientY: 10 });
  assert.equal(a.holdTimer(), undefined);
});

test("확인창에서 취소하면 요청하지 않는다", async () => {
  const a = load({ answer: false });
  a.press(); a.holdTimer().fn(); await tick();
  assert.equal(a.calls.length, 0);
});

test("성공하면 그 문장·음성만 새 주소로 듣고, 실패하면 그대로다", async () => {
  const a = load();
  const before = a.run(`ttsUrl("Honestly, it's late.", "Enceladus")`);
  const other = a.run(`ttsUrl("Honestly, it's late.", "Algenib")`);
  a.press(); a.holdTimer().fn(); await tick();
  assert.equal(a.run(`ttsUrl("Honestly, it's late.", "Enceladus")`), before + "&n=1");
  assert.equal(a.run(`ttsUrl("Honestly, it's late.", "Algenib")`), other);
  const b = load({ ok: false, status: 429 });
  b.press(); b.holdTimer().fn(); await tick();
  assert.equal(b.run(`ttsUrl("Honestly, it's late.", "Enceladus")`), before);
});

test("질문 버튼은 질문 음성을 다시 만들고, 기기 음성이면 대상이 아니다", async () => {
  const a = load();
  a.btn.dataset.voice = "Erinome";
  a.press(); a.holdTimer().fn(); await tick();
  assert.match(a.calls[0].url, /&v=Erinome$/);
  const b = load();
  b.run(`voiceKey = () => "device-voice"`);
  b.press();
  assert.equal(b.holdTimer(), undefined);
});
