"""prewarm_gemini.py 검증 — `python3 test_prewarm_gemini.py`. 네트워크 호출 없음."""
import prewarm_gemini as p

fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print("OK  " if ok else "FAIL", name)


def go(items, ready=(), results=None, state=None):
    asked, waits, saved = [], [], []
    state = {} if state is None else state

    def request(text):
        asked.append(text)
        return results.pop(0) if results else True

    out = p.run(items, lambda t: t in ready, request, waits.append, state, "d1",
                lambda s: saved.append(s))
    go.state = saved[-1] if saved else state
    return out, asked, waits


items = [str(i) for i in range(200)]
out, asked, waits = go(items)
check("하루 70개에서 멈춘다 (직접 듣는 몫 30개를 남긴다)", len(asked) == 70 and out["made"] == 70 and out["left"] == 130)
check("요청 사이에 쉰다", len(waits) == 70 and min(waits) >= 25)
out, asked, _ = go(items, ready=set(items[:195]))
check("준비된 문장은 요청하지 않는다", asked == items[195:] and out["left"] == 0)
out, asked, _ = go(items, results=[True, False, False, False, True])
check("연속 3번 거절되면 오늘은 그만한다", len(asked) == 4 and out["stopped"])
out, asked, _ = go(items, results=[False] * 2 + [True] * 100)
check("실패도 하루 횟수에 넣는다", len(asked) == 70 and out["made"] == 68)
out, asked, _ = go(["a"], ready={"a"})
check("남은 것이 없으면 아무것도 하지 않는다", not asked and out["left"] == 0)

out, asked, _ = go(items)
first = go.state
out, again, _ = go(items, ready=set(asked), state=first)
check("같은 날 다시 돌려도 70개를 넘기지 않는다", not again and out["made"] == 0)
out, asked2, _ = go(items, state={**first, "day": "d0"})
check("날짜가 바뀌면 다시 70개", len(asked2) == 70)
out, asked, _ = go(items, results=[False, False, False])
blocked = go.state
out, later, _ = go(items, state={**blocked, "day": "d0"})
check("계속 실패하는 문장은 뒤로 보내 전체가 멈추지 않는다", later[:2] == ["3", "4"] and "0" not in later and out["made"] == 70)
check("상태에는 문장 대신 해시만 남긴다", all(len(k) == 40 for k in blocked["fails"]))

def boom(t):
    raise RuntimeError("x")

recorded = []
try:
    p.run(["a"], lambda t: False, boom, lambda s: None, {}, "d1", recorded.append)
except RuntimeError:
    pass
check("요청 전에 횟수를 기록한다", recorded and recorded[0]["attempts"] == 1)

print("fails:", fails)
raise SystemExit(1 if fails else 0)
