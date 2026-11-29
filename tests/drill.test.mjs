// 실수 드릴 1단계 시험. 실행: node --test tests/drill.test.mjs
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
const drill = (over = {}) => ({
  id: "d1", source: "chatgpt-review", category: "drill", pattern: "전치사",
  expression: "I live here.", ko: "저 여기 살아요.", chunks: "", learnedDate: "2026-11-29",
  stage: 5, studied: true, nextReview: "9999-12-31", ...over,
});
const newCard = { id: "n1", source: "manual", expression: "eat out", meaning: "외식하다", learnedDate: "2026-12-01", stage: 0, nextReview: "2026-12-02" };
const dueCard = { ...newCard, id: "n2", expression: "run errands", studied: true, stage: 1, nextReview: "2026-12-09" };

test("붙여넣기: 실수 드릴 머리글·날짜·패턴을 읽는다", () => {
  const r = app.call("parseReviewNote", NOTE.replace("2026년 11월 29일 (일)", "2026년 11월 22일 (일)"));
  assert.equal(r.drill, true);
  assert.equal(r.date, "2026-11-22");
  assert.deepEqual(r.items.map(i => i.pattern), ["전치사", "관사"]);
  assert.equal(r.items[0].expression, "Yeah, I live here, just a few blocks away.");
  assert.equal(r.items[0].wrong, "I live in here.");
});

test("붙여넣기: 일반 노트는 실수 드릴로 보지 않고 점 형식 날짜를 그대로 읽는다", () => {
  const note = "🗣️ 영어 회화 복습 노트\n2026.08.21 (금)\n\n1. 주말 — 인사\n\n오늘의 질문\nHow are you?\n잘 지내요?\n\nNatural Corrected Answer\nI'm good.\n뜻: 잘 지내요.\n";
  const r = app.call("parseReviewNote", note);
  assert.equal(r.drill, false);
  assert.equal(r.date, "2026-08-21");
  assert.equal(r.items.length, 1);
});

test("패턴명: 대시 앞부분, 대시가 없으면 빈 값", () => {
  assert.equal(app.call("patternOf", "시간 시제 — 어제 갔어요"), "시간 시제");
  assert.equal(app.call("patternOf", "전치사 - 여기"), "전치사");
  assert.equal(app.call("patternOf", "그냥 제목"), "");
});

test("저장 문서: 드릴은 category·pattern 을 갖고, 일반 노트에는 새 필드가 없다", () => {
  const item = app.call("parseReviewNote", NOTE).items[0];
  const d = app.call("buildImportDoc", item, "drill", {});
  assert.equal(d.category, "drill");
  assert.equal(d.pattern, "전치사");
  assert.equal(d.nextReview, "9999-12-31");
  // 옛 버전 화면에서도 배울 표현·복습·말하기 큐에 안 섞이게 「졸업한 카드」 모양으로 저장한다
  assert.equal(d.studied, true);
  assert.equal(d.stage, 5);
  const n = app.run(`today = "2026-12-10"; return buildImportDoc(${JSON.stringify(item)}, "note", {});`);
  assert.equal("category" in n, false);
  assert.equal("pattern" in n, false);
  assert.equal("drillLog" in n, false);
  assert.equal(n.nextReview, "2026-12-11");
});

test("갱신 패치: 학습 기록·졸업 기록은 건드리지 않는다", () => {
  const item = app.call("parseReviewNote", NOTE).items[0];
  const p = app.call("buildImportPatch", item, "drill", {});
  for (const k of ["stage", "studied", "nextReview", "drillRight", "drillWrong", "drillGrad", "drillReset"]) assert.equal(k in p, false, k);
  assert.equal(p.pattern, "전치사");
  assert.equal("pattern" in app.call("buildImportPatch", item, "note", {}), false);
});

test("중복 검사: 같은 카테고리 안에서만", () => {
  app.setCards([{ ...newCard, id: "x", expression: "I live here." }]);
  assert.equal(app.call("findDupId", "I live here.", "drill"), "");
  assert.equal(app.call("findDupId", "i live here. ", "note"), "x");
  app.setCards([drill()]);
  assert.equal(app.call("findDupId", "I live here.", "note"), "");
  assert.equal(app.call("findDupId", "I live here.", "drill"), "d1");
});

const answer = (card, ok, date) => ({ ...card, ...app.call("drillRecordPatch", card, ok, date) });

const state = (c, date) => app.call("drillState", c, date);

test("간격: 3일·7일을 띄운 정답만 진도에 들어간다", () => {
  let c = answer(drill(), true, "2026-12-01");
  assert.equal(state(c, "2026-12-01").count, 1);
  assert.equal(state(c, "2026-12-01").due, "2026-12-04");
  c = answer(c, true, "2026-12-03");                       // 이르다
  assert.equal(state(c, "2026-12-03").count, 1);
  c = answer(c, true, "2026-12-04");
  assert.equal(state(c, "2026-12-04").due, "2026-12-11");
  c = answer(c, true, "2026-12-10");                       // 이르다
  assert.equal(state(c, "2026-12-10").count, 2);
  assert.equal(app.call("isDrillGraduated", c, "2026-12-10"), false);
  c = answer(c, true, "2026-12-11");
  assert.equal(state(c, "2026-12-11").count, 3);
  assert.equal(app.call("isDrillGraduated", c, "2026-12-11"), true);
});

const passed = () => ["2026-12-01", "2026-12-04", "2026-12-11"].reduce((c, d) => answer(c, true, d), drill());

test("졸업 확인: 30일 뒤 다시 나오고, 맞히면 최종 졸업", () => {
  let c = passed();
  assert.equal(state(c, "2026-12-11").due, "2027-01-10");
  assert.equal(app.call("isDrillGraduated", c, "2027-01-09"), true);
  assert.equal(app.call("isDrillGraduated", c, "2027-01-10"), false);
  assert.equal(state(c, "2027-01-10").check, true);
  c = answer(c, true, "2027-01-12");
  assert.equal(state(c, "2027-01-12").final, true);
  assert.equal(state(c, "2027-06-01").due, null);
  assert.equal(app.call("isDrillGraduated", c, "2027-06-01"), true);
});

test("졸업 확인 전에 연습으로 맞혀도 확인한 것으로 치지 않고, 틀리면 처음부터", () => {
  const early = answer(passed(), true, "2026-12-20");
  assert.equal(state(early, "2027-01-10").final, false);
  const wrong = answer(passed(), false, "2027-01-10");
  assert.equal(state(wrong, "2027-01-10").count, 0);
  assert.equal(app.call("isDrillGraduated", wrong, "2027-01-10"), false);
});

test("오늘 드릴 큐: 다음 간격이 안 된 카드는 빠지고, 확인 날이 되면 다시 나온다", () => {
  app.setCards([drill({ id: "soon", drillRight: ["2026-12-09"] }), drill({ id: "ready", drillRight: ["2026-12-07"] }),
    { ...passed(), id: "waiting" }, drill({ id: "check", drillRight: ["2026-10-01", "2026-10-04", "2026-10-11"] })]);
  assert.deepEqual(app.run("return drillQueue().map(e => e.id).sort()"), ["check", "ready"]);
  assert.equal(app.run("return drillNextDue()"), "2026-12-12");
});

test("졸업: 한 번 틀리면 0, 같은 날 다시 맞혀도 그날은 틀림", () => {
  let c = answer(answer(drill(), true, "2026-12-01"), true, "2026-12-04");
  c = answer(c, false, "2026-12-05");
  c = answer(c, true, "2026-12-05");
  assert.equal(app.call("drillState", c).count, 0);
  assert.deepEqual(c.drillWrong, ["2026-12-05"]);
});

test("기록 패치는 원본 카드를 바꾸지 않는다", () => {
  assert.equal(app.run(`const c = ${JSON.stringify(drill())}; drillRecordPatch(c, true, "2026-12-01"); return "drillRight" in c;`), false);
});

test("수동 졸업과 취소", () => {
  let c = drill();
  c = { ...c, ...app.call("drillGradPatch", true, "2026-12-01") };
  assert.equal(app.call("isDrillGraduated", c), true);
  c = answer(c, false, "2026-12-02");
  assert.equal(app.call("isDrillGraduated", c), false);
  let d = drill();
  for (const day of ["2026-12-01", "2026-12-04", "2026-12-11"]) d = answer(d, true, day);
  d = { ...d, ...app.call("drillGradPatch", false, "2026-12-11") };
  assert.equal(app.call("isDrillGraduated", d), false);
  assert.equal(app.call("drillState", d).count, 0);
  d = answer(d, true, "2026-12-12");
  assert.equal(app.call("drillState", d).count, 1);
});

test("기존 큐(배울 표현·복습)에는 드릴 카드가 없다", () => {
  app.setCards([newCard, dueCard, drill()]);
  assert.deepEqual(app.run("return newItems().map(e => e.id)"), ["n1"]);
  assert.deepEqual(app.run("return dueItems().map(e => e.id)"), ["n2"]);
  assert.deepEqual(app.run("return noteCards().map(e => e.id)"), ["n1", "n2"]);
});

test("오늘 드릴 큐: 졸업·오늘 답한 카드는 빠진다", () => {
  app.setCards([drill({ id: "a" }), drill({ id: "b", drillGrad: true }),
    drill({ id: "c", drillWrong: ["2026-12-10"] }), newCard]);
  assert.deepEqual(app.run("return drillQueue().map(e => e.id)"), ["a"]);
});

test("필터: 드릴 카드가 없으면 항상 복습 노트, 있으면 고른 값", () => {
  app.setCards([newCard]);
  assert.equal(app.run(`scopeState.review = "drill"; return scopeOf("review");`), "note");
  app.setCards([newCard, drill()]);
  assert.equal(app.run(`return scopeOf("review");`), "drill");
  app.run(`scopeState.review = "note";`);
});

test("게임 출제 범위: 기본은 드릴 제외, 드릴 범위는 미졸업만", () => {
  const long = { expression: "I live right here.", chunks: "" };
  app.setCards([newCard, drill({ id: "a", ...long }), drill({ id: "b", drillGrad: true, ...long })]);
  assert.deepEqual(app.run(`scopeState.game = "note"; return gamePool().map(e => e.id)`), ["n1"]);
  assert.deepEqual(app.run(`scopeState.game = "drill"; return gamePool().map(e => e.id)`), ["a"]);
  assert.deepEqual(app.run(`scopeState.game = "all"; return gamePool().map(e => e.id)`), ["n1", "a"]);
  app.run(`scopeState.game = "note";`);
});

test("귀로 복습 범위", () => {
  app.setCards([newCard, dueCard, drill({ id: "a" }), drill({ id: "b", drillGrad: true })]);
  const ids = (scope, cat) => app.run(`scopeState.ab = "${scope}"; return abPool("${cat}").map(e => e.id).sort()`);
  assert.deepEqual(ids("note", "today"), ["n1", "n2"]);
  assert.deepEqual(ids("drill", "today"), ["a"]);
  assert.deepEqual(ids("all", "today"), ["a", "n1", "n2"]);
  assert.deepEqual(ids("note", "all"), ["n1", "n2"]);
  assert.deepEqual(ids("drill", "all"), ["a", "b"]);
  assert.deepEqual(ids("drill", "grad"), ["b"]);
  assert.deepEqual(ids("drill", "new"), []);
  app.run(`scopeState.ab = "note";`);
});

test("표현 목록: 졸업 드릴은 기본으로 숨고, 패턴으로 모아 본다", () => {
  app.setCards([newCard, drill({ id: "a" }), drill({ id: "b", drillGrad: true }),
    drill({ id: "c", pattern: "관사" })]);
  const ids = code => app.run(`${code}; return bankBase().map(e => e.id).sort()`);
  assert.deepEqual(ids(`scopeState.lib = "note"; drillShowGrad = false; drillPattern = ""`), ["n1"]);
  assert.deepEqual(ids(`scopeState.lib = "drill"`), ["a", "c"]);
  assert.deepEqual(ids(`drillPattern = "관사"`), ["c"]);
  assert.deepEqual(ids(`drillPattern = ""; drillShowGrad = true`), ["a", "b", "c"]);
  assert.deepEqual(ids(`scopeState.lib = "all"; drillShowGrad = false`), ["a", "c", "n1"]);
  app.run(`scopeState.lib = "note";`);
});

test("패턴별 진행률", () => {
  const list = [drill({ id: "a" }), drill({ id: "b", drillGrad: true }), drill({ id: "c", pattern: "" })];
  assert.deepEqual(app.call("patternProgress", list),
    [{ pattern: "전치사", total: 2, grad: 1 }, { pattern: "기타", total: 1, grad: 0 }]);
});

test("저장 패치: 날짜는 덧붙이기만 한다 — 다른 기기의 기록을 지우지 않는다", () => {
  assert.deepEqual(app.call("drillWritePatch", true, "2026-12-01"), { drillRight: { union: ["2026-12-01"] } });
  assert.deepEqual(app.call("drillWritePatch", false, "2026-12-01"),
    { drillWrong: { union: ["2026-12-01"] }, drillGrad: false });
});

test("두 기기 기록이 합쳐지면 같은 날 틀림이 이긴다", () => {
  const c = drill({ drillRight: ["2026-12-01", "2026-12-02", "2026-12-03"], drillWrong: ["2026-12-03"] });
  assert.equal(app.call("drillState", c).count, 0);
  assert.equal(app.call("isDrillGraduated", c), false);
});

test("드릴 카드는 학습 상태여도 말하기·응용 0회·하루 몫에 들어가지 않는다", () => {
  app.setCards([dueCard, drill({ studiedAt: "2026-12-10" })]);
  assert.deepEqual(app.run("spPicked = { date: '', ids: [] }; return pickSpeakCards().map(e => e.id)"), ["n2"]);
  assert.equal(app.run("return studiedToday()"), 0);
  assert.deepEqual(app.run("return planRebalance()"), []);
});

test("게임 가중치: 드릴은 졸업 카드 가중치(0.2)로 눌리지 않는다", () => {
  assert.equal(app.call("weightOf", drill()) > 1, true);
});

test("날짜: 「2026년 11월 2주차」는 날짜로 읽지 않는다", () => {
  const r = app.run(`today = "2026-12-10"; return parseReviewNote(${JSON.stringify(NOTE.replace("2026년 11월 29일 (일)", "2026년 11월 2주차"))});`);
  assert.equal(r.date, "2026-12-10");
});

// ── 2단계: 드릴 게임 ──
const parsed = () => app.run(`today = "2026-12-10"; return parseReviewNote(${JSON.stringify(NOTE)}).items
  .map((it, i) => ({ id: "g" + (i + 1), ...buildImportDoc(it, "drill", {}) }));`);

test("교정 포인트: 「A → B: 이유」 줄만 읽는다", () => {
  assert.deepEqual(app.call("fixesOf", parsed()[0]),
    [{ a: "live in here", b: "live here", why: "here는 그 자체로 「여기에」라 in을 안 붙여요" }]);
  assert.deepEqual(app.call("fixesOf", { why: "그냥 설명\n어제 → 오늘: 한국어\n`go` → `went`" }),
    [{ a: "go", b: "went", why: "" }]);
});

test("빈칸: 정답 문장에서 B 를 비우고, 보기에 A 가 반드시 들어간다", () => {
  const cards = parsed();
  const q = app.run(`return drillBlank(${JSON.stringify(cards[0])}, ${JSON.stringify(cards)}, () => 0.3)`);
  assert.equal(q.before, "Yeah, I ");
  assert.equal(q.after, ", just a few blocks away.");
  const texts = q.options.map(o => o.text);
  assert.ok(texts.length >= 3 && texts.length <= 4);
  assert.equal(new Set(texts.map(t => t.toLowerCase())).size, texts.length);
  assert.ok(texts.includes("live in here"));
  assert.deepEqual(q.options.filter(o => o.ok).map(o => o.text), ["live here"]);
});

test("빈칸: B 가 문장에 없거나 보기가 모자라면 만들지 않는다", () => {
  const cards = parsed();
  assert.equal(app.run(`return drillBlank(${JSON.stringify({ ...cards[0], why: "x y → zz top: 없음" })}, ${JSON.stringify(cards)})`), null);
  assert.equal(app.run(`return drillBlank(${JSON.stringify(cards[0])}, [${JSON.stringify(cards[0])}])`), null);
});

test("빈칸: B 가 문장에 두 번 이상 나오면 자리를 알 수 없어 만들지 않는다", () => {
  const cards = parsed();
  const c = { ...cards[0], expression: "Can you send the report to the owner?", why: "a → the: 특정한 것" };
  assert.equal(app.run(`return drillBlank(${JSON.stringify(c)}, ${JSON.stringify(cards)})`), null);
});

test("맞힘 기록은 판이 끝난 날이 아니라 답한 날짜로 남긴다", () => {
  app.setCards([drill({ id: "a" }), drill({ id: "b" })]);
  const r = app.run(`let g = newDrillGame([{ id: "a", kind: "fix" }, { id: "b", kind: "recall" }, { id: "a", kind: "ox" }]);
    for (const day of ["2026-12-10", "2026-12-11", "2026-12-11"]) { g = { ...drillStep(g, true, day).game, i: g.i + 1 }; }
    return drillSummary(g, expressions).rights;`);
  assert.deepEqual(r, [{ id: "a", d: "2026-12-10" }, { id: "b", d: "2026-12-11" }]);
});

test("문제 종류: 카드 한 장에서 4종이 만들어지고, 틀린 문장이 없으면 O/X·고치기가 빠진다", () => {
  const cards = parsed();
  const kinds = c => app.run(`return drillKinds(${JSON.stringify(c)}, ${JSON.stringify(cards)}).map(q => q.kind)`);
  assert.deepEqual(kinds(cards[0]), ["ox", "fix", "blank", "recall"]);
  assert.deepEqual(kinds({ ...cards[0], wrong: "" }), ["blank", "recall"]);
  assert.deepEqual(kinds({ ...cards[0], wrong: cards[0].expression }), ["blank", "recall"]);
});

test("O/X: 보여 준 문장과 정답이 일치하고 평문이다", () => {
  const c = parsed()[0];
  const ox = r => app.run(`return drillKinds(${JSON.stringify(c)}, [], () => ${r}).find(q => q.kind === "ox")`);
  const t = ox(0.1), f = ox(0.9);
  assert.deepEqual([t.isRight, t.text], [true, c.expression]);
  assert.deepEqual([f.isRight, f.text], [false, "I live in here."]);
});

test("한→영: 뜻이나 응용 문장의 한국어만 보여 주고 그에 맞는 영어가 정답", () => {
  const c = parsed()[0];
  const pairs = [[c.ko, c.expression], ...JSON.parse(c.useCases).map(u => [u.ko, u.en])];
  for (const r of [0, 0.3, 0.6, 0.99]) {
    const q = app.run(`return drillKinds(${JSON.stringify(c)}, [], () => ${r}).find(x => x.kind === "recall")`);
    assert.ok(pairs.some(([ko, en]) => ko === q.prompt && en === q.answer), JSON.stringify(q));
  }
});

test("한 판 10문제: 카드가 적어도 채우고, 4종이 섞인다", () => {
  const cards = parsed();
  const qs = app.run(`return buildDrillRounds(${JSON.stringify(cards)}, ${JSON.stringify(cards)})`);
  assert.equal(qs.length, 10);
  assert.equal(new Set(qs.map(q => q.kind)).size, 4);
  assert.equal(new Set(qs.slice(0, 8).map(q => q.id + q.kind)).size, 8);
  const many = Array.from({ length: 14 }, (_, i) => ({ ...cards[0], id: "m" + i }));
  const big = app.run(`return buildDrillRounds(${JSON.stringify(many)}, ${JSON.stringify(many)})`);
  assert.equal(big.length, 10);
  assert.equal(new Set(big.map(q => q.id)).size, 10);
  assert.deepEqual(app.run(`return buildDrillRounds([], [])`), []);
});

test("출제 대상: 기본은 미졸업만, 졸업 포함·패턴 선택 가능", () => {
  app.setCards([newCard, drill({ id: "a" }), drill({ id: "b", drillGrad: true }), drill({ id: "c", pattern: "관사" })]);
  const ids = (p, g) => app.run(`return drillGamePool("${p}", ${g}).map(e => e.id)`);
  assert.deepEqual(ids("", false), ["a", "c"]);
  assert.deepEqual(ids("", true), ["a", "b", "c"]);
  assert.deepEqual(ids("관사", false), ["c"]);
});

test("진행: 틀린 문제는 뒤에 한 번만 다시 나오고, 원본 판은 바뀌지 않는다", () => {
  const r = app.run(`const g0 = newDrillGame([{ id: "a", kind: "fix" }, { id: "b", kind: "ox" }]);
    const s1 = drillStep(g0, false);
    const s2 = drillStep({ ...s1.game, i: 1 }, true);
    const s3 = drillStep({ ...s2.game, i: 2 }, false);
    return { base: g0.rounds.length, after: s1.game.rounds.length, first: s1.firstWrong,
      last: s3.game.rounds.length, again: s3.firstWrong, retry: s1.game.rounds[2].retry };`);
  assert.deepEqual(r, { base: 2, after: 3, first: true, last: 3, again: false, retry: true });
});

test("결과: 점수는 첫 시도 기준, 틀린 카드와 패턴별 정답률, 맞힘 기록 대상", () => {
  app.setCards([drill({ id: "a" }), drill({ id: "b", pattern: "관사" }), drill({ id: "c", pattern: "관사" })]);
  const r = app.run(`let g = newDrillGame([{ id: "a", kind: "fix" }, { id: "b", kind: "recall" }, { id: "c", kind: "fix" }]);
    for (const ok of [false, true, true, true]) { g = { ...drillStep(g, ok).game, i: g.i + 1 }; }
    return drillSummary(g, expressions);`);
  assert.equal(r.score, 2);
  assert.equal(r.total, 3);
  assert.deepEqual(r.wrong.map(e => e.id), ["a"]);
  assert.deepEqual(r.rights.map(x => x.id), ["b", "c"]);
  assert.deepEqual(r.patterns, [{ pattern: "전치사", ok: 0, total: 1 }, { pattern: "관사", ok: 2, total: 2 }]);
});

test("게임: O/X·빈칸만 맞힌 카드는 진도에 넣지 않는다", () => {
  app.setCards([drill({ id: "a" }), drill({ id: "b" })]);
  const r = app.run(`let g = newDrillGame([{ id: "a", kind: "ox" }, { id: "b", kind: "blank" }]);
    for (const ok of [true, true]) { g = { ...drillStep(g, ok).game, i: g.i + 1 }; }
    return drillSummary(g, expressions);`);
  assert.deepEqual(r.rights, []);
  assert.equal(r.score, 2);
});

test("기존 게임(전체 범위): 드릴은 틀림만 기록하고 맞힘은 진도에 넣지 않는다", () => {
  assert.deepEqual(app.call("gameDrillPatch", drill(), true), { local: {}, write: {} });
  const no = app.run(`today = "2026-12-10"; return gameDrillPatch(${JSON.stringify(drill())}, false);`);
  assert.deepEqual(no.local, { drillWrong: ["2026-12-10"], drillGrad: false });
  assert.deepEqual(no.write, { drillWrong: { union: ["2026-12-10"] }, drillGrad: false });
});

test("졸업 수: 확인 차례가 된 카드는 졸업으로 세지 않는다", () => {
  const check = drill({ id: "c", drillRight: ["2026-10-01", "2026-10-04", "2026-10-11"] });
  app.setCards([check, drill({ id: "g", drillGrad: true })]);
  assert.equal(app.run("return drillGradCount(expressions)"), 1);
});

test("오늘 틀린 카드는 다음 차례가 내일이다", () => {
  const c = drill({ id: "w", drillWrong: ["2026-12-10"] });
  app.setCards([c, drill({ id: "later", drillRight: ["2026-12-09"] })]);
  assert.equal(app.run("return drillNextDue()"), "2026-12-11");
  assert.equal(app.run(`return drillStatusText(expressions[0])`), "0/3 · 다음 12/11");
});

test("게임 순서: 차례가 된 카드를 먼저 낸다", () => {
  const due = drill({ id: "due", drillRight: ["2026-11-29", "2026-12-03"], ko: "가", wrong: "" });
  const waiting = Array.from({ length: 12 }, (_, i) => drill({ id: "w" + i, drillRight: ["2026-12-09"], ko: "나" }));
  app.setCards([...waiting, due]);
  assert.equal(app.run("return buildDrillRounds(expressions, expressions)[0].id"), "due");
});

const done = ["2026-11-01", "2026-11-04", "2026-11-11"];
const reopen = (cards, patterns) => {
  app.setCards(cards);
  return app.run(`return drillReopen(${JSON.stringify(patterns)})`);
};

test("재발: 같은 패턴의 졸업 카드(수동·확인 대기·확인 차례·최종)만 다시 연다", () => {
  const r = reopen([
    drill({ id: "manual", drillGrad: true }),
    drill({ id: "waiting", drillRight: ["2026-11-28", "2026-12-01", "2026-12-08"] }),
    drill({ id: "check", drillRight: done }),
    drill({ id: "final", drillRight: [...done, "2026-12-05"] }),
    drill({ id: "learning", drillRight: ["2026-12-01"] }),
    drill({ id: "other", pattern: "관사", drillGrad: true }),
    { ...newCard, pattern: "전치사", drillGrad: true },
  ], ["전치사"]);
  assert.deepEqual(r.map(x => x.id).sort(), ["check", "final", "manual", "waiting"]);
});

test("재발: 다시 연 카드는 0/3 이고 오늘 목록에 나오며 오늘 정답부터 센다", () => {
  const card = drill({ id: "g", drillGrad: true, drillRight: done });
  const [r] = reopen([card], ["전치사"]);
  assert.deepEqual(r.patch, { drillGrad: false, drillReset: "2026-12-09" });
  const opened = { ...card, ...r.patch };
  app.setCards([opened]);
  assert.equal(app.run("return drillState(expressions[0]).count"), 0);
  assert.deepEqual(app.run("return drillQueue().map(e => e.id)"), ["g"]);
  assert.equal(app.run(`return drillState({ ...expressions[0], drillRight: ${JSON.stringify([...done, "2026-12-10"])} }).count`), 1);
});

test("재발: 오늘 이미 답한 카드는 내일 정답부터 센다", () => {
  const [r] = reopen([drill({ id: "g", drillGrad: true, drillRight: ["2026-12-10"] })], ["전치사"]);
  assert.equal(r.patch.drillReset, "2026-12-10");
});

test("재발: 패턴이 비어 있거나 새 카드가 없으면 아무것도 열지 않는다", () => {
  const cards = [drill({ id: "g", drillGrad: true }), drill({ id: "e", pattern: "", drillGrad: true })];
  assert.deepEqual(reopen(cards, [""]), []);
  assert.deepEqual(reopen(cards, []), []);
});

test("재발 대상 패턴: 새로 추가되는 드릴 항목에서만 뽑는다", () => {
  const items = [
    { category: "drill", pattern: "전치사", dupId: "" },
    { category: "drill", pattern: "관사", dupId: "old" },
    { category: "note", pattern: "시제", dupId: "" },
    { category: "drill", pattern: "전치사", dupId: "" },
  ];
  assert.deepEqual(app.call("newDrillPatterns", items), ["전치사"]);
});

test("갱신과 다시 열기가 같은 카드면 두 내용이 모두 화면에 남는다", () => {
  const r = app.run(`return [...patchesById([{ id: "a", patch: { question: "새 질문" } }],
    [{ id: "a", patch: { drillGrad: false, drillReset: "2026-12-09" } }, { id: "b", patch: { drillGrad: false } }])]`);
  assert.deepEqual(r, [["a", { question: "새 질문", drillGrad: false, drillReset: "2026-12-09" }], ["b", { drillGrad: false }]]);
});
