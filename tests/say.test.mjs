// 발음 탭의 Gemini 음성 시험. 실행: node --test tests/say.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)]
  .map(m => m[1]).sort((a, b) => b.length - a.length)[0];

function load(stored = {}) {
  const stub = new Proxy(function () {}, {
    get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "then" ? undefined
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
    localStorage: { getItem: k => stored[k] ?? null, setItem() {}, removeItem() {} },
    firebase: { initializeApp() {}, firestore: Object.assign(() => stub, { FieldValue: { arrayUnion: () => ({}) } }), auth },
    setTimeout: () => 0, setInterval: () => 0, clearTimeout() {}, clearInterval() {},
    requestAnimationFrame: () => 0, addEventListener() {}, scrollTo() {}, fetch: () => new Promise(() => {}),
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  const run = code => vm.runInContext(code, ctx);
  run(`sayAudio = { src: "", duration: 3, error: null, play: () => Promise.resolve(), pause() {} };`);
  return run;
}

test("발음 탭 음성은 Gemini 넷이고 예전 선택·최근 기록은 Enceladus 로 읽는다", () => {
  const run = load({ et_say_voice: "Andrew", et_say_recent: JSON.stringify([{ t: "Hi.", v: "Puck", s: 0.9 }, { t: "Yo.", v: "Erinome", s: 1 }]) });
  assert.equal(run(`JSON.stringify([...SAY_VOICES_F, ...SAY_VOICES_M].map(o => o.v))`),
    JSON.stringify(["Erinome", "Enceladus", "Sadaltager", "Algenib"]));
  assert.equal(run("sayVoice"), "Enceladus");
  assert.equal(run(`JSON.stringify(sayRecentList().map(x => x.v))`), JSON.stringify(["Enceladus", "Erinome"]));
});

test("속도는 같은 음성 파일의 재생 속도로 바꾼다 (속도마다 새로 만들지 않는다)", () => {
  const run = load();
  run(`saySpeak("I live here.", "Erinome", 0.7)`);
  const slow = run("sayAudio.src");
  assert.equal(run("sayAudio.playbackRate"), 0.7);
  run(`saySpeak("I live here.", "Erinome", 1.1)`);
  assert.equal(run("sayAudio.src"), slow);
  assert.equal(run("sayAudio.playbackRate"), 1.1);
  assert.match(slow, /v=Erinome&s=0\.9$/);
});

test("따라 말하기 쉼은 실제로 들린 길이로 잰다", () => {
  const run = load();
  run(`var ms = 0; saySpeak("I live here.", "Erinome", 0.5, v => { ms = v; }); sayAudio.onended();`);
  assert.equal(run("ms"), 6000);
});
