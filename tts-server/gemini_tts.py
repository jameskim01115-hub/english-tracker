"""Gemini 3.8 Flash-Lite TTS — Enceladus (2026-11-30 Patrick 선택). **유료**.

지키는 것:
  - 문장마다 한 번만 만들어 저장한다. 저장본 재생은 요청도 비용도 없다.
  - 월 사용액이 상한(`GEMINI_TTS_MONTHLY_USD`, 기본 $5)을 넘길 요청은 보내지 않는다.
  - 같은 문장을 동시에 눌러도 한 번, 실패한 문장은 `RETRY_AFTER` 동안 다시 보내지 않는다.
  - 키(`GEMINI_TTS_KEY`)는 로그에 남기지 않는다.

못 만들면 `Unavailable` 을 던진다 — 서버가 무료 음성으로 대신하고 그 응답은 저장하지 않는다.
"""
import base64
import datetime
import io
import json
import math
import os
import threading
import urllib.error
import urllib.request
from collections import deque

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODEL = "gemini-3.8-flash-lite-tts"
VOICE = "Enceladus"
# 2026-11-30 Patrick: 낮은 톤(g1)으로 확정. 동료 대화 말투(g2)를 잠깐 썼다가 되돌렸다.
STYLE = ("adult American man with a deep voice, natural everyday conversation, "
         "stays in a low relaxed chest register the whole time, even calm intonation "
         "without rising pitch, natural connected speech, normal speed, not reading aloud")
# 말투 지시를 바꾸면 이 값을 올린다 — 캐시 키에 들어가 새로 만들어진다(= 다시 과금).
STYLE_REV = "g1"
# 2026-12-05 Patrick 추가: Sadaltager 는 같은 낮은 톤, Algenib 은 담백한 일상 대화(샘플 R3).
# 처음의 "lively and expressive" 는 연기하는 것처럼 들려 뺐다 — 지시를 적게 줄수록 편안했다.
# 2026-12-06 Patrick: 긴 문장이 너무 빠르다 → 속도를 낮추고 문장 끝 1초·쉼표 0.5초 쉬게 지시(a4). a3=약한 지시(쉼 0.4~0.5초). 되돌리려면 a3/a2 로.
CHAT_STYLE = ("adult American man, natural everyday conversation, relaxed, not reading aloud, not acting, "
              "slow unhurried pace, leave a full one second of silence after every sentence, "
              "and a half second pause at every comma")
# 질문 전용 (2026-12-05): 묻는 목소리와 대답하는 목소리가 같으면 혼자 묻고 답하는 느낌이라 여자 음성으로 고정.
QUESTION_STYLE = "adult American woman, natural everyday conversation, relaxed, not reading aloud, not acting"
VOICES = {VOICE: STYLE, "Sadaltager": STYLE, "Algenib": CHAT_STYLE, "Erinome": QUESTION_STYLE}
# 말투를 바꾼 목소리의 판만 올린다 — 다른 목소리의 저장본은 그대로 쓴다(= 다시 과금하지 않는다).
STYLE_REVS = {VOICE: STYLE_REV, "Sadaltager": STYLE_REV, "Algenib": "a4", "Erinome": "q1"}

DEFAULT_CAP_USD = 5.0
RETRY_AFTER = datetime.timedelta(minutes=10)
TIMEOUT = 60
# 익명 접속이 상한을 한꺼번에 태우지 못하게 — 접속 주소와 무관한 전체 제한.
MAX_PER_HOUR = 150
MAX_PARALLEL = 2
REGEN_PER_DAY = 10                 # 앱의 「다시 만들기」 하루 횟수 (로그인이 없어 전체 합산)
MAX_BILLED_FAILS = 2               # 청구됐을 수 있는 실패가 이만큼이면 그 문장은 다시 보내지 않는다
# 음성 1초 = 25토큰. 100만 토큰당 (입력, 출력) 달러. 2027-01-01 부터 두 배.
TOKENS_PER_SEC = 25
PRICE_2026 = (0.50, 6.00)
PRICE_2027 = (1.00, 12.00)
WAV_BYTES_PER_SEC = 48000          # 24kHz · 16비트 · 모노
WAV_HEADER = 44


class Unavailable(RuntimeError):
    """지금은 Gemini 로 만들 수 없다."""


def request_body(text, voice=VOICE):
    return {
        "model": MODEL,
        "input": [{"type": "user_input", "content": [{
            "type": "text", "text": text,
            "annotations": [{"type": "speech_metadata", "style": VOICES[voice]}],
        }]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }


def http_fetch(body, key):
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        return json.load(res)


def mp3_encode(wav):
    import soundfile as sf   # 지연 임포트 — 시험 환경에는 없다

    audio, rate = sf.read(io.BytesIO(wav), dtype="float32")
    buf = io.BytesIO()
    sf.write(buf, audio, rate, format="MP3")
    return buf.getvalue()


def audio_of(reply):
    parts = [c["data"]
             for s in reply.get("steps", []) if s.get("type") == "model_output"
             for c in s.get("content", []) if c.get("type") == "audio"]
    if not parts:
        raise ValueError("no audio in reply")
    return base64.b64decode(parts[-1])


def cost_usd(text, seconds, when):
    price_in, price_out = PRICE_2027 if when.year >= 2027 else PRICE_2026
    tokens_in = (len(text) + len(STYLE)) / 3          # 넉넉한 어림
    return (tokens_in * price_in + seconds * TOKENS_PER_SEC * price_out) / 1_000_000


def estimate_seconds(text):
    # 보통 1초에 14자 안팎이다. 숫자 나열처럼 길게 읽히는 최악의 경우로 예약해 상한을 넘기지 않는다.
    return max(10.0, len(text) * 0.5)


def parse_cap(value):
    """월 상한 설정값. 이상하면 기본값(상한이 풀리거나 서버가 죽지 않게)."""
    try:
        cap = float(value)
    except (TypeError, ValueError):
        return DEFAULT_CAP_USD
    return cap if math.isfinite(cap) and cap >= 0 else DEFAULT_CAP_USD


def _billed_fails(path):
    try:
        with open(path + ".fail") as f:
            return int(f.read() or 0)
    except FileNotFoundError:
        return 0
    except (OSError, ValueError):
        return MAX_BILLED_FAILS


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


class Gemini:
    def __init__(self, cache_dir, key, cap_usd=DEFAULT_CAP_USD,
                 fetch=http_fetch, encode=mp3_encode, now=_utc_now):
        self.key, self.cap, self.fetch, self.encode, self.now = key, cap_usd, fetch, encode, now
        self.usage_path = os.path.join(cache_dir, "gemini_usage.json")
        self._usage_lock = threading.Lock()
        self._locks_lock = threading.Lock()
        self._locks = {}
        self._failed = {}
        self._recent = deque()
        self._slots = threading.Semaphore(MAX_PARALLEL)

    # ── 사용액 ──
    def _read_spent(self):
        month = self.now().strftime("%Y-%m")
        try:
            with open(self.usage_path) as f:
                data = json.load(f)
            return float(data["usd"]) if data["month"] == month else 0.0
        except FileNotFoundError:
            return 0.0
        except (OSError, ValueError, KeyError, TypeError) as e:
            # 기록을 못 읽으면 얼마를 썼는지 모른다 — 돈을 쓰지 않는다.
            raise Unavailable(f"usage file unreadable: {e}") from e

    def _add_spent(self, usd, limit=None):
        """사용액에 더한다. limit 이 있으면 넘기는 경우 거절한다."""
        with self._usage_lock:
            total = max(0.0, self._read_spent() + usd)
            if limit is not None and total > limit:
                raise Unavailable(f"monthly cap ${limit} reached")
            tmp = self.usage_path + ".tmp"
            try:
                with open(tmp, "w") as f:
                    json.dump({"month": self.now().strftime("%Y-%m"), "usd": total}, f)
                os.replace(tmp, self.usage_path)
            except OSError as e:
                raise Unavailable(f"usage file not writable: {e}") from e

    def status(self):
        try:
            spent = round(self._read_spent(), 6)
        except Unavailable:
            spent = None
        return {"configured": bool(self.key), "model": MODEL, "voices": sorted(VOICES),
                "spent_usd": spent, "monthly_cap_usd": self.cap}

    # ── 다시 만들기 (이상하게 발음된 저장본 교체) ──
    def _regen_day(self):
        return (self.now() - datetime.timedelta(hours=8)).strftime("%Y-%m-%d")

    def _regen_used(self):
        try:
            with open(os.path.join(os.path.dirname(self.usage_path), "regen.json")) as f:
                data = json.load(f)
            return int(data["count"]) if data["day"] == self._regen_day() else 0
        except FileNotFoundError:
            return 0
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise Unavailable(f"regen limit file unreadable: {e}") from e

    def _regen_add(self, step):
        with self._usage_lock:
            used = max(0, self._regen_used() + step)
            if step > 0 and used > REGEN_PER_DAY:
                raise Unavailable("regen daily limit")
            target = os.path.join(os.path.dirname(self.usage_path), "regen.json")
            with open(target + ".tmp", "w") as f:
                json.dump({"day": self._regen_day(), "count": used}, f)
            os.replace(target + ".tmp", target)

    def regen_left(self):
        return max(0, REGEN_PER_DAY - self._regen_used())

    def regenerate(self, path, text, voice=VOICE):
        """저장본을 새 녹음으로 바꾼다. 이전 것은 `.prev` 로 남긴다. 남은 횟수를 돌려준다."""
        if not self.key:
            raise Unavailable("GEMINI_TTS_KEY not set")
        with self._locks_lock:
            lock = self._locks.setdefault(path, threading.Lock())
        with lock:
            if not os.path.exists(path):
                raise Unavailable("no cached audio")
            self._regen_add(1)
            try:
                with open(path, "rb") as f:
                    old = f.read()
                with self._slots:
                    self._request(path, text, voice)     # 성공해야만 저장본이 바뀐다
                with open(path + ".prev", "wb") as f:    # 백업은 바뀐 뒤에 — 실패가 백업을 덮지 않게
                    f.write(old)
                if not os.path.exists(path + ".orig"):   # 처음 녹음은 한 번만 보관 — 반복 호출이 없애지 못하게
                    with open(path + ".orig", "wb") as f:
                        f.write(old)
            except OSError as e:
                raise Unavailable(f"file error: {type(e).__name__}") from e
            except Unavailable as e:
                if str(e).startswith("HTTP") or "cap" in str(e) or "hourly" in str(e):
                    self._regen_add(-1)                  # 과금 안 된 거절은 횟수에서 뺀다
                raise
            return self.regen_left()

    # ── 생성 ──
    def cached_or_generate(self, path, text, voice=VOICE):
        """(mp3 바이트, 저장본 여부)."""
        with self._locks_lock:
            lock = self._locks.setdefault(path, threading.Lock())
        with lock:
            if os.path.exists(path) and os.path.getsize(path) > 0:
                with open(path, "rb") as f:
                    return f.read(), True
            return self._generate(path, text, voice), False

    def _generate(self, path, text, voice):
        if not self.key:
            raise Unavailable("GEMINI_TTS_KEY not set")
        failed = self._failed.get(path)
        if failed and self.now() - failed < RETRY_AFTER:
            raise Unavailable("recently failed")
        if _billed_fails(path) >= MAX_BILLED_FAILS:
            raise Unavailable("failed too often")
        with self._slots:
            return self._request(path, text, voice)

    def _check_rate(self):
        with self._locks_lock:
            hour_ago = self.now() - datetime.timedelta(hours=1)
            while self._recent and self._recent[0] <= hour_ago:
                self._recent.popleft()
            if len(self._recent) >= MAX_PER_HOUR:
                raise Unavailable("hourly limit reached")
            self._recent.append(self.now())

    def _mark_billed_fail(self, path):
        self._failed[path] = self.now()
        try:
            count = _billed_fails(path) + 1
            with open(path + ".fail", "w") as f:
                f.write(str(count))
        except OSError as e:
            print(f"GEMINI fail marker not written: {e}", flush=True)

    def _request(self, path, text, voice):
        self._check_rate()
        reserved = cost_usd(text, estimate_seconds(text), self.now())
        self._add_spent(reserved, limit=self.cap)
        try:
            wav = audio_of(self.fetch(request_body(text, voice), self.key))
        except urllib.error.HTTPError as e:
            self._add_spent(-reserved)                 # 거절된 요청은 청구되지 않는다
            self._failed[path] = self.now()
            raise Unavailable(f"HTTP {e.code}") from e
        except Exception as e:                         # 응답을 못 받음 — 청구됐을 수 있어 어림값 유지
            self._mark_billed_fail(path)
            raise Unavailable(type(e).__name__) from e
        seconds = max(0, len(wav) - WAV_HEADER) / WAV_BYTES_PER_SEC
        try:
            self._add_spent(cost_usd(text, seconds, self.now()) - reserved)
        except Unavailable as e:                       # 예약액(더 큼)이 남는다 — 음성은 살린다
            print(f"GEMINI usage not settled: {e}", flush=True)
        try:
            data = self.encode(wav)
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        except Exception as e:                         # 변환·저장 실패 — 반복 과금을 막는다
            self._mark_billed_fail(path)
            raise Unavailable(f"save failed: {type(e).__name__}") from e
        self._failed.pop(path, None)
        return data
