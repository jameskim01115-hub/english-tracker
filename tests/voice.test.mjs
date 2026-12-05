// 유료 음성(Gemini) 목록 시험. 실행: node --test tests/voice.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const block = (from, to) => { const a = html.indexOf(from); assert.ok(a >= 0, from); return html.slice(a, html.indexOf(to, a)); };

test("설정 목록은 유료 음성 셋뿐이고 기본은 Enceladus", () => {
  const list = [...block("const SRV_VOICES", "];").matchAll(/v: "(\w+)"/g)].map(m => m[1]);
  assert.deepEqual(list, ["Enceladus", "Sadaltager", "Algenib"]);
  assert.match(html, /const DEFAULT_SRV_VOICE = SRV_PREFIX \+ "Enceladus";/);
});

test("목록에서 뺀 음성을 골라 둔 기기는 기본 음성으로 옮긴다 (기기 음성 선택은 그대로)", () => {
  const code = block("(function migrateToPaidVoicesOnce", "})();") + "})();";
  const run = saved => {
    const store = new Map(saved === null ? [] : [["et_voice", saved]]);
    const localStorage = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
    new Function("localStorage", "SRV_PREFIX", "SRV_VOICES", "DEFAULT_SRV_VOICE", code)(
      localStorage, "srv:", [{ v: "Enceladus" }, { v: "Sadaltager" }, { v: "Algenib" }], "srv:Enceladus");
    return store.get("et_voice") ?? null;
  };
  assert.equal(run("srv:Emma"), "srv:Enceladus");
  assert.equal(run("srv:Puck"), "srv:Enceladus");
  assert.equal(run("srv:Sadaltager"), "srv:Sadaltager");
  assert.equal(run("com.apple.voice.Samantha"), "com.apple.voice.Samantha");
  assert.equal(run(null), null);
});

test("유료 음성은 미리 받지 않고 발음 탭에 넣지 않는다", () => {
  assert.doesNotMatch(html, /function prewarmTTS|prewarmTTS\(/);
  assert.doesNotMatch(block("const SAY_VOICES_F", "let sayVoice"), /Enceladus|Sadaltager|Algenib/);
});
