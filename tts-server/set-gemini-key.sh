#!/usr/bin/env bash
# 서버에서 실행: 음성 서버의 Gemini 키를 등록한다. 입력은 화면에 보이지 않고 출력하지 않는다.
set -euo pipefail
cd "$(dirname "$0")"
read -rs -p "Gemini API 키를 붙여넣고 Enter (화면에 보이지 않습니다): " NEW_KEY
echo
[[ "$NEW_KEY" =~ ^[A-Za-z0-9_.-]{20,}$ ]] || { echo "키 형식이 아닙니다. 아무것도 바꾸지 않았습니다."; exit 1; }
NEW_KEY="$NEW_KEY" python3 - <<'PY'
import os, pathlib
p = pathlib.Path(".env")
lines = p.read_text().splitlines() if p.exists() else []
lines = [l for l in lines if not l.startswith("GEMINI_TTS_KEY=")]
lines.append("GEMINI_TTS_KEY=" + os.environ["NEW_KEY"])
tmp = pathlib.Path(".env.tmp")
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write("\n".join(lines) + "\n")
os.replace(tmp, p)
PY
unset NEW_KEY
docker compose up -d >/dev/null 2>&1 || { echo "서버 재시작 실패. Claude 에게 알려 주세요."; exit 1; }
for _ in 1 2 3 4 5 6 7 8 9 10; do
  curl -sf localhost:8080/health | grep -q '"configured": true' && { echo "등록 완료. 음성 서버가 키를 읽었습니다."; exit 0; }
  sleep 1
done
echo "키는 저장했지만 서버 확인에 실패했습니다. Claude 에게 알려 주세요."
exit 1
