"""카드 대표 문장의 Enceladus 음성을 하루 70개씩 만든다 (2026-11-30 Patrick 승인).

구글 제한이 하루 100건(Tier 1)이라 30건은 직접 듣는 몫으로 남긴다.
서버 cron 이 하루 한 번 컨테이너 안에서 돌린다. 이미 저장된 문장은 요청하지 않아 비용이 없고,
거절된 문장은 다음 날 다시 시도한다. 문장 목록은 /cache/prewarm/list.json (앱 speechText() 결과).
문장 내용은 로그에 남기지 않는다.
"""
import datetime
import fcntl
import hashlib
import json
import os
import time
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8080"
FOLDER = "/cache/prewarm"
PER_DAY = 70
MAX_STREAK = 3
GAP_SEC = 30          # 서버의 시간당 150문장 제한 안


def _mark(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def quota_day(now):
    """구글의 하루는 태평양 자정에 바뀐다(겨울 08:00 UTC)."""
    return (now - datetime.timedelta(hours=8)).strftime("%Y-%m-%d")


def run(items, is_ready, request, sleep, state, day, save):
    """state: {"day", "attempts", "fails": {문장 해시: 실패 횟수}}. 하루 시도는 PER_DAY 까지."""
    attempts = state.get("attempts", 0) if state.get("day") == day else 0
    fails = dict(state.get("fails", {}))
    # 실패한 적 있는 문장은 뒤로 — 앞에 쌓이면 연속 실패 규칙에 걸려 전체가 멈춘다.
    todo = sorted((t for t in items if not is_ready(t)), key=lambda t: fails.get(_mark(t), 0))
    made = streak = 0
    stopped = False
    for text in todo[:max(0, PER_DAY - attempts)]:
        attempts += 1
        save({"day": day, "attempts": attempts, "fails": dict(fails)})   # 요청 전에 센다
        if request(text):
            made, streak = made + 1, 0
        else:
            streak += 1
            fails[_mark(text)] = fails.get(_mark(text), 0) + 1
            save({"day": day, "attempts": attempts, "fails": dict(fails)})
            if streak >= MAX_STREAK:
                stopped = True
                break
        sleep(GAP_SEC)
    return {"made": made, "left": len(todo) - made, "stopped": stopped}


def _load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def _request(text):
    query = urllib.parse.urlencode({"t": text, "v": "Enceladus", "s": "0.9"},
                                   quote_via=urllib.parse.quote)
    try:
        with urllib.request.urlopen(f"{BASE}/tts?{query}", timeout=150) as res:
            res.read()
            return res.headers.get("Cache-Control") != "no-store"   # no-store = 무료 음성으로 대체됨
    except Exception as e:   # 응답이 중간에 끊겨도 다음 문장으로
        print(f"request failed: {type(e).__name__}", flush=True)
        return False


def main():
    import server   # 컨테이너 안에서만 — 캐시 키를 서버와 똑같이 만든다

    def is_ready(text):
        key = server.cache_key(server.clean(text), "Enceladus", server.GEMINI_SPEED, False)
        return os.path.exists(os.path.join(server.CACHE, f"{key}.mp3"))

    with open(os.path.join(FOLDER, "daily.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("already running", flush=True)
            return
        with open(os.path.join(FOLDER, "list.json")) as f:
            items = json.load(f)
        state_path = os.path.join(FOLDER, "daily.json")

        def save(state):
            with open(state_path + ".tmp", "w") as f:
                json.dump(state, f)
            os.replace(state_path + ".tmp", state_path)

        day = quota_day(datetime.datetime.now(datetime.timezone.utc))
        result = run(items, is_ready, _request, time.sleep, _load(state_path), day, save)
        spent = server.gemini.status()["spent_usd"]
        print(f"{time.strftime('%m-%d %H:%M')} UTC total={len(items)} made={result['made']} "
              f"left={result['left']} stopped={result['stopped']} spent=${spent}", flush=True)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, "/app")
    main()
