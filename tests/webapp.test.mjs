// 홈 화면 앱 설정 시험. 실행: node --test tests/webapp.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = f => readFileSync(new URL("../" + f, import.meta.url));
const html = read("index.html").toString();
const pngSize = f => { const b = read(f); assert.equal(b.toString("latin1", 1, 4), "PNG"); return [b.readUInt32BE(16), b.readUInt32BE(20)]; };

test("index.html 이 홈 화면 앱 설정·아이콘·이름을 연결한다", () => {
  assert.match(html, /<link rel="manifest" href="manifest\.json">/);
  assert.match(html, /<link rel="apple-touch-icon" href="icon-180\.png">/);
  assert.match(html, /<meta name="apple-mobile-web-app-title" content="English">/);
});

test("manifest: 다른 앱과 겹치지 않는 식별값과 범위, 실제 아이콘 파일", () => {
  const m = JSON.parse(read("manifest.json"));
  assert.equal(m.id, "/english-tracker/");
  assert.equal(m.scope, "/english-tracker/");
  assert.equal(m.start_url, "/english-tracker/");
  assert.equal(m.display, "standalone");
  for (const i of m.icons) assert.equal(pngSize(i.src).join("x"), i.sizes);
  assert.deepEqual(pngSize("icon-180.png"), [180, 180]);
});
