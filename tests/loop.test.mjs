// 카드 🔊 반복의 잠금화면 재생 시험. 실행: node --test tests/loop.test.mjs
// index.html 의 본 스크립트를 가짜 브라우저(vm)에 올려 실제 함수를 부른다. 네트워크·DB 쓰기 없음.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)]
  .map(m => m[1]).sort((a, b) => b.length - a.length)[0];

function loadApp({ keepBake = false } = {}) {
  const stub = new Proxy(function () {}, {
    get: (t, k) => k === Symbol.toPrimitive ? () => ""
      : k === "then" ? undefined
      : k === Symbol.iterator ? function* () {} : stub,
    apply: () => stub, construct: () => stub,
  });
  const auth = () => ({ onAuthStateChanged() {}, setPersistence: () => new Promise(() => {}) });
  auth.Auth = { Persistence: { LOCAL: "local" } };
  const handlers = [];
  const doc = new Proxy({ hidden: false }, {
    get: (t, k) => k === "hidden" ? t.hidden
      : k === "addEventListener" ? (name, fn) => { if (name === "visibilitychange") handlers.push(fn); }
      : stub[k],
  });
  const ctx = {
    console, URL: { createObjectURL: () => "blob:x", revokeObjectURL() {} }, URLSearchParams,
    document: doc, window: stub, navigator: stub, location: stub,
    history: stub, screen: stub, speechSynthesis: stub, Audio: stub, AudioContext: stub,
    MutationObserver: stub, MediaMetadata: stub, innerWidth: 400, innerHeight: 800, devicePixelRatio: 1,
    performance: { now: () => 0 }, matchMedia: () => stub,
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    firebase: { initializeApp() {}, firestore: Object.assign(() => stub, { FieldValue: { arrayUnion: (...v) => ({ union: v }) } }), auth },
    setTimeout: () => 0, setInterval: () => 0, clearTimeout() {}, clearInterval() {},
    requestAnimationFrame: () => 0, addEventListener() {}, scrollTo() {},
    fetch: () => new Promise(() => {}),
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  const run = code => vm.runInContext(code, ctx);
  // 가짜 오디오·서버 음성·WAV 굽기
  if (!keepBake) run(`
    var built = [], spoken = [];
    audioEl = { loop: false, src: "", paused: true, play() { this.paused = false; return Promise.resolve(); }, pause() { this.paused = true; } };
    voiceKey = () => SRV_PREFIX + "emma";
    abBuildBlob = async steps => { built.push(steps); return { url: "blob:loop", marks: [] }; };
    paintSpk = () => {}; toast = () => {};
    speakDevice = (t) => { spoken.push(t); };
  `);
  const hide = () => { doc.hidden; Reflect.set(doc, "hidden", true); handlers.forEach(fn => fn()); };
  const start = mode => run(`
    loop = { id: ++loopSeq, btn: { classList: { add() {}, remove() {} } }, text: "I live here.", mode: ${mode}, timer: 0, watch: 0 };
    loopPlay(loop.id);
  `);
  const tick = () => new Promise(r => setImmediate(r));
  return { run, hide, start, tick };
}

test("반복 모드는 쉼까지 붙인 한 파일을 오디오 자체 반복으로 튼다 (타이머 없음)", async () => {
  for (const [mode, gap] of [[1, 300], [2, "follow"]]) {
    const app = loadApp();
    app.start(mode);
    await app.tick();
    assert.equal(app.run("audioEl.src"), "blob:loop");
    assert.equal(app.run("audioEl.loop"), true);
    assert.equal(app.run("audioEl.paused"), false);
    assert.equal(app.run("built[0][0].gap"), gap);
    assert.equal(app.run("built[0][0].tail"), true);
  }
});

test("화면이 꺼져도 카드 반복은 멈추지 않는다", async () => {
  const app = loadApp();
  app.start(2);
  await app.tick();
  app.hide();
  assert.equal(app.run("loop !== null"), true);
  assert.equal(app.run("audioEl.paused"), false);
});

test("파일을 굽는 중에 화면이 꺼져도 이어서 반복한다", async () => {
  const app = loadApp();
  app.start(1);
  app.hide();
  await app.tick();
  assert.equal(app.run("loop !== null && audioEl.loop"), true);
});

test("기기 음성 반복은 잠금 중에 이어갈 수 없어 화면이 꺼지면 멈춘다", () => {
  const app = loadApp();
  app.run(`voiceKey = () => "device"`);
  app.start(1);
  app.hide();
  assert.equal(app.run("loop"), null);
});

test("굽기에 실패하면 예전 방식으로 한 번씩 재생한다", async () => {
  const app = loadApp();
  app.run(`abBuildBlob = async () => null; var once = 0; playOnce = () => { once++; };`);
  app.start(1);
  await app.tick();
  assert.equal(app.run("once"), 1);
  assert.equal(app.run("audioEl.loop"), false);
});

test("반복을 끄면 자체 반복도 풀린다", async () => {
  const app = loadApp();
  app.start(1);
  await app.tick();
  app.run("stopLoop()");
  assert.equal(app.run("audioEl.loop"), false);
  assert.equal(app.run("audioEl.paused"), true);
});

test("굽는 사이에 끄면 늦게 온 파일은 틀지 않는다", async () => {
  const app = loadApp();
  app.start(1);
  app.run("stopLoop()");
  await app.tick();
  assert.equal(app.run("audioEl.src"), "");
});

test("굽기에 실패한 뒤 다음 회차에서는 다시 굽지 않는다", async () => {
  const app = loadApp();
  app.run(`var bakes = 0; abBuildBlob = async () => { bakes++; return null; }; var once = 0; playOnce = () => { once++; };`);
  app.start(1);
  await app.tick();
  app.run("loopFallback(loop.id); loopPlay(loop.id)");
  await app.tick();
  assert.equal(app.run("bakes"), 1);
  assert.equal(app.run("once"), 2);
});

test("서버가 응답하지 않으면 시간 초과 뒤 타이머 방식으로 넘어가고 늦은 파일은 버린다", async () => {
  const app = loadApp();
  app.run(`var late, once = 0, timers = []; playOnce = () => { once++; };
    setTimeout = fn => { timers.push(fn); return 1; };
    abBuildBlob = () => new Promise(r => { late = r; });`);
  app.start(1);
  app.run("timers[0]()");
  app.run(`late({ url: "blob:late", marks: [] })`);
  await app.tick();
  assert.equal(app.run("once"), 1);
  assert.equal(app.run("audioEl.src"), "");
});

test("카드 반복만 써도 잠금화면 조작을 등록한다", async () => {
  const app = loadApp();
  app.run(`var inits = 0; abMediaInit = () => { inits++; };`);
  app.start(1);
  await app.tick();
  assert.equal(app.run("inits"), 1);
});

test("굽기용 음성 요청은 재생용과 다른 주소를 쓴다 (재생용 저장본은 CORS 에 막힌다)", async () => {
  const app = loadApp({ keepBake: true });
  app.run(`var urls = []; voiceKey = () => SRV_PREFIX + "Emma";
    abGetCtx = () => ({ sampleRate: 10, decodeAudioData: async () => ({}) });
    fetch = async u => { urls.push(u); return { ok: false }; };
    audioEl = { play: () => Promise.resolve(), pause() {} };
    speakServer("I live here.", "Emma", null);`);
  await app.run(`abBuildBlob([{ t: "I live here.", gap: 300 }])`);
  assert.equal(app.run("urls.length"), 1);
  assert.notEqual(app.run("urls[0]"), app.run("audioEl.src"));
  assert.ok(app.run("urls[0]").startsWith(app.run("audioEl.src")));
});

test("질문 버튼은 고른 음성과 상관없이 고정 음성으로 재생·반복한다", async () => {
  const app = loadApp({ keepBake: true });
  app.run(`var urls = []; voiceKey = () => "device-voice";
    abGetCtx = () => ({ sampleRate: 10, decodeAudioData: async () => ({}) });
    fetch = async u => { urls.push(u); return { ok: false }; };
    audioEl = { play: () => Promise.resolve(), pause() {} };
    var qbtn = { dataset: { voice: QUESTION_VOICE }, classList: { add() {}, remove() {} } };`);
  assert.equal(app.run("voiceFor(qbtn)"), "srv:Erinome");
  assert.equal(app.run("voiceFor(null)"), "device-voice");
  app.run(`playOnce("How are you?", qbtn)`);
  assert.match(app.run("audioEl.src"), /v=Erinome&/);
  await app.run(`abBuildBlob([{ t: "How are you?", gap: 300, v: QUESTION_VOICE }])`);
  assert.match(app.run("urls[0]"), /v=Erinome&/);
  assert.match(app.run(`spkBtn("How are you?", true, true, QUESTION_VOICE)`), /data-voice="Erinome"/);
  assert.doesNotMatch(app.run(`spkBtn("Hi.", true)`), /data-voice/);
  assert.match(html, /spkBtn\(plain\(e\.question\), true, isFullSentence\(e\.question\), QUESTION_VOICE\)/);
});
