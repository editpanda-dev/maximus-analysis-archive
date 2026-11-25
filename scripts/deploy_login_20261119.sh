#!/usr/bin/env bash
# 카카오 로그인 + 목적별 자주 가는 상권 입력을 운영에 반영한다.
# 11/12 변경(노출 정책, 상권 자동완성, 자주 가는 상권 저장)이 아직 운영에 없다면 함께 반영된다.
# 먼저 docs/web_login_setup_20261119.md 의 1~2단계(카카오 앱, Supabase 설정)를 끝낸 뒤,
# 맥 터미널에서 프로젝트 루트 기준으로 실행:  bash scripts/deploy_login_20261119.sh
# DB 주소(DATABASE_URL)는 프롬프트에 붙여넣기만 하고, 명령 인자·파일에 남기지 않는다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCOPE=editpanda-devs-projects
API=https://eodigaji-api.vercel.app
WEB=https://eodigaji-web-eight.vercel.app

echo "== 0/6 Supabase 공개 값 입력 (Supabase > Project Settings > API)"
echo "   두 값은 브라우저에 공개되는 값입니다. DB 비밀번호나 service_role 키를 넣지 마세요."
read -r -p "Project URL (https://xxxx.supabase.co): " SUPABASE_URL
read -r -p "anon(publishable) 키: " SUPABASE_ANON_KEY
SUPABASE_URL="${SUPABASE_URL%/}"
case "$SUPABASE_URL" in https://*.supabase.co) ;; *) echo "Project URL 형식이 아닙니다: $SUPABASE_URL"; exit 1 ;; esac
[ -n "$SUPABASE_ANON_KEY" ] || { echo "anon 키가 비어 있습니다."; exit 1; }
case "$SUPABASE_ANON_KEY" in *service_role*|sb_secret_*) echo "비밀 키로 보입니다. anon(publishable) 키를 넣어 주세요."; exit 1 ;; esac

echo "== Supabase에서 카카오 로그인이 켜져 있는지 확인"
if curl -fsS "$SUPABASE_URL/auth/v1/settings" -H "apikey: $SUPABASE_ANON_KEY" \
   | python3 -c "import json,sys; sys.exit(0 if json.load(sys.stdin).get('external',{}).get('kakao') else 1)"; then
  echo "카카오 로그인 켜짐"
else
  echo "카카오 로그인이 꺼져 있거나 값이 틀렸습니다. docs/web_login_setup_20261119.md 2단계를 확인하세요."; exit 1
fi

echo "== 1/6 API 테스트"
cd "$ROOT/services/recommendation-api"
# 테스트용 파이썬 환경. 시스템 파이썬에 패키지가 없어도 되도록 프로젝트 밖(~/.cache)에 따로 만든다.
VENV="$HOME/.cache/eodigaji-api-venv"
if [ ! -x "$VENV/bin/python" ]; then python3 -m venv "$VENV"; fi
"$VENV/bin/python" -m pip install -q --upgrade pip
"$VENV/bin/python" -m pip install -q -r requirements.txt
"$VENV/bin/python" -m pytest -q tests/test_exposure_policy.py tests/test_local_planning.py tests/test_seeds.py \
  tests/test_feedback.py tests/test_area_feedback.py tests/test_serverless_feedback.py tests/test_planning_workflow.py \
  tests/test_feedback_postgres.py tests/test_login_seeds.py

echo "== 2/6 운영 환경 변수"
# vercel 명령이 설치돼 있지 않으면 npx로 받아서 쓴다.
if ! command -v vercel >/dev/null 2>&1; then
  vercel() { npx --yes vercel@latest "$@"; }
fi
vercel whoami >/dev/null 2>&1 || vercel login
ENV_LIST="$(vercel env ls production --scope "$SCOPE")"
if echo "$ENV_LIST" | grep -q DATABASE_URL; then
  echo "DATABASE_URL 이미 등록됨"
else
  echo "Supabase > Connect > Transaction pooler(6543) 주소를 붙여넣으세요."
  vercel env add DATABASE_URL production --scope "$SCOPE"
fi
for NAME in SUPABASE_URL SUPABASE_ANON_KEY; do
  if echo "$ENV_LIST" | grep -q "$NAME"; then
    echo "$NAME 이미 등록됨 (값을 바꾸려면: vercel env rm $NAME production --scope $SCOPE 후 다시 실행)"
  else
    printf '%s' "${!NAME}" | vercel env add "$NAME" production --scope "$SCOPE"
  fi
done
echo "$ENV_LIST" | grep -q WEB_ALLOWED_ORIGINS || echo "주의: WEB_ALLOWED_ORIGINS 가 없습니다. 웹 주소($WEB)를 등록해야 브라우저에서 API를 부를 수 있습니다."

echo "== 3/6 API 배포"
vercel deploy --prod --scope "$SCOPE"

echo "== 4/6 웹 검사·빌드·배포 (프로젝트를 물으면 기존 eodigaji-web 선택)"
cd "$ROOT/apps/eodigaji-prototype"
npm run test:routes
npx tsc --noEmit
VITE_RECOMMENDATION_API_URL="$API" VITE_SUPABASE_URL="$SUPABASE_URL" VITE_SUPABASE_ANON_KEY="$SUPABASE_ANON_KEY" npm run build
vercel deploy dist --prod --scope "$SCOPE"

echo "== 5/6 운영 확인 (읽기만, 기록은 남기지 않음)"
curl -fsS "$API/healthz" && echo
curl -fsS "$API/v1/areas/search?q=%ED%9A%8C%EA%B8%B0" | head -c 300 && echo
curl -fsS "$API/openapi.json" | python3 -c "import json,sys;p=json.load(sys.stdin)['paths'];[print('OK' if k in p else 'MISSING',k) for k in ('/v1/area-recommendations','/v1/areas/search','/v1/feedback/requests','/v1/feedback/events','/v1/feedback/seeds','/v1/feedback/seeds/me')]"
echo "로그인 없이 내 입력 조회 → 401 이어야 함:"
curl -s -o /dev/null -w "%{http_code}\n" "$API/v1/feedback/seeds/me"
echo "브라우저가 로그인 토큰을 보낼 수 있는지 (access-control-allow-headers 에 authorization 이 보여야 함):"
curl -s -D - -o /dev/null -X OPTIONS "$API/v1/feedback/seeds" -H "Origin: $WEB" \
  -H "Access-Control-Request-Method: POST" -H "Access-Control-Request-Headers: authorization,content-type" \
  | grep -i -E "^HTTP|access-control-allow-(origin|headers)" || true

echo "== 6/6 직접 확인"
echo "1) $WEB 맨 아래 '더 나은 추천을 함께 만들어요' → 연구 참여 체크 → '카카오로 로그인' → 돌아오면 '로그인했어요' 문구"
echo "2) 목적별 자주 가는 상권 입력·저장 → 추천 1회 받기"
echo "3) Supabase SQL Editor:"
echo "   select user_id, purpose, position, area_name, typed_text from feedback.seeds order by created_at desc limit 10;"
echo "   select count(*) filter (where user_id is not null) as logged_in, count(*) as total from feedback.requests;"
