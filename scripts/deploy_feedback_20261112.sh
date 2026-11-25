#!/usr/bin/env bash
# 노출 정책(상위 3 + 탐색 2, 노출 확률 기록) + 초기 선호 상권 입력 + Supabase 피드백 DB를 운영에 반영한다.
# 맥 터미널에서 프로젝트 루트 기준으로 실행:  bash scripts/deploy_feedback_20261112.sh
# 비밀값(DATABASE_URL)은 프롬프트에 붙여넣기만 하고, 명령 인자·파일에 남기지 않는다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCOPE=editpanda-devs-projects
API=https://eodigaji-api.vercel.app

echo "== 1/5 API 테스트"
cd "$ROOT/services/recommendation-api"
python -m pytest -q tests/test_exposure_policy.py tests/test_local_planning.py tests/test_seeds.py \
  tests/test_feedback.py tests/test_area_feedback.py tests/test_serverless_feedback.py tests/test_planning_workflow.py

echo "== 2/5 DATABASE_URL 확인"
if vercel env ls production --scope "$SCOPE" | grep -q DATABASE_URL; then
  echo "DATABASE_URL 이미 등록됨"
else
  echo "Supabase > Connect > Transaction pooler(6543) 주소를 붙여넣으세요."
  vercel env add DATABASE_URL production --scope "$SCOPE"
fi

echo "== 3/5 API 배포"
vercel deploy --prod --scope "$SCOPE"

echo "== 4/5 웹 빌드·배포 (프로젝트를 물으면 기존 eodigaji-web 선택)"
cd "$ROOT/apps/eodigaji-prototype"
npm run test:routes
VITE_RECOMMENDATION_API_URL="$API" npm run build
vercel deploy dist --prod --scope "$SCOPE"

echo "== 5/5 운영 확인 (읽기만, 기록은 남기지 않음)"
curl -fsS "$API/healthz" && echo
curl -fsS "$API/v1/areas/search?q=%ED%9A%8C%EA%B8%B0" | head -c 300 && echo
curl -fsS "$API/openapi.json" | python -c "import json,sys;p=json.load(sys.stdin)['paths'];[print('OK' if k in p else 'MISSING',k) for k in ('/v1/area-recommendations','/v1/areas/search','/v1/feedback/requests','/v1/feedback/events','/v1/feedback/seeds')]"
echo "웹에서 연구 참여 동의 → 좋았던 상권 입력·저장 → 추천 1회 받은 뒤, Supabase SQL Editor에서:"
echo "  select count(*) from feedback.requests;  select count(*) from feedback.seeds;"
