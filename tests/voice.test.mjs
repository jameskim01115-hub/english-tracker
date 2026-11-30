// 유료 음성(Gemini Enceladus) 연결 시험. 실행: node --test tests/voice.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const block = (from, to) => { const a = html.indexOf(from); assert.ok(a >= 0, from); return html.slice(a, html.indexOf(to, a)); };

test("설정의 음성 목록에 Enceladus 가 있고 기본 음성은 그대로 Emma 다", () => {
  assert.match(block("const SRV_VOICES", "];"), /v: "Enceladus",\s*g: "M"/);
  assert.match(html, /const DEFAULT_SRV_VOICE = SRV_PREFIX \+ "Emma";/);
});

test("유료 음성은 미리 받기와 발음 탭에 넣지 않는다", () => {
  assert.doesNotMatch(block("function prewarmTTS", "\n}\n"), /Enceladus/);
  assert.doesNotMatch(block("const SAY_VOICES_F", "let sayVoice"), /Enceladus/);
});
