#!/usr/bin/env bash
# API와 웹을 함께 다시 배포한다 (환경 변수는 이미 등록돼 있다고 본다. 질문 없이 끝까지 간다).
# 맥 터미널에서 프로젝트 루트 기준으로 실행:  bash scripts/deploy_all_20261119.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCOPE=editpanda-devs-projects
API=https://eodigaji-api.vercel.app
if ! command -v vercel >/dev/null 2>&1; then
  vercel() { npx --yes vercel@latest "$@"; }
fi

echo "== 1/3 API 테스트"
cd "$ROOT/services/recommendation-api"
VENV="$HOME/.cache/eodigaji-api-venv"
if [ ! -x "$VENV/bin/python" ]; then python3 -m venv "$VENV"; fi
"$VENV/bin/python" -m pip install -q -r requirements.txt
"$VENV/bin/python" -m pytest -q tests/test_exposure_policy.py tests/test_local_planning.py tests/test_seeds.py \
  tests/test_feedback.py tests/test_area_feedback.py tests/test_serverless_feedback.py tests/test_planning_workflow.py \
  tests/test_feedback_postgres.py tests/test_login_seeds.py tests/test_store_catalog.py

echo "== 2/3 API 배포"
# 저장소 루트에 연결 파일이 남아 있으면 API가 웹 프로젝트로 올라갈 수 있어 먼저 멈춘다.
if [ -e "$ROOT/.vercel/repo.json" ]; then
  echo "저장소 루트에 .vercel/repo.json 이 있습니다. 먼저 bash scripts/deploy_web_20261119.sh 를 한 번 실행해 주세요."; exit 1
fi
vercel deploy --prod --scope "$SCOPE"
curl -fsS "$API/v1/areas/search?q=%EC%99%B8%EB%8C%80%EC%95%9E%EC%97%AD&purpose=cafe" | head -c 400 && echo

echo "== 3/3 웹 배포"
bash "$ROOT/scripts/deploy_web_20261119.sh"
