#!/usr/bin/env bash
# 서비스 코드(웹·API·배포 스크립트·로그인 설정 문서)만 커밋하고 GitHub에 올린다.
# 사전 실험 데이터, 발표 자료, 라벨링, 분석 산출물은 건드리지 않는다.
# 맥 터미널에서 프로젝트 루트 기준으로 실행:  bash scripts/git_push_service_20261119.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
BRANCH="$(git branch --show-current)"
echo "== 현재 브랜치: $BRANCH"

echo "== 1/4 올릴 파일 고르기"
git add -- .gitignore apps/eodigaji-prototype services/recommendation-api \
  scripts/deploy_feedback_20261112.sh scripts/deploy_login_20261119.sh scripts/deploy_web_20261119.sh \
  scripts/deploy_all_20261119.sh scripts/git_push_service_20261119.sh \
  docs/web_login_setup_20261119.md assets/brand/eodigaji-app-icon-512.png
# 가게 목록 DB(87MB)는 GitHub 권장 크기(50MB)를 넘어서 올리지 않는다. 배포에는 맥에 있는 파일이 그대로 쓰인다.
git reset -q -- services/recommendation-api/app/assets/store_catalog.sqlite3

echo "== 2/4 올라가면 안 되는 것이 섞였는지 확인"
BAD="$(git diff --cached --name-only | grep -E '(^|/)\.env($|\.)|SYNTHETIC|cf_sim|/SIM_|feedback\.sqlite3|(^|/)\.vercel/|node_modules/|/dist/' | grep -v '\.env\.example$' || true)"
if [ -n "$BAD" ]; then echo "올리면 안 되는 파일이 포함됐습니다. 중단합니다:"; echo "$BAD"; git reset -q; exit 1; fi
BIG="$(git diff --cached --name-only -z | xargs -0 -I{} sh -c '[ -f "{}" ] && [ "$(wc -c < "{}")" -gt 50000000 ] && echo "{}"' || true)"
if [ -n "$BIG" ]; then echo "50MB가 넘는 파일이 포함됐습니다. 중단합니다:"; echo "$BIG"; git reset -q; exit 1; fi

echo "== 3/4 커밋할 내용"
git -c core.quotepath=false diff --cached --stat | tail -n 80
read -r -p "이 내용으로 커밋할까요? (y/N) " OK
if [ "$OK" != "y" ]; then git reset -q; echo "취소했습니다. 아무것도 커밋하지 않았습니다."; exit 0; fi
git commit -q -F - <<'MSG'
feat(service): add Kakao login, purpose-specific seed areas, and deploy scripts

- web: Kakao login via Supabase Auth (header button, login required for
  recommendations), purpose-specific "자주 가는 상권" popup, area search hints
- api: verify Supabase token, store user_id on requests/seeds, seeds.purpose and
  seeds.position, GET /v1/feedback/seeds/me, area search hints (roads, examples)
- exposure policy (top 3 + explore 2), feedback store (SQLite / Supabase Postgres)
- deploy scripts and login setup doc

store_catalog.sqlite3 (87MB) is not tracked; the API deploy uses the local file.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01KqMbU7Sibi1NDNynsiH2Kr
MSG
echo "커밋 완료: $(git log --oneline -1)"

echo "== 4/4 GitHub에 올리기"
echo "아직 GitHub에 없는 커밋 (이번 커밋 + 이전에 올리지 않은 커밋):"
git log --oneline "origin/$BRANCH..HEAD" 2>/dev/null || git log --oneline -10
read -r -p "위 커밋을 origin/$BRANCH 에 올릴까요? (y/N) " OK
if [ "$OK" != "y" ]; then echo "올리지 않았습니다. 커밋은 맥에 남아 있습니다. 나중에: git push origin $BRANCH"; exit 0; fi
git push origin "$BRANCH"
echo "완료: https://github.com/editpanda-dev/maximus-analysis-archive/tree/$BRANCH"
