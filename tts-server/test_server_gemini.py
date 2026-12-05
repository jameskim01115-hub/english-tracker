"""server.py 의 Gemini 연결 검증 — `python3 test_server_gemini.py`. 가짜 라이브러리, 네트워크 호출 없음."""
import os
import sys
import tempfile
import threading
import types
import urllib.request

for name in ("numpy", "soundfile"):
    sys.modules.setdefault(name, types.ModuleType(name))
os.environ.update(TTS_CACHE=tempfile.mkdtemp(), GEMINI_TTS_KEY="")
import server as s  # noqa: E402

s.kokoro_synth = lambda t, v, sp: b"PUCK"
srv = s.ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
fails = 0


def get(query):
    r = urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}{query}")
    return r.read(), r.headers.get("Cache-Control")


def check(name, ok):
    global fails
    fails += not ok
    print("OK  " if ok else "FAIL", name)


check("키가 없으면 Puck + 저장 금지", get("/tts?t=Hello&v=Enceladus&s=0.9") == (b"PUCK", "no-store"))
calls = []
s.gemini.key = "k"
s.gemini.fetch = lambda b, k: calls.append(1) or {"steps": [{"type": "model_output", "content": [
    {"type": "audio", "data": "UklGRg=="}]}]}
s.gemini.encode = lambda w: b"GEM"
got = [get(q) for q in ("/tts?t=Hello&v=Enceladus&s=0.9", "/tts?r=2&t=Hello&v=Enceladus&s=1.2&cors=1")]
check("속도·추가 값이 달라도 한 번만 만든다", [g[0] for g in got] == [b"GEM", b"GEM"] and len(calls) == 1)
check("Gemini 음성은 오래 저장", "immutable" in got[0][1])
check("다른 음성은 그대로", "immutable" in get("/tts?t=Hello&v=Puck&s=0.9")[1])
before = s.cache_key("I had gyudon.", "Enceladus", 1.0, False)
s.has_food = lambda t: False
check("음식 발음 사전이 바뀌어도 Gemini 는 다시 만들지 않는다", s.cache_key("I had gyudon.", "Enceladus", 1.0, False) == before)
calls.clear()
s.gemini.fetch = lambda b, k: calls.append(b["generation_config"]["speech_config"][0]["voice"]) or {"steps": [{"type": "model_output", "content": [{"type": "audio", "data": "UklGRg=="}]}]}
for v in ("Sadaltager", "Algenib"):
    get(f"/tts?t=Hello&v={v}&s=0.9")
    get(f"/tts?t=Hello&v={v}&s=0.9")
check("새 두 목소리도 한 번씩만 만들고 저장한다", calls == ["Sadaltager", "Algenib"])
check("목소리마다 저장본이 다르다", len({s.cache_key("Hi.", v, 1.0, False) for v in s.GEMINI_VOICES}) == 4)
check("Enceladus 저장본 이름은 그대로", s.cache_key("Hi.", "Enceladus", 1.0, False) == __import__("hashlib").sha1(b"g1|Enceladus|1.0|Hi.").hexdigest())
def post(query, origin="https://jameskim01115-hub.github.io"):
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{query}", data=b"", method="POST",
                                 headers={"Origin": origin} if origin else {})
    try:
        return urllib.request.urlopen(req).status
    except urllib.error.HTTPError as e:
        return e.code

s.gemini.encode = lambda w: b"NEW"
check("앱에서 온 다시 만들기만 받는다", post("/regen?t=Hello&v=Algenib", origin=None) == 403
      and post("/regen?t=Hello&v=Algenib", origin="https://evil.example") == 403)
check("저장된 문장을 다시 만든다", post("/regen?t=Hello&v=Algenib") == 200 and get("/tts?t=Hello&v=Algenib")[0] == b"NEW")
check("저장본 없는 문장은 만들지 않는다", post("/regen?t=Never%20made&v=Algenib") == 404)
check("무료 음성은 대상이 아니다", post("/regen?t=Hello&v=Puck") == 400)
srv.shutdown()
print("fails:", fails)
raise SystemExit(1 if fails else 0)
