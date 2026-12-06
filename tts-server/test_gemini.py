"""gemini_tts.py 검증 — `python3 test_gemini.py`. 네트워크 호출 없음."""
import base64
import datetime
import json
import os
import tempfile
import threading
import urllib.error

import gemini_tts as g

NOW = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
WAV = b"RIFF" + b"\x00" * 40 + b"\x00" * 48000 * 4          # 4초 (24kHz 16비트)
REPLY = {"steps": [{"type": "model_output",
                    "content": [{"type": "audio", "data": base64.b64encode(WAV).decode()}]}]}
fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print("OK  " if ok else "FAIL", name)


def make(folder, fetch, cap=2.0, key="k", now=lambda: NOW):
    return g.Gemini(cache_dir=folder, key=key, cap_usd=cap, fetch=fetch,
                    encode=lambda wav: b"MP3" + wav[:4], now=now)


def raises(fn):
    try:
        fn()
    except g.Unavailable as e:
        return str(e)
    return None


with tempfile.TemporaryDirectory() as d:
    calls = []
    eng = make(d, lambda body, key: calls.append(body) or REPLY)
    path = os.path.join(d, "a.mp3")
    first = eng.cached_or_generate(path, "Hello there.")
    again = eng.cached_or_generate(path, "Hello there.")
    check("처음 한 번만 만들고 다시 누르면 저장본", first == (b"MP3RIFF", False) and again == (b"MP3RIFF", True) and len(calls) == 1)
    body = calls[0]
    check("모델·음성·말투 고정", body["model"] == "gemini-3.8-flash-lite-tts"
          and body["generation_config"]["speech_config"] == [{"voice": "Enceladus"}]
          and "low relaxed chest register" in json.dumps(body) and g.STYLE_REV == "g1")
    spent = eng.status()["spent_usd"]
    check("사용액은 음성 길이로 계산 (4초 = 100토큰 x $6/M)", 0.0006 <= spent < 0.0008)
    check("사용액은 파일에 남아 재시작 뒤에도 유지", make(d, None).status()["spent_usd"] == spent)

with tempfile.TemporaryDirectory() as d:
    calls = []
    eng = make(d, lambda b, k: calls.append(b) or REPLY, cap=0.0001)
    msg = raises(lambda: eng.cached_or_generate(os.path.join(d, "a.mp3"), "Hello there."))
    check("월 상한을 넘길 요청은 보내지 않는다", msg and "cap" in msg and not calls)

with tempfile.TemporaryDirectory() as d:
    open(os.path.join(d, "a.mp3"), "wb").write(b"OLD")
    eng = make(d, None, cap=0.0, key="")
    check("상한·키와 무관하게 저장본은 재생", eng.cached_or_generate(os.path.join(d, "a.mp3"), "x") == (b"OLD", True))
    check("키가 없으면 요청하지 않는다", raises(lambda: eng.cached_or_generate(os.path.join(d, "b.mp3"), "x")) is not None)

with tempfile.TemporaryDirectory() as d:
    calls = []

    def refuse(b, k):
        calls.append(1)
        raise urllib.error.HTTPError("u", 429, "limit", {}, None)

    eng = make(d, refuse)
    p = os.path.join(d, "a.mp3")
    raises(lambda: eng.cached_or_generate(p, "Hello."))
    raises(lambda: eng.cached_or_generate(p, "Hello."))
    check("실패한 문장은 잠시 다시 요청하지 않는다", len(calls) == 1)
    check("거절된 요청은 사용액에 안 넣는다", eng.status()["spent_usd"] == 0)
    check("실패하면 파일을 남기지 않는다", not os.path.exists(p))

with tempfile.TemporaryDirectory() as d:
    def timeout(b, k):
        raise TimeoutError("slow")

    eng = make(d, timeout)
    raises(lambda: eng.cached_or_generate(os.path.join(d, "a.mp3"), "Hello."))
    check("응답을 못 받은 요청은 청구됐을 수 있어 어림값을 남긴다", eng.status()["spent_usd"] > 0)

with tempfile.TemporaryDirectory() as d:
    calls, gate = [], threading.Event()

    def slow(b, k):
        calls.append(1)
        gate.wait(1)
        return REPLY

    eng = make(d, slow)
    p = os.path.join(d, "a.mp3")
    ts = [threading.Thread(target=eng.cached_or_generate, args=(p, "Hello.")) for _ in range(4)]
    [t.start() for t in ts]
    gate.set()
    [t.join() for t in ts]
    check("동시에 눌러도 한 번만 만든다", len(calls) == 1)

with tempfile.TemporaryDirectory() as d:
    clock = [NOW]
    eng = make(d, lambda b, k: REPLY, now=lambda: clock[0])
    eng.cached_or_generate(os.path.join(d, "a.mp3"), "Hello.")
    clock[0] = datetime.datetime(2027, 1, 2, tzinfo=datetime.timezone.utc)
    check("달이 바뀌면 사용액 초기화", eng.status()["spent_usd"] == 0)
    eng.cached_or_generate(os.path.join(d, "b.mp3"), "Hello.")
    check("2027년 단가는 두 배", 0.0012 <= eng.status()["spent_usd"] < 0.0016)

with tempfile.TemporaryDirectory() as d:
    open(os.path.join(d, "gemini_usage.json"), "w").write("broken")
    calls = []
    eng = make(d, lambda b, k: calls.append(1) or REPLY)
    check("사용액 파일이 깨지면 돈을 쓰지 않는다",
          raises(lambda: eng.cached_or_generate(os.path.join(d, "a.mp3"), "Hi.")) is not None and not calls)

with tempfile.TemporaryDirectory() as d:
    eng = make(d, lambda b, k: {"steps": [{"type": "model_output", "content": [{"type": "audio"}]}]})
    check("이상한 응답도 Unavailable 로 바뀐다",
          raises(lambda: eng.cached_or_generate(os.path.join(d, "a.mp3"), "Hi.")) is not None)

check("예약은 최악 길이로 잡는다 (400자 = 200초)", g.estimate_seconds("1" * 400) == 200 and g.estimate_seconds("Hi.") == 10)

with tempfile.TemporaryDirectory() as d:
    calls, clock = [], [NOW]

    def billed_fail(b, k):
        calls.append(1)
        raise TimeoutError("slow")

    p = os.path.join(d, "a.mp3")
    for hour in range(4):
        clock[0] = NOW + datetime.timedelta(hours=hour)
        raises(lambda: make(d, billed_fail, now=lambda: clock[0]).cached_or_generate(p, "Hello."))
    check("청구됐을 수 있는 실패는 재시작해도 두 번까지만", len(calls) == 2)

with tempfile.TemporaryDirectory() as d:
    calls = []
    eng = make(d, lambda b, k: calls.append(1) or REPLY, cap=100)
    for i in range(g.MAX_PER_HOUR + 5):
        raises(lambda i=i: eng.cached_or_generate(os.path.join(d, f"{i}.mp3"), "Hi."))
    check("전체 생성 횟수는 시간당 제한", len(calls) == g.MAX_PER_HOUR)

check("상한 값이 이상하면 기본값", [g.parse_cap(v) for v in ("", "abc", "$2", "nan", "inf", "-1", "3")] == [5, 5, 5, 5, 5, 5, 3]
      and g.parse_cap("0") == 0)

with tempfile.TemporaryDirectory() as d:
    eng = make(d, lambda b, k: REPLY)
    real = eng._add_spent

    def broken_settle(usd, limit=None):
        if limit is None:
            raise g.Unavailable("disk")
        real(usd, limit)

    eng._add_spent = broken_settle
    got = eng.cached_or_generate(os.path.join(d, "a.mp3"), "Hi.")
    check("정산 기록에 실패해도 받은 음성은 저장한다", got[0].startswith(b"MP3") and os.path.exists(os.path.join(d, "a.mp3")))

body = g.request_body("Hi.", "Sadaltager")
check("Sadaltager 는 낮은 톤 지시", body["generation_config"]["speech_config"] == [{"voice": "Sadaltager"}]
      and "low relaxed chest register" in json.dumps(body))
body = g.request_body("Hi.", "Algenib")
check("Algenib 은 담백한 일상 대화 지시", "relaxed, not reading aloud, not acting" in json.dumps(body)
      and "lively" not in json.dumps(body) and "chest register" not in json.dumps(body))
check("말투 판은 목소리마다 — Algenib 만 새로", g.STYLE_REVS == {"Enceladus": "g1", "Sadaltager": "g1", "Algenib": "a4", "Erinome": "q1"})
check("답변 음성 셋과 질문 음성 하나", set(g.VOICES) == {"Enceladus", "Sadaltager", "Algenib", "Erinome"})
check("질문 음성은 여자 대화톤", "American woman" in g.VOICES["Erinome"])
check("기본 상한은 5달러", g.DEFAULT_CAP_USD == 5 and g.parse_cap("") == 5)
with tempfile.TemporaryDirectory() as d:
    sent = []
    eng = make(d, lambda b, k: sent.append(b["generation_config"]["speech_config"][0]["voice"]) or REPLY)
    eng.cached_or_generate(os.path.join(d, "a.mp3"), "Hi.", "Algenib")
    check("고른 목소리로 만든다", sent == ["Algenib"])

with tempfile.TemporaryDirectory() as d:
    replies = [REPLY]
    calls = []
    eng = make(d, lambda b, k: calls.append(1) or replies[0])
    p = os.path.join(d, "a.mp3")
    open(p, "wb").write(b"OLD")
    left = eng.regenerate(p, "Hi.", "Algenib")
    check("다시 만들면 새 음성으로 바꾸고 이전 것은 남긴다",
          open(p, "rb").read() == b"MP3RIFF" and open(p + ".prev", "rb").read() == b"OLD" and left == g.REGEN_PER_DAY - 1)
    check("저장본이 없으면 다시 만들지 않는다", raises(lambda: eng.regenerate(os.path.join(d, "no.mp3"), "Hi.", "Algenib")) == "no cached audio"
          and len(calls) == 1)
    for _ in range(g.REGEN_PER_DAY + 3):
        raises(lambda: eng.regenerate(p, "Hi.", "Algenib"))
    check("하루 횟수를 넘기지 않는다", len(calls) == g.REGEN_PER_DAY and "limit" in raises(lambda: eng.regenerate(p, "Hi.", "Algenib")))
    check("횟수는 재시작 뒤에도 유지", "limit" in raises(lambda: make(d, None).regenerate(p, "Hi.", "Algenib")))

with tempfile.TemporaryDirectory() as d:
    eng = make(d, lambda b, k: REPLY)
    p = os.path.join(d, "a.mp3")
    open(p, "wb").write(b"FIRST")
    eng.regenerate(p, "Hi.", "Algenib")
    eng.regenerate(p, "Hi.", "Algenib")
    check("몇 번을 다시 만들어도 처음 녹음은 남는다", open(p + ".orig", "rb").read() == b"FIRST")

with tempfile.TemporaryDirectory() as d:
    def refuse(b, k):
        raise urllib.error.HTTPError("u", 429, "limit", {}, None)

    eng = make(d, refuse)
    p = os.path.join(d, "a.mp3")
    open(p, "wb").write(b"OLD")
    open(p + ".prev", "wb").write(b"ORIGINAL")
    raises(lambda: eng.regenerate(p, "Hi.", "Algenib"))
    check("실패하면 이전 백업도 건드리지 않는다", open(p + ".prev", "rb").read() == b"ORIGINAL")
    check("거절되면 기존 음성은 그대로, 횟수도 돌려준다", open(p, "rb").read() == b"OLD" and eng.regen_left() == g.REGEN_PER_DAY)

print("fails:", fails)
raise SystemExit(1 if fails else 0)
