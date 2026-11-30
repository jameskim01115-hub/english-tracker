FROM python:3.12-slim
# edge-tts 는 버전을 낮게 고정하지 말 것. 요청에 실리는 `Sec-MS-GEC-Version`(Edge 버전 문자열)이
# 낡으면 Microsoft 가 **403 으로 거부**한다 — 7.0.2 로 박았다가 전 음성이 죽었다(2026-08-15).
# 2026-10-14: 7.2.8 도 같은 403 으로 죽어서(`Sec-MS-GEC-Version=1-...` 형식이 낡음) 7.3.1(`2-...`)로 올렸다.
# 하한만 두고 최신을 받는다. 나중에 갑자기 403 이 나면 먼저 이걸 올려볼 것.
# Kokoro 는 espeak-ng 로 발음기호를 만든다. 없으면 남성 음성이 통째로 죽는다.
# rubberband-cli는 PuckLow(피치 낮춘 Puck)용 — pyrubberband가 subprocess로 이 바이너리를 호출한다.
# apt 패키지라 가볍다(+5~15MB 수준, Supertonic 뺄 때 문제였던 1GB대와는 다른 규모).
RUN apt-get update -qq && apt-get install -y --no-install-recommends espeak-ng rubberband-cli \
    && rm -rf /var/lib/apt/lists/*
# kokoro-onnx 는 torch 가 아니라 **onnxruntime** 을 쓴다 — Supertonic 과 런타임을 공유해
# 이미지가 커지지 않는다. 모델 파일(353MB)은 이미지에 넣지 않고 호스트에서 마운트한다.
RUN pip install --no-cache-dir onnxruntime==1.23.1 numpy soundfile "edge-tts>=7.3.1" kokoro-onnx pyrubberband
WORKDIR /app
COPY server.py pronounce.py gemini_tts.py /app/
ENV TTS_CACHE=/cache TTS_PORT=8080 KOKORO_DIR=/kokoro
EXPOSE 8080
CMD ["python", "-u", "server.py"]
