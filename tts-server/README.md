# TTS 릴레이 (Supertonic 3 + Microsoft Neural)

앱의 🔊가 쓰는 음성 서버. Hostinger VPS(`ssh hermes`)에서 Docker로 돈다.

## 엔진 2개 — 음성 이름으로 갈린다

| 음성 이름 | 엔진 | 쓰는 곳 |
|---|---|---|
| `F1`~`F5`, `M1`~`M5` | Supertonic 3 (로컬 ONNX) | 기존 카드 재생·프리워밍 캐시 |
| `Emma` `Ava` `AvaM` `Jenny` `Andrew` `AndrewM` `Brian` `BrianM` | Microsoft Neural | 「발음」 탭 |

Microsoft Neural 은 **전송 경로가 둘이고 소리는 완전히 같다.**

- `AZURE_SPEECH_KEY` **없음** → `edge-tts` (현재 상태). 키·카드 불필요. 비공식 경로.
  **커스텀 SSML 불가** — Microsoft 가 Edge 가 만들지 않는 SSML 을 차단한다. rate 만 조절된다.
- `AZURE_SPEECH_KEY` **있음** → Azure REST 공식. `ssml=1` 로 강세·끊어읽기 재현이 켜진다
  (`build_ssml()`). 월 45만 자에서 자동 차단(F0 무료 한도 50만 대비 여유).

승격하려면 키만 넣으면 된다 — 음성 이름이 같아서 **소리 변화 없이** 넘어간다.

```bash
ssh hermes "cd /root/tts/app && printf 'AZURE_SPEECH_KEY=...\nAZURE_SPEECH_REGION=southeastasia\n' >> .env && docker compose up -d"
```

### ⚠️ edge-tts 버전을 낮게 고정하지 말 것

요청에 실리는 `Sec-MS-GEC-Version`(Edge 버전 문자열)이 낡으면 Microsoft 가 **403** 을 준다.
2026-08-15 에 `edge-tts==7.0.2` 로 박았다가 Neural 음성 8개가 전부 죽었다 —
Supertonic 은 멀쩡해서 부분 장애로 보였다. `>=7.2.8` 로 하한만 두고 최신을 받는다.
**갑자기 403 이 나면 시계·IP 를 의심하기 전에 이 버전부터 올려볼 것** (그때 시계는 1초 오차였다).

### Patrick 이 고른 음성 (2026-08-15 블라인드 청취)

24개 음성을 가려놓고 채점한 결과 **Emma 가 유일한 ★5**. Kokoro af_aoede ★4, Supertonic F4 ★4.
자료: `03_output/tts-비교-20260814/`. **들어보지 않은 음성을 목록에 추가하지 말 것.**

## 왜 있나

iOS Safari는 **다운로드한 Apple 프리미엄 음성을 웹페이지에 제공하지 않는다.** 아이폰·아이패드에서는
Samantha 같은 구형 compact 음성밖에 못 써서 기계음이 났다. 서버가 mp3를 만들어 내려주면
맥·아이폰·아이패드에서 같은 품질이 나온다.

맥에서는 Ava(프리미엄)를 쓸 수 있지만, 기기마다 소리가 달라지는 것보다 하나로 통일하는 편이 낫다.
앱 기본값이 서버 음성이고, 설정에서 기기 음성으로 바꿀 수 있다.

## 한국어 음성 — 아직 고르는 중 (2026-09-19)

오디오북 「인출 훈련」 모드(한국어 뜻 → 영어)용. 기기 내장 한국어 음성은 Patrick 이
**「너무 기계음이라 거슬린다」**고 해서 서버에서 낸다.

후보 4개를 등록해 뒀다. **아직 채택된 것은 없다** — 배포 후 브라우저에서 하나씩 들어보고
고르면 그 이름을 앱 상수에 박는다. 나머지는 표에 남겨 둔다(옛 선택값 보호).

| 이름 | 음성 | 성격 |
|---|---|---|
| `KoSunHi` | ko-KR-SunHiNeural | 여성 · 표준 낭독체 |
| `KoJiMin` | ko-KR-JiMinNeural | 여성 · 밝고 가벼움 |
| `KoHyunsu` | ko-KR-HyunsuMultilingualNeural | 남성 · 최신 멀티링구얼 |
| `KoInJoon` | ko-KR-InJoonNeural | 남성 · 표준 낭독체 |

듣는 법 — 주소창에 붙여넣으면 바로 재생된다(`v=` 만 바꿔가며 비교):

```
https://tts.srv1722311.hstgr.cloud/tts?v=KoSunHi&t=오늘 안에 보내주실 수 있나요?
```

- **속도는 서버가 `KO_SPEED`(1.0)로 고정한다.** 앱은 모든 재생에 영어 기준 0.9 를 보내는데
  한국어에 그대로 쓰면 늘어진다. PuckSlow 와 같은 방식이라 어느 화면에서 골라도 같게 나온다.
- 음성 이름은 Microsoft 카탈로그 기준이라 **없는 이름이면 그 음성만 500** 이 난다
  (나머지는 멀쩡). 실제 목록은 `/health` 의 `korean` 과 server.py 주석의 확인 명령 참조.

## 주소

```
https://tts.srv1722311.hstgr.cloud/tts?t=<텍스트>&v=<F1..M5>&s=<속도>
https://tts.srv1722311.hstgr.cloud/health
```

Traefik + Let's Encrypt가 인증서를 자동 발급한다. `*.srv1722311.hstgr.cloud`는 Hostinger가
와일드카드로 주는 도메인이라 따로 살 필요가 없다.

## 앱과 반드시 맞춰야 하는 값

`index.html`의 `TTS_SPEED`, 기본 음성(`DEFAULT_SRV_VOICE`)과
`hermes-sync.py`의 `TTS_VOICES`/`TTS_SPEED`가 **같아야 한다.** 다르면 캐시 키가 어긋나
미리 만들어둔 음성을 못 쓰고 매번 새로 생성한다.

현재: 기본 음성 `F2`, 미리 생성 `F2`+`M1`, 속도 **`0.9`**.
속도는 1.05(Supertonic 기본) → 1.0 → 0.9로 두 번 내렸다. Patrick이 1.0도 빠르다고 함.
같은 문장 기준 3.50s(1.0) → 3.89s(0.9).

## 캐시

`/root/tts/cache/<sha1(voice|speed|text)>.mp3`. 표현 하나당 평생 한 번만 생성된다.
83문장 x 2음성 기준 약 6MB. 생성 ~1초, 캐시 히트 ~0.2초, mp3 한 건 15~50KB.

`hermes-sync.py`가 새 표현을 만들 때마다 미리 생성해두므로, 앱에서 처음 눌러도 기다리지 않는다.

## 배포

```bash
scp server.py pronounce.py gemini_tts.py set-gemini-key.sh Dockerfile docker-compose.yml hermes:/root/tts/app/
ssh hermes "cd /root/tts/app && docker compose up -d --build"
```

`server.py` 만 고쳤으면 그것만 보내도 된다 (`COPY server.py /app/` 라 이미지 재빌드는 한다).

**확인은 포트 8080 이다** — 8000 이 아니다 (`docker-compose.yml` 의 `127.0.0.1:8080:8080`).

```bash
ssh hermes "curl -s localhost:8080/health"
ssh hermes "docker logs --tail 20 english-tts"
```

`kokoro.loaded: false` 는 **정상**이다 — 지연 로딩이라 첫 남성 음성 재생 때 올라온다.
`kokoro.models: true` 만 확인하면 된다.

`helper.py` 는 **2026-08-19 Supertonic 제거 때 같이 지웠다** — 이 명령에 다시 넣지 말 것.

## 모델

`/root/tts/assets/` (383MB). Hugging Face `Supertone/supertonic-3`에서 받는다.

**`-3`이 붙은 저장소여야 한다.** `Supertone/supertonic`은 구버전이고 한국어를 지원하지 않는다
(상세: `.claude/rules/gotchas.md`). 재설치할 일이 있으면:

```bash
ssh hermes 'B=https://huggingface.co/Supertone/supertonic-3/resolve/main
mkdir -p /root/tts/assets/onnx /root/tts/assets/voice_styles
for f in duration_predictor.onnx text_encoder.onnx tts.json unicode_indexer.json \
         vector_estimator.onnx vocoder.onnx; do
  curl -sL -o /root/tts/assets/onnx/$f "$B/onnx/$f"; done
for v in F1 F2 F3 F4 F5 M1 M2 M3 M4 M5; do
  curl -sL -o /root/tts/assets/voice_styles/$v.json "$B/voice_styles/$v.json"; done'
```

## 프리워밍

Firestore의 표현·예문 음성을 한꺼번에 만들어 둔다. 컨테이너 안에서 돌려야 한다 —
호스트에서 `127.0.0.1:8080`은 열려 있지만, 레이트 리밋 면제는 내부 IP 기준이라 둘 다 무방하다.

```bash
ssh hermes "docker cp /root/tts/prewarm.py english-tts:/tmp/ && \
            docker exec english-tts python /tmp/prewarm.py Emma,Puck 0.9"
```

대상은 표현·리듬·질문·예문·입에 붙일 표현·응용 문장·덩어리 전부다(`prewarm.py` 머리 주석 참조).
**기존 카드의 영어를 PATCH 로 고친 작업(필러·교정 등) 뒤에는 반드시 다시 돌릴 것** — 캐시에 없는
문장은 첫 재생에서 합성하다 429·500 을 맞으면 앱이 기기 음성으로 폴백한다(2026-10-14 원인 분석).

속도나 기본 음성을 바꾸면 캐시가 전부 무효가 되므로 다시 돌릴 것.

## Gemini Enceladus — 유료 (2026-11-30 추가)

**2026-12-05:** 유료 음성 셋(`Enceladus`·`Sadaltager`·`Algenib`, `gemini_tts.VOICES`), 월 상한 기본 $5(Patrick 승인).
앱 설정 목록은 이 셋뿐이다. `Puck` 은 대체용으로 반드시 남긴다. 대량 미리 만들기는 Batch API(하루 100건 한도와 별도).

`v=Enceladus`. 모델 `gemini-3.8-flash-lite-tts`, 말투 지시는 `gemini_tts.py` 의 `STYLE`(바꾸면 `STYLE_REV` 도 올린다 = 다시 과금).

- 문장마다 **처음 한 번만** 만들어 저장한다. 저장본 재생은 비용이 없다.
- 월 상한 `GEMINI_TTS_MONTHLY_USD`(기본 $5). 사용액은 `/root/tts/cache/gemini_usage.json`(음성 길이로 계산한 어림값),
  `/health` 의 `gemini` 에서 확인한다.
- 키가 없거나 상한 초과·오류면 무료 `Puck` 으로 대신 내고 `no-store` 로 보낸다.
- 키 등록: 맥에서 `ssh -t hermes bash /root/tts/app/set-gemini-key.sh` (입력이 화면에 안 보인다). `.env` 를 열어 보지 말 것.
- **구글 제한: 하루 100건**(Tier 1, 2026-11-30 확인). 직접 듣기와 함께 쓴다.
- 하루 분할 생성(승인된 카드 문장만): `prewarm_gemini.py` 를 `/root/tts/cache/prewarm/daily.py` 로 두고
  `/etc/cron.d/english-tts-prewarm` 이 매일 08:10 UTC 에 70건. 로그 `/var/log/english-tts-prewarm.log`.
  `left=0` 이면 cron 파일을 지운다. 시험 `python3 test_prewarm_gemini.py`.
- **프리워밍에 넣지 말 것** — 듣지 않는 문장까지 과금된다. 앱 「발음」 탭 목록에도 넣지 않았다(자유 입력은 매번 새 과금).
- 시험: `python3 test_gemini.py` · `python3 test_server_gemini.py`
- **배포 순서**: 서버 배포 → `/health` 에 `gemini` 확인 → 앱 push. 앱이 먼저면 옛 서버가 Emma 를 1년 캐시로 보낸다.
- 추가 방어: 전체 시간당 150문장, 동시 2건, 청구됐을 수 있는 실패는 문장당 2번까지(`*.mp3.fail`).

## Algenib 말투 a4 (2026-12-06)

긴 문장이 너무 빠르다는 Patrick 요청으로 `CHAT_STYLE` 에 「느린 속도 · 문장 끝 1초 · 쉼표 0.5초」를 지시했다(`STYLE_REVS["Algenib"]` = `a4`).
지시는 정확히 지켜지지 않고 문장마다 들쭉날쭉하다(문장 끝 쉼 약 0.4~0.9초, 이전 0.1~0.4초). 새로 만드는 Algenib 문장은 전부 a4.
카드 문장 459개는 같은 날 일괄 처리로 다시 만들었고(약 $0.24), 이전 a2 저장본 459개는 삭제했다. 일괄 스크립트는 `prewarm/batch_alg.py`(서버 `/root/tts/cache/prewarm`) —
말투를 또 바꾸면 `STYLE_REVS` 를 올린 뒤 같은 방식으로 컨테이너 안에서 돌린다(`docker cp` 후 `docker exec -d`, 로그는 `/cache/prewarm/*.log`).
되돌리려면 `CHAT_STYLE` 을 옛 문구로, 판 번호를 `a2` 로 하고 재배포한 뒤 위 일괄을 다시 돌려야 한다(a2 저장본은 지웠다).

## 다시 만들기 (2026-12-05)

`POST /regen?t=&v=` — 앱의 🔊 길게 누르기. 앱 출처만, 저장본이 있는 유료 음성 문장만, 하루 10번(`REGEN_PER_DAY`, `regen.json`).
처음 녹음은 `*.mp3.orig`(덮지 않음), 직전 녹음은 `*.mp3.prev` 로 남는다(되돌리려면 그 파일을 원래 이름으로). 앱은 그 기기에서 주소에 `&n=` 을 붙여 새 소리를 받는다.

## 보안

- 공개 엔드포인트다. 인증은 없다 — 앱 소스가 public이라 키를 넣어도 그대로 노출된다.
- CORS는 앱 출처만 허용한다(브라우저 오용 차단). curl은 못 막는다.
- 레이트 리밋: 외부 IP당 시간당 80건 **생성**. 캐시 히트는 무제한(CPU를 안 씀).
  VPS 내부(프리워밍·크론)는 면제.
- 입력 400자 제한.
- 최악의 경우 피해는 CPU 낭비와, 유료 음성(Enceladus)의 월 상한 금액이다. 그 밖의 음성은 과금되지 않는다.

## Kokoro-82M (2026-08-19 추가) — 남성 음성 전담

`Puck`(am_puck) · `Echo`(am_echo). **Patrick 블라인드 청취 3라운드로 고른 것만** 넣는다.

- **torch 가 아니라 `kokoro-onnx`** 를 쓴다 — Supertonic 이 이미 쓰는 onnxruntime 을 공유해 이미지가 안 커진다.
- 모델 파일은 이미지에 넣지 않고 호스트에서 마운트한다: `/root/tts/kokoro` → `/kokoro` (353MB)
  ```
  kokoro-v1.0.onnx   325MB
  voices-v1.0.bin     28MB
  ```
  받는 곳: `github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/`
- **espeak-ng 가 필수다.** 없으면 남성 음성만 통째로 죽는다(Dockerfile 에 있음).
- **지연 로딩**이라 모델이 없어도 서버는 뜨고 Emma·Supertonic 은 정상 동작한다.
  첫 요청이 모델 로딩을 포함해 ~2.8초, 이후 캐시 미스가 ~1.7초.
- ONNX 세션 하나를 공유하므로 `_kokoro_lock` 으로 직렬화한다.

확인:
```bash
curl -s https://tts.srv1722311.hstgr.cloud/health | python3 -m json.tool   # kokoro.models 가 true 여야 한다
curl -s -o /tmp/t.mp3 -w "%{http_code} %{size_download}\n" "https://tts.srv1722311.hstgr.cloud/tts?t=hello&v=Puck&s=0.9"
```


## 외국어 음식 이름 발음 (2026-11-23)

`gyudon`·`bun cha`·`gnocchi` 같은 이름은 영어 철자 규칙대로 읽혀 어색했다(espeak: gyudon → 「자이우던」).
`pronounce.py` 의 `FOOD_RESPELL` 이 **TTS 에 보내기 직전** 영어식 철자로 바꾼다(`gyudon` → `gheeyoodohn`).
- 화면·저장 문장은 그대로고, 엔진(Neural·Kokoro 둘 다)에만 바뀐 철자가 간다. edge-tts 는 SSML 이 없어 이 방법뿐이다.
- 캐시 키에 `food1|` 이 붙는다 — **음식 이름이 든 문장만** 새로 만들어진다. 나머지 캐시는 그대로.
- 새 이름 추가: `FOOD_RESPELL` 에 한 줄. 하이픈 없이 붙여 쓰고, 단단한 g 는 `ghee`·`gah`로 쓴다.
  `espeak-ng -q --ipa -v en-us <철자>` 로 발음기호를 확인한 뒤 **귀로 확인**한다.
- 시험: `python3 test_pronounce.py`
