#!/usr/bin/env python3
"""TTS 릴레이 — english-tracker 전용. 엔진 2개(Supertonic 3 / Microsoft Neural).

왜 있는가: iOS Safari가 다운로드한 Apple 프리미엄 음성을 웹페이지에 노출하지 않아
아이폰에서는 기계음(Samantha)밖에 못 쓴다. 서버가 음성을 만들어 mp3로 내려주면
맥·아이폰·아이패드에서 같은 품질이 나온다.

GET /tts?t=<text>&v=<voice>&s=<speed>[&ssml=1]  -> audio/mpeg
GET /health                                     -> ok

음성 이름으로 엔진이 갈린다 — `Puck`·`Echo`는 Kokoro, 그 외는 Microsoft Neural(`NEURAL_VOICES`).
2026-08-15 블라인드 청취에서 Azure Emma가 유일하게 만점(★5)을 받아 추가했다.
Supertonic은 그대로 두고 폴백으로 남긴다 — 기존 카드·프리워밍 캐시가 전부 그쪽이다.

`ssml=1`이면 `t`를 Patrick의 리듬 표기(`**강세**`·`/`·`↘`)로 보고 SSML을 만든다.
없으면 예전처럼 평문 취급 — 기존 앱 호출은 한 글자도 안 바뀐다.

생성된 mp3는 디스크에 캐시된다. 표현 하나당 평생 한 번만 생성된다.
"""
import hashlib
import io
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import soundfile as sf

CACHE = os.environ.get("TTS_CACHE", "/cache")
PORT = int(os.environ.get("TTS_PORT", "8080"))

# Supertonic(F1~M5)은 2026-08-19에 제거했다. 남긴 이유가 「edge-tts 가 막혔을 때의 폴백」이었는데
# **Kokoro 가 그 역할을 대신한다** — 로컬 실행이라 Microsoft 쪽 사정과 무관하다.
# 옛 `srv:F2` 같은 선택값이 와도 조용히 DEFAULT_VOICE 로 떨어진다.
DEFAULT_VOICE = "Emma"
MAX_CHARS = 400

# ══════════════ Microsoft Neural 음성 ══════════════
# 전송 경로가 둘이고 **소리는 완전히 같다** — 같은 Azure 음성 모델이기 때문이다.
#
#   AZURE_SPEECH_KEY 있음 → Azure REST (공식, SSML 로 강세·끊어읽기 재현 가능)
#   없음                 → edge-tts   (키 불필요, 비공식, SSML 불가 — rate 만)
#
# Patrick은 카드 등록을 피하려고 edge-tts(A안)를 골랐다. 나중에 키만 넣으면
# 목소리 변화 없이 Azure 로 승격된다 — 그래서 음성 이름을 공유한다.
AZURE_KEY = os.environ.get("AZURE_SPEECH_KEY", "").strip()
AZURE_REGION = os.environ.get("AZURE_SPEECH_REGION", "southeastasia").strip()

# Patrick이 2026-08-15 블라인드 청취에서 직접 채점한 8개만 넣는다.
# Emma가 유일한 ★5. 나머지는 ★4대. 들어보지 않은 음성은 넣지 않는다.
NEURAL_VOICES = {
    "Emma":    "en-US-EmmaNeural",               # ★5 — 기본값
    "Ava":     "en-US-AvaNeural",
    "AvaM":    "en-US-AvaMultilingualNeural",
    "Jenny":   "en-US-JennyNeural",
    "Andrew":  "en-US-AndrewNeural",
    "AndrewM": "en-US-AndrewMultilingualNeural",
    "Brian":   "en-US-BrianNeural",
    "BrianM":  "en-US-BrianMultilingualNeural",
    # 2026-08-19 남성 비교에서 ★4 를 받아 목록에 올린 둘. 낭독체(`News,Novel`)라
    # 「책 읽는 느낌」 평이 붙었지만 Steffan 은 "가장 맘에 든다", Christopher 는
    # F0 가 Patrick 음역(105~112Hz) 한가운데다. 긴 설명문에는 이쪽이 맞을 수 있다.
    "Christopher": "en-US-ChristopherNeural",   # 106.7Hz ★4
    "Steffan":     "en-US-SteffanNeural",       # 117.6Hz ★4
    # Andrew과 같은 화자, 피치만 낮춘 버전 (2026-09-05, PuckLow와 같은 레시피).
    # Brian 대신 목록에 올린다. PITCH_SHIFT 에 등록해야 synth() 가 적용한다.
    "AndrewLow":   "en-US-AndrewNeural",
}

# ══════════════ 한국어 음성 (오디오북 「인출 훈련」 모드용) ══════════════
# 한국어 뜻을 먼저 들려주고 영어를 떠올리게 하는 모드에 쓴다. 기기 내장 한국어 음성은
# Patrick 이 **「너무 기계음이라 거슬린다」**고 해서 쓰지 않는다 (2026-09-19).
#
# **아직 고르지 않은 후보들이다.** 영어 쪽 규칙(「들어보지 않은 음성은 넣지 않는다」)은
# 그대로다 — 배포 후 Patrick 이 브라우저에서 네 개를 들어보고 하나를 고르면,
# 그 이름만 앱 상수(`KO_VOICE`)에 박고 나머지는 이 표에 남겨둔다(옛 선택값 보호).
#
#   https://tts.srv1722311.hstgr.cloud/tts?v=KoSunHi&t=오늘 안에 보내주실 수 있나요?
#
# ⚠️ 음성 이름은 Microsoft 카탈로그 기준이라 **배포 후 실제로 한 번씩 눌러볼 것.**
# 없는 이름이면 그 음성만 500 이 나고 나머지는 멀쩡하다. 목록 확인:
#   ssh hermes "docker exec english-tts python -c \"import asyncio, edge_tts; \
#   print([v['ShortName'] for v in asyncio.run(edge_tts.list_voices()) if v['Locale'] == 'ko-KR'])\""
KOREAN_VOICES = {
    "KoSunHi":  "ko-KR-SunHiNeural",              # 여성 · 표준 낭독체
    "KoJiMin":  "ko-KR-JiMinNeural",              # 여성 · 밝고 가벼움
    "KoHyunsu": "ko-KR-HyunsuMultilingualNeural", # 남성 · 최신 멀티링구얼
    "KoInJoon": "ko-KR-InJoonNeural",             # 남성 · 표준 낭독체
}
# 앱은 모든 재생에 속도 0.9 를 보낸다(영어 기준). 한국어에 그대로 쓰면 늘어져서
# **서버가 고정 속도로 덮어쓴다** — PuckSlow 와 같은 방식이라, 앱이 뭘 보내든
# 어느 화면에서 골라도 같은 속도로 나온다. 캐시 키도 하나로 고정된다.
KO_SPEED = 1.0

# 라우팅은 Neural 경로를 그대로 탄다(edge-tts / Azure 승격까지 동일).
NEURAL_VOICES.update(KOREAN_VOICES)

# ══════════════ Kokoro-82M (로컬 ONNX) ══════════════
# **남성 음성은 여기서 나온다.** 2026-08-19 Patrick 블라인드 청취 3라운드 결과:
# Edge 남성(Andrew·Brian)은 최고 ★4에 그쳤고 전부 「책 읽는 느낌」이었다.
# Kokoro 미국 남성 9명 전량 비교에서 am_puck 이 **문장·세션을 바꿔도 ★5를 유지**한 유일한 음성이고,
# am_echo 도 Patrick이 따로 「맘에 든다」고 지정했다. **들어보지 않은 음성은 넣지 않는다.**
#
# torch 가 아니라 **onnxruntime** 을 쓴다(`kokoro-onnx`) — Supertonic 이 이미 쓰는 런타임이라
# 이미지가 커지지 않는다. 모델 파일은 이미지에 넣지 않고 호스트에서 마운트한다(353MB).
KOKORO_DIR = os.environ.get("KOKORO_DIR", "/kokoro")
KOKORO_VOICES = {
    "Puck": "am_puck",    # 106Hz — 두 라운드 연속 ★5
    "Echo": "am_echo",    # 110Hz — Patrick 추가 지정. 2026-09-05 목록에서는 뺐다(PuckSlow로 대체)
                            # — 예전 `srv:Echo` 선택값이 와도 죽지 않게 매핑은 남겨둔다.
    # Puck과 같은 화자(am_puck), 속도만 고정으로 늦춘 버전. Kokoro API에 피치 조절이
    # 없어(Kokoro.create 시그니처 확인, 2026-09-05) 톤 자체는 못 낮추고 속도만 조절한다.
    # **클라이언트가 보낸 speed를 무시하고 서버가 강제로 0.85를 쓴다** — 어디서 골라도
    # (설정 기본 음성·발음 탭 등) 항상 같은 속도로 나오게 하려는 것.
    "PuckSlow": "am_puck",
    # Puck과 같은 화자, **피치만** rubberband로 낮춘 버전 (2026-09-05, Patrick 요청).
    # 속도는 클라이언트가 고른 값을 그대로 쓴다 — PuckSlow와 달리 강제하지 않는다.
    "PuckLow": "am_puck",
}
PUCK_SLOW_SPEED = 0.85
# 몇 세미톤 내릴지. 실제 청취 이력(2026-09-05):
#   -1, 포먼트 보존 O  → 톤은 맞는데 어색함
#   -1, 포먼트 보존 X  → 훨씬 자연스러움
#   -1.5, 포먼트 보존 X → 실제 앱(MP3)에서 에코처럼 울림 — 스펙트로그램에서도
#     중간 주파수 대역에 얼룩 확인(R2·R3 엔진 둘 다 같은 문제, 엔진 문제가 아니라
#     이미 합성된 음성을 다시 피치시프트할 때 생기는 부작용으로 보임)
#   -1, 포먼트 보존 X, 실제 MP3 파이프라인 → 얼룩 크게 줄고 에코 없음 → **최종 확정**
# 값을 바꾸면 cache_key() 가 이 값을 키에 넣으므로 이전 캐시와 자동으로 구분된다.
PUCK_LOW_SEMITONES = -1
_kokoro = None
_kokoro_lock = threading.Lock()


def kokoro_engine():
    """지연 로딩. 모델이 없거나 패키지가 깨져도 **다른 엔진은 계속 살아야 한다.**"""
    global _kokoro
    if _kokoro is None:
        with _kokoro_lock:
            if _kokoro is None:
                from kokoro_onnx import Kokoro   # 지연 임포트
                t0 = time.time()
                _kokoro = Kokoro(os.path.join(KOKORO_DIR, "kokoro-v1.0.onnx"),
                                 os.path.join(KOKORO_DIR, "voices-v1.0.bin"))
                print(f"kokoro 로딩 완료 ({time.time()-t0:.1f}s)", flush=True)
    return _kokoro


# Andrew과 같은 화자, 피치만 낮춘 버전. PuckLow와 같은 레시피(-1세미톤, R2, 포먼트 끔)
# — PuckLow 튜닝에서 검증된 값을 그대로 재사용한다.
ANDREW_LOW_SEMITONES = -1

# 피치를 낮추는 음성 → 몇 세미톤인지. cache_key() 가 이 값을 캐시 키에 넣어야
# 세미톤 값을 바꿨을 때 옛 캐시가 계속 나오는 걸 막는다. Kokoro·Neural 양쪽 다 쓴다.
PITCH_SHIFT = {"PuckLow": PUCK_LOW_SEMITONES, "AndrewLow": ANDREW_LOW_SEMITONES}


def pitch_shift_audio(audio, sr, semitones):
    """오디오 배열의 피치를 낮춘다(rubberband). PuckLow 튜닝(2026-09-05)에서 고른 설정:
    R2 엔진(기본) + **포먼트 보존 끔**. `-F`를 켜면 오히려 처리한 티가 나고 어색했다.
    R3(`-3`, 고품질·CPU 더 씀)도 시도했지만 R2보다 낫지 않았다 — 이미 합성된 음성이라
    실제 녹음과는 다른가보다. 세미톤을 과하게 주면(-1.5) 실제 MP3 경로에서 에코처럼
    울렸다(스펙트로그램 확인) — 처리 강도를 낮게(-1) 유지할 것.
    """
    import pyrubberband as pyrb   # 지연 임포트 — 없어도 다른 음성은 계속 살아야 한다
    return pyrb.pitch_shift(np.asarray(audio), sr, semitones, rbargs={})


def kokoro_synth(text, voice, speed):
    """Kokoro 로 mp3 바이트를 만든다. 24kHz float32 → mp3."""
    k = kokoro_engine()
    with _kokoro_lock:      # ONNX 세션 하나를 공유하므로 직렬화한다
        audio, sr = k.create(spell_acronyms(text), voice=KOKORO_VOICES[voice], speed=speed, lang="en-us")
    semitones = PITCH_SHIFT.get(voice)
    if semitones:
        audio = pitch_shift_audio(audio, sr, semitones)
    buf = io.BytesIO()
    sf.write(buf, np.asarray(audio), sr, format="MP3")
    return buf.getvalue()

# F0 무료 티어는 월 50만 자. 5만 자를 여유로 남긴다.
# 이 가드가 없으면 루프 버그 하나로 한 달치를 태우고 그 뒤 조용히 실패한다.
AZURE_MONTHLY_CHARS = 450_000
_usage_path = os.path.join(CACHE, "azure_usage.json")
_usage_lock = threading.Lock()

# 철자로 읽어야 하는 약어. 앱 index.html 의 SPELL_OUT 과 같은 목록이어야 한다.
SPELL_OUT = {"CUSA", "CRBC", "CRLC", "OR", "BIR", "VAT", "SSS", "AEP",
             "LOI", "NTE", "PO", "STF", "DPR", "BFP", "NTC", "FSIC", "AC", "TV", "PM"}

# ── Kokoro 는 대문자 약어를 철자로 읽지 않는다 (2026-10-23 Patrick: Puck 이 FSIC 를 단어로 읽는다) ──
# Microsoft Neural(Emma·Andrew 등)은 `FSIC` 를 알아서 철자로 읽지만 Kokoro(espeak 발음기)는
# 그냥 한 단어로 읽는다. 그래서 Kokoro 로 보낼 때만 `SPELL_OUT` 약어를 **글자 이름**으로 풀어 쓴다
# (`FSIC` → `eff ess eye see`). 글자 이름 단어로 쓰는 이유: `F S I C` 처럼 낱글자를 띄우면
# 발음기가 `A` 를 관사처럼 읽을 수 있어 결과가 불확실하지만, 이름 단어는 항상 같게 읽힌다.
# **캐시 키에도 반영한다**(`cache_key`) — 안 그러면 옛 단어 읽기 mp3 가 계속 나온다.
_LETTER_NAMES = {
    "A": "ay", "B": "bee", "C": "see", "D": "dee", "E": "ee", "F": "eff", "G": "gee", "H": "aitch",
    "I": "eye", "J": "jay", "K": "kay", "L": "el", "M": "em", "N": "en", "O": "oh", "P": "pee",
    "Q": "cue", "R": "ar", "S": "ess", "T": "tee", "U": "you", "V": "vee", "W": "double you",
    "X": "ex", "Y": "why", "Z": "zee",
}
_ACRONYM_RE = re.compile(r"\b(" + "|".join(sorted(SPELL_OUT, key=len, reverse=True)) + r")\b")


def spell_acronyms(text):
    """SPELL_OUT 약어를 글자 이름으로 푼다. 약어가 없으면 그대로(캐시 키도 안 바뀐다)."""
    return _ACRONYM_RE.sub(lambda m: " ".join(_LETTER_NAMES[c] for c in m.group(1)), text)


def has_acronym(text):
    return bool(_ACRONYM_RE.search(text))


from pronounce import has_food, respell_foods   # 외국어 음식 이름 → 영어식 철자 (2026-11-23)
import gemini_tts                                 # 유료 음성 Enceladus (2026-11-30)


# CORS — 앱 출처만 허용. curl 은 못 막지만 브라우저 오용은 막는다.
ALLOWED_ORIGINS = {
    "https://jameskim01115-hub.github.io",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
}

# 생성(캐시 미스)만 제한한다. 캐시 히트는 무제한 — CPU를 안 쓴다.
RATE_MAX = 80          # IP당 (Supertonic — VPS CPU를 쓰므로 낮게)
RATE_MAX_AZURE = 400   # IP당 (Azure — 네트워크 호출이라 CPU 부담 없음. 진짜 상한은 월 문자 수)
RATE_WINDOW = 3600     # 초

os.makedirs(CACHE, exist_ok=True)

# ══════════════ Gemini (유료) ══════════════
# 속도 설정이 없는 모델이라 앱이 보낸 속도는 무시하고 1.0 으로 고정한다(캐시 키도 하나).
GEMINI_VOICES = set(gemini_tts.VOICES)
GEMINI_SPEED = 1.0
# 키가 없거나 월 상한·오류일 때 대신 내는 무료 음성. 로컬 Kokoro 라 비용이 없다.
GEMINI_FALLBACK = "Puck"
gemini = gemini_tts.Gemini(
    CACHE, os.environ.get("GEMINI_TTS_KEY", "").strip(),
    gemini_tts.parse_cap(os.environ.get("GEMINI_TTS_MONTHLY_USD")))

_rate = {}                        # ip -> deque[timestamp]
_rate_lock = threading.Lock()

def clean(text):
    """앱이 보내는 리듬 마크업을 읽기용 평문으로 되돌린다.

    **대문자 강세도 반드시 여기서 벗긴다.** 안 그러면 TTS 가 약어로 보고 철자를 읽는다
    (`UNWIND` → 「유엔윈드」). 예전에는 앱이 `plain()` 으로 미리 소문자화해서 보냈지만,
    「발음」 탭이 SSML 을 쓰려고 **원문을 그대로** 보내기 시작하면서 이 처리가 비었다 —
    2026-08-15 에 `STAND` 가 대문자로 통과하는 걸 서버 로그에서 발견했다.

    이미 소문자화된 입력에는 아무 영향이 없어 기존 캐시 키도 그대로다(멱등).
    """
    t = unstress_caps(text)
    t = t.replace("**", "")
    # **화살표는 문장부호로 옮긴다** (2026-09-17). 예전에는 공백으로 지웠는데, 마침표 없이
    # `↘` 로만 끝나는 리듬맵(「발음」 탭에 리듬 표기를 그대로 붙여넣는 경우)은 문장 경계가
    # 사라져 한 호흡으로 죽 읽혔다. `build_ssml()` 은 이미 `↘`→마침표로 옮기고 있었는데
    # **평문 경로만 이 처리가 빠져 있었다.** 앱 `speechText()` 와 같은 규칙이다.
    # 화살표가 없으면 예전 그대로라 기존 캐시 키가 유지된다(멱등).
    if re.search(r"[→↘↓↗]", t):
        return _arrows_to_punct(t)[:MAX_CHARS]
    t = re.sub(r"[→↘↓↗]", " ", t)
    t = re.sub(r"\s+/\s+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:MAX_CHARS]


def _arrows_to_punct(t):
    """화살표를 문장부호로. 앱 `plainFromRhythm()` 과 **정규식 순서까지** 같아야 한다.

    `↘↗` 를 `↘` 보다 먼저 걸러야 한다 — 뒤에 두면 마침표가 박혀 문장이 두 동강 난다.
    """
    t = re.sub(r"\s*↘↗\s*", ", ", t)
    t = re.sub(r"\s*[↘↓]\s*", ". ", t)
    t = re.sub(r"\s*[→↗]\s*", " ", t)
    t = re.sub(r"\s+/\s+", " ", t)
    t = re.sub(r"\s+([,.])", r"\1", t)
    t = re.sub(r",(?:\s*,)+", ",", t)
    t = re.sub(r",\s*\.", ".", t)
    t = re.sub(r"\.\s*\.", ".", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"[.\s]*$", "", t)
    return re.sub(r"([^.?!])$", r"\1.", t)


def unstress_caps(text):
    """대문자 강세 표기를 소문자로 되돌린다. 앱 index.html 의 unstressCaps 와 같은 규칙.

    TTS 는 대문자 덩어리를 약어로 보고 철자를 읽는다 — `UNWIND` 가 「유엔윈드」로 나왔다.
    우리 표기에서 대문자는 피크 강세일 뿐이므로 벗겨야 한다. `SPELL_OUT` 만이 예외다.
    """
    def in_bold(m):
        pre, inner, post = m.group(1), m.group(2), m.group(3)
        if re.fullmatch(r"[A-Z][A-Z' ]*", inner) and not (not pre and not post and inner in SPELL_OUT):
            return f"{pre}**{inner.lower()}**{post}"
        return m.group(0)

    t = re.sub(r"(\w*)\*\*(.+?)\*\*(\w*)", in_bold, text)
    # 볼드 밖 대문자도 약어가 아니면 단어로 읽어야 한다 (AQUALINK 같은 회사명).
    return re.sub(r"[A-Za-z']*[A-Z]{2,}[A-Za-z']*",
                  lambda m: m.group(0) if m.group(0) in SPELL_OUT else m.group(0).lower(), t)


# 청크 자리표시자. 사용자 텍스트에 들어올 수 없고 XML 이스케이프가 만들어내지도 않는 문자.
BR = "\x00"


def _xml_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_ssml(marked, azure_voice, speed):
    """Patrick 의 리듬 표기를 SSML 로 옮긴다.

    `plain()` 이 강세·끊어읽기를 전부 지워서 TTS 가 밋밋하게 읽던 문제를 여기서 되돌린다 —
    화면에서 보는 리듬과 귀로 듣는 소리를 일치시키는 것이 이 함수의 존재 이유다.

    | 표기 | SSML |
    |---|---|
    | `**대문자**` (피크) | `<emphasis level="strong">` |
    | `**소문자**` (일반 강세) | `<emphasis level="moderate">` |
    | `/` (청크) | `<break time="180ms"/>` |
    | `↘` `↓` (하강) | 마침표 — 문장 경계가 살아야 억양이 내려간다 |
    | `↘↗` (하강+상승) | 쉼표 — 도입부 끝. 문장은 계속된다 |
    | `→` `↗` | 삭제 (억양 유지, 소리에는 영향 없음) |
    """
    peaks = []            # 원문의 볼드가 피크였는지 기억해 둔다 (소문자화 전에)
    for m in re.finditer(r"\*\*(.+?)\*\*", marked):
        peaks.append(bool(re.fullmatch(r"[A-Z][A-Z' ]*", m.group(1))))

    t = unstress_caps(marked.replace(BR, ""))
    # `↘↗` 는 「내렸다가 끝만 올림」 — 문장이 안 끝난 자리다. 쉼표로 옮긴다.
    # `↘` 규칙보다 먼저 걸러야 한다. 뒤에 두면 마침표가 박혀 문장이 두 동강 난다.
    t = re.sub(r"↘↗", ",", t)
    t = re.sub(r"[↘↓]", ".", t)
    t = re.sub(r"[→↗]", " ", t)
    # 청크 `/` 는 태그를 만들기 **전에** 자리표시자로 바꾼다.
    # 나중에 치환하면 `</emphasis>` 의 슬래시까지 먹어 XML 이 깨진다 (실제로 겪음).
    t = re.sub(r"\s*/\s*", BR, t)

    out, idx, pos = [], 0, 0
    for m in re.finditer(r"\*\*(.+?)\*\*", t):
        out.append(_xml_escape(t[pos:m.start()]))
        level = "strong" if (idx < len(peaks) and peaks[idx]) else "moderate"
        out.append(f'<emphasis level="{level}">{_xml_escape(m.group(1))}</emphasis>')
        idx, pos = idx + 1, m.end()
    out.append(_xml_escape(t[pos:]))

    body = "".join(out)
    # 짝이 안 맞는 `**` 는 남는다 — 자유 입력창에서 닫는 걸 잊으면 별표가 그대로 읽힌다.
    body = body.replace("**", "")
    body = re.sub(r"\.\s*\.", ".", body)          # ↘ 뒤에 마침표가 이미 있던 경우
    body = re.sub(r"[ \t]+", " ", body).strip()
    body = body.replace(BR, '<break time="180ms"/>')

    pct = int(round((speed - 1.0) * 100))
    return (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>"
            f"<voice name='{azure_voice}'>"
            f"<prosody rate='{pct:+d}%'>{body}</prosody></voice></speak>")


def azure_usage(add=0):
    """이번 달 사용 문자 수. add>0 이면 더하고 나서 반환한다."""
    month = time.strftime("%Y-%m")
    with _usage_lock:
        try:
            with open(_usage_path) as f:
                u = json.load(f)
        except Exception:
            u = {}
        if u.get("month") != month:
            u = {"month": month, "chars": 0}
        if add:
            u["chars"] = u.get("chars", 0) + add
            tmp = _usage_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(u, f)
            os.replace(tmp, _usage_path)
        return u.get("chars", 0)


def azure_synth(text, voice, speed, use_ssml):
    """Azure Neural 음성으로 mp3 바이트를 만든다. 캐시는 상위 synth() 가 담당한다."""
    if not AZURE_KEY:
        raise RuntimeError("AZURE_SPEECH_KEY not set")

    azure_voice = NEURAL_VOICES[voice]
    if use_ssml:
        payload = build_ssml(text, azure_voice, speed)
        billed = len(re.sub(r"<[^>]+>", "", payload))
    else:
        pct = int(round((speed - 1.0) * 100))
        payload = (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>"
                   f"<voice name='{azure_voice}'>"
                   f"<prosody rate='{pct:+d}%'>{_xml_escape(text)}</prosody></voice></speak>")
        billed = len(text)

    used = azure_usage()
    if used + billed > AZURE_MONTHLY_CHARS:
        raise RuntimeError(f"azure monthly quota guard: {used}/{AZURE_MONTHLY_CHARS}")

    req = urllib.request.Request(
        f"https://{AZURE_REGION}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=payload.encode("utf-8"),
        headers={
            "Ocp-Apim-Subscription-Key": AZURE_KEY,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
            "User-Agent": "english-tracker-tts",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read()
    azure_usage(add=billed)
    return data


def edge_synth(text, voice, speed):
    """edge-tts 로 mp3 바이트를 만든다 — Azure 키 없이 같은 Neural 음성을 받는다.

    Microsoft 가 Edge 브라우저가 만들지 않는 SSML 을 차단하므로 **커스텀 SSML 은 못 쓴다.**
    조절 가능한 건 rate·volume·pitch 뿐이라 강세·끊어읽기는 재현되지 않는다 —
    그게 필요해지면 AZURE_SPEECH_KEY 를 넣어 Azure 경로로 승격하면 된다(목소리는 동일).
    """
    import asyncio

    import edge_tts   # 지연 임포트 — 없어도 Kokoro 경로는 계속 살아야 한다

    pct = int(round((speed - 1.0) * 100))

    async def run():
        comm = edge_tts.Communicate(text, NEURAL_VOICES[voice], rate=f"{pct:+d}%")
        buf = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                buf += chunk["data"]
        return bytes(buf)

    # ThreadingHTTPServer 라 요청마다 스레드가 다르다 — 스레드별로 새 루프를 판다.
    data = asyncio.run(run())
    if not data:
        raise RuntimeError("edge-tts returned empty audio")
    return data


def neural_synth(text, voice, speed, use_ssml):
    """Microsoft Neural 음성. 키가 있으면 Azure 공식 경로, 없으면 edge-tts."""
    if AZURE_KEY:
        return azure_synth(text, voice, speed, use_ssml)
    return edge_synth(text, voice, speed)


def is_internal(ip):
    """VPS 내부(프리워밍·동기화 크론)는 제한하지 않는다."""
    return (ip.startswith("127.") or ip.startswith("10.") or ip.startswith("192.168.")
            or ip == "::1" or any(ip.startswith(f"172.{n}.") for n in range(16, 32)))


def rate_ok(ip, azure=False):
    if is_internal(ip):
        return True
    now = time.time()
    limit = RATE_MAX_AZURE if azure else RATE_MAX
    bucket = f"{ip}|azure" if azure else ip
    with _rate_lock:
        q = _rate.setdefault(bucket, deque())
        while q and now - q[0] > RATE_WINDOW:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def cache_key(text, voice, speed, use_ssml):
    """캐시 키. 음성 이름이 엔진을 구분하므로(F1..M5 vs Emma..) 엔진을 따로 넣지 않아도 안 겹친다.
    다만 같은 음성·같은 문장이라도 SSML 유무로 소리가 다르므로 그건 키에 넣는다.
    PITCH_SHIFT 세미톤 값도 넣는다 — 안 그러면 세미톤 값을 튜닝할 때마다
    옛 캐시가 계속 나와서 값을 바꾼 걸 못 알아챈다."""
    pitch = PITCH_SHIFT.get(voice)
    # Kokoro + 약어가 든 문장만 키를 바꾼다 — 약어 없는 문장의 기존 캐시는 그대로 쓴다.
    spell = "spell1|" if voice in KOKORO_VOICES and has_acronym(text) else ""
    # 음식 이름이 든 문장만 키를 바꾼다 — 옛 발음 mp3 가 계속 나오지 않게. 나머지 캐시는 그대로다.
    # Gemini 에는 원문을 보내므로 사전이 바뀌어도 다시 만들지 않는다(= 다시 과금하지 않는다).
    food = "food1|" if voice not in GEMINI_VOICES and has_food(text) else ""
    style = f"{gemini_tts.STYLE_REVS[voice]}|" if voice in GEMINI_VOICES else ""
    tag = f"{style}{voice}|{speed}|{f'pitch{pitch}|' if pitch else ''}{'ssml|' if use_ssml else ''}{spell}{food}{text}"
    return hashlib.sha1(tag.encode("utf-8")).hexdigest()


def synth(text, voice, speed, use_ssml=False):
    """mp3 바이트 반환. 캐시가 있으면 그대로 준다."""
    path = os.path.join(CACHE, f"{cache_key(text, voice, speed, use_ssml)}.mp3")
    if voice in GEMINI_VOICES:                  # 저장본 확인·중복 방지·상한은 안에서 한다
        return gemini.cached_or_generate(path, text, voice)

    if os.path.exists(path) and os.path.getsize(path) > 0:
        with open(path, "rb") as f:
            return f.read(), True

    if voice in NEURAL_VOICES or voice in KOKORO_VOICES:
        # Neural 은 네트워크 호출이라 락을 잡지 않는다. Kokoro 는 자기 락을 쓴다.
        spoken = respell_foods(text)   # 캐시 키는 원문 기준, 엔진에는 바꾼 철자를 보낸다
        if voice in KOKORO_VOICES:
            data = kokoro_synth(spoken, voice, speed)   # 피치 시프트가 필요하면 내부에서 처리
        else:
            data = neural_synth(spoken, voice, speed, use_ssml)
            semitones = PITCH_SHIFT.get(voice)
            if semitones:
                # edge-tts/Azure 는 원본 오디오 배열을 안 주고 mp3 바이트만 준다 —
                # 디코딩(soundfile이 libsndfile 1.1+ 로 mp3 읽기 지원) → 피치 시프트 →
                # 다시 mp3 인코딩. AndrewLow 용 (2026-09-05, PuckLow와 같은 레시피).
                audio, sr = sf.read(io.BytesIO(data), dtype="float32")
                audio = pitch_shift_audio(audio, sr, semitones)
                buf = io.BytesIO()
                sf.write(buf, np.asarray(audio), sr, format="MP3")
                data = buf.getvalue()
        tmp = f"{path}.{threading.get_ident()}.tmp"   # 동시 요청이 같은 임시 파일을 쓰지 않게
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        return data, False

    # 여기까지 왔으면 알 수 없는 음성이다. 요청 처리부가 미리 DEFAULT_VOICE 로 바꾸므로
    # 정상 경로에서는 도달하지 않는다.
    raise RuntimeError(f"unknown voice: {voice}")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "english-tts"

    def log_message(self, fmt, *args):
        print(f"{self.client_address[0]} {fmt % args}", flush=True)

    def _cors(self):
        origin = self.headers.get("Origin", "")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def _send(self, code, body, ctype="application/json; charset=utf-8", cache=False, no_store=False):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if cache:
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        elif no_store:
            self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        """/regen?t=<문장>&v=<유료 음성> — 저장본을 새로 만든다. 앱 출처만, 저장본이 있는 문장만, 하루 횟수 제한."""
        self.close_connection = True   # 본문을 읽지 않으므로 연결을 재사용하지 않는다
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        voice = q.get("v", [""])[0]
        text = clean(q.get("t", [""])[0])
        ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
        if u.path != "/regen":
            self._send(404, json.dumps({"error": "not found"}))
        elif self.headers.get("Origin", "") not in ALLOWED_ORIGINS:
            self._send(403, json.dumps({"error": "forbidden"}))
        elif voice not in GEMINI_VOICES or not text:
            self._send(400, json.dumps({"error": "bad request"}))
        elif not rate_ok(ip):
            self._send(429, json.dumps({"error": "rate limited"}))
        else:
            path = os.path.join(CACHE, f"{cache_key(text, voice, GEMINI_SPEED, False)}.mp3")
            try:
                left = gemini.regenerate(path, text, voice)
                print(f"REGEN {voice} left={left}", flush=True)
                self._send(200, json.dumps({"ok": True, "left": left}))
            except gemini_tts.Unavailable as e:
                print(f"REGEN failed {voice}: {e}", flush=True)
                self._send(404 if str(e) == "no cached audio" else 429, json.dumps({"error": str(e)}))

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)

        if u.path == "/health":
            n = len([f for f in os.listdir(CACHE) if f.endswith(".mp3")])
            self._send(200, json.dumps({
                "ok": True, "cached": n,
                "neural": {
                    "transport": "azure" if AZURE_KEY else "edge-tts",
                    "ssml": bool(AZURE_KEY),
                    "region": AZURE_REGION if AZURE_KEY else None,
                    "voices": sorted(NEURAL_VOICES),
                    "chars_this_month": azure_usage() if AZURE_KEY else None,
                    "monthly_cap": AZURE_MONTHLY_CHARS if AZURE_KEY else None,
                },
                "korean": sorted(KOREAN_VOICES),
                "gemini": gemini.status(),
                "kokoro": {
                    "voices": sorted(KOKORO_VOICES),
                    "loaded": _kokoro is not None,
                    "models": os.path.isfile(os.path.join(KOKORO_DIR, "kokoro-v1.0.onnx")),
                },
            }))
            return

        if u.path != "/tts":
            self._send(404, json.dumps({"error": "not found"}))
            return

        voice = q.get("v", [DEFAULT_VOICE])[0]
        is_neural = voice in NEURAL_VOICES
        is_kokoro = voice in KOKORO_VOICES
        is_gemini = voice in GEMINI_VOICES
        if not is_neural and not is_kokoro and not is_gemini:
            voice = DEFAULT_VOICE      # 옛 Supertonic 선택값(srv:F2 등)도 여기로 떨어진다
            is_neural = True

        # ssml=1 은 **Azure 키가 있을 때만** 켜진다.
        # Supertonic 은 SSML 을 못 읽고, edge-tts 는 커스텀 SSML 이 차단돼 있다.
        # 키 없이 켜면 `**`·`/` 가 그대로 소리로 읽힌다 — 「별표 별표 스탠드」.
        use_ssml = is_neural and bool(AZURE_KEY) and q.get("ssml", ["0"])[0] == "1"
        raw = q.get("t", [""])[0]
        # SSML 모드에서만 리듬 표기를 살린다. 그 외에는 전부 평문으로 벗긴다.
        text = raw[:MAX_CHARS].strip() if use_ssml else clean(raw)
        if not text:
            self._send(400, json.dumps({"error": "t (text) required"}))
            return

        try:
            speed = max(0.7, min(1.3, float(q.get("s", ["1.0"])[0])))
        except ValueError:
            speed = 1.0
        speed = round(speed, 2)
        # PuckSlow는 클라이언트가 뭘 보내든 무시하고 고정 속도를 쓴다 — 어느 화면에서
        # 골라도(설정 기본 음성·발음 탭 등) 항상 같은 속도로 나오게 하려는 것.
        if voice == "PuckSlow":
            speed = PUCK_SLOW_SPEED
        # 한국어는 앱이 보낸 영어용 속도(0.9)를 무시하고 고정값을 쓴다.
        if voice in KOREAN_VOICES:
            speed = KO_SPEED

        if is_gemini:
            speed = GEMINI_SPEED

        # 캐시에 이미 있으면 레이트 리밋을 적용하지 않는다
        cached = os.path.exists(os.path.join(CACHE, f"{cache_key(text, voice, speed, use_ssml)}.mp3"))
        ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
        # Azure 는 VPS CPU 를 안 쓰므로 생성 제한이 훨씬 느슨해도 된다.
        # 발음 탭은 자유 입력이라 요청이 전부 캐시 미스다 — 80/시간이면 몇 분 만에 막힌다.
        if not cached and not rate_ok(ip, azure=is_neural or is_gemini):
            self._send(429, json.dumps({"error": "rate limited"}))
            return

        try:
            t0 = time.time()
            substitute = False
            try:
                data, hit = synth(text, voice, speed, use_ssml)
            except gemini_tts.Unavailable as e:
                # 대신 낸 음성은 브라우저가 저장하면 안 된다 — 나중에 Gemini 로 만들 수 있어야 한다.
                print(f"GEMINI 대체({GEMINI_FALLBACK}): {e}", flush=True)
                substitute, voice = True, GEMINI_FALLBACK
                data, hit = synth(text, voice, speed, False)
            print(f"{'HIT ' if hit else 'GEN '} {voice}{'/ssml' if use_ssml else ''} "
                  f"{time.time()-t0:.2f}s {len(data)}B "
                  f"ip={ip}{'(internal)' if is_internal(ip) else ''} "
                  f"{text[:50]!r}", flush=True)
            self._send(200, data, "audio/mpeg", cache=not substitute, no_store=substitute)
        except Exception as e:
            print(f"ERROR: {voice} {e}", flush=True)
            self._send(500, json.dumps({"error": "synthesis failed"}))


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"listening on :{PORT}", flush=True)
    srv.serve_forever()
