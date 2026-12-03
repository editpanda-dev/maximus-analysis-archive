#!/usr/bin/env bash
# 웹만 다시 배포한다 (API는 이미 배포됨).
# 저장소 전체가 아니라 빌드 결과(dist)만 올리도록, 저장소 밖 임시 폴더에서 배포한다.
# 맥 터미널에서 프로젝트 루트 기준으로 실행:  bash scripts/deploy_web_20261119.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCOPE=editpanda-devs-projects
API=https://eodigaji-api.vercel.app
WEB=https://eodigaji-web-eight.vercel.app
# 아래 두 값은 브라우저에 공개되는 값이다 (비밀 키 아님).
SUPABASE_URL=https://nmirzmokaodlhqmonxiu.supabase.co
SUPABASE_ANON_KEY=sb_publishable_yO1EOe3pPA1QTrnubWajNQ_OZ8XI-th
IDS="$HOME/.cache/eodigaji-web-vercel.json"
# 상권 카드 로드뷰용 카카오 JavaScript 키 (브라우저에 공개되는 값). ~/.cache/eodigaji-kakao-js-key 에 한 줄로 넣어 두면 읽는다.
KAKAO_JS_KEY="${KAKAO_JS_KEY:-$(cat "$HOME/.cache/eodigaji-kakao-js-key" 2>/dev/null || true)}"
[ -n "$KAKAO_JS_KEY" ] || echo "(알림) 카카오 JavaScript 키가 없어 상권 카드는 분위기 사진으로 배포됩니다."

if ! command -v vercel >/dev/null 2>&1; then
  vercel() { npx --yes vercel@latest "$@"; }
fi

echo "== 1/4 웹 프로젝트 번호 확인"
# 지난 실행에서 저장소 루트에 생긴 연결 파일(.vercel/repo.json)에서 eodigaji-web 번호를 꺼내 따로 보관하고,
# 루트 연결 파일은 지운다. 남겨 두면 저장소 전체(100MB 초과)를 올리려 하거나 API 배포가 웹 프로젝트로 갈 수 있다.
mkdir -p "$HOME/.cache"
if [ -f "$ROOT/.vercel/repo.json" ]; then
  python3 - "$ROOT/.vercel/repo.json" "$IDS" <<'PY'
import json, sys
repo = json.load(open(sys.argv[1]))
web = next(p for p in repo["projects"] if p["name"] == "eodigaji-web")
json.dump({"projectId": web["id"], "orgId": web["orgId"]}, open(sys.argv[2], "w"))
PY
  rm -rf "$ROOT/.vercel"
  echo "저장소 루트의 .vercel 연결 파일을 지웠습니다."
fi
[ -f "$IDS" ] || { echo "웹 프로젝트 번호를 찾지 못했습니다. 이 메시지를 그대로 알려 주세요."; exit 1; }

echo "== 2/4 웹 검사·빌드"
cd "$ROOT/apps/eodigaji-prototype"
npm run test:routes
npx tsc --noEmit
VITE_KAKAO_JS_KEY="$KAKAO_JS_KEY" VITE_RECOMMENDATION_API_URL="$API" VITE_SUPABASE_URL="$SUPABASE_URL" VITE_SUPABASE_ANON_KEY="$SUPABASE_ANON_KEY" npm run build
rm -rf dist/.vercel dist/.env.local

echo "== 3/4 웹 배포 (빌드 결과만 올림)"
WORK="$(mktemp -d)"
mkdir -p "$WORK/.vercel/output/static"
cp -R dist/. "$WORK/.vercel/output/static/"
echo '{"version":3}' > "$WORK/.vercel/output/config.json"
cp "$IDS" "$WORK/.vercel/project.json"
(cd "$WORK" && vercel deploy --prebuilt --prod --scope "$SCOPE")
rm -rf "$WORK"

echo "== 4/4 확인"
curl -fsS "$API/healthz" && echo
echo "웹에 로그인 코드가 들어갔는지 (1 이상이면 정상):"
JS="$(curl -fsS "$WEB/" | grep -o 'assets/[^"]*\.js' | head -1)"
curl -fsS "$WEB/$JS" | grep -c "nmirzmokaodlhqmonxiu" || true
echo "이제 $WEB 맨 아래 '더 나은 추천을 함께 만들어요' → 연구 참여 체크 → '카카오로 로그인'을 눌러 보세요."
