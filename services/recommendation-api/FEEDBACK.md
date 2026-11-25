# 연구 데이터 저장

## 저장소 선택

| 환경 | 조건 | 저장소 |
|---|---|---|
| Vercel 운영 | `DATABASE_URL` 설정 | Supabase Postgres `feedback` 스키마 |
| Vercel 운영 | `DATABASE_URL` 없음 | 저장하지 않고 503 반환 (임시 디스크에 저장했다고 응답하지 않음) |
| 로컬 | `DATABASE_URL` 없음 | `data/feedback.sqlite3` (FEEDBACK_DB_PATH로 변경 가능, git 제외) |

Postgres 테이블은 API 첫 요청 때 자동 생성되며 DDL은 `db/supabase_schema.sql`과 같다. `feedback` 스키마는 Supabase Data API에 노출되지 않고 RLS가 켜져 있어 anon/authenticated 키로 접근할 수 없다. 조회는 Supabase SQL Editor나 DB 직접 연결로만 한다. `context`, `candidates`는 JSONB라 SQL에서 바로 분석할 수 있다.

### Supabase 연결 절차

1. Supabase 프로젝트 생성(리전: Northeast Asia (Seoul) 권장). DB 비밀번호는 비밀번호 관리자에 보관.
2. Project → Connect → **Transaction pooler** 연결 문자열(포트 6543) 복사, `[YOUR-PASSWORD]` 교체.
3. `services/recommendation-api`에서 `vercel env add DATABASE_URL production --scope editpanda-devs-projects` 실행 후 값 붙여넣기(명령 인자로 넣지 않음).
4. `vercel deploy --prod --scope editpanda-devs-projects`로 재배포.
5. 확인: 웹에서 연구 참여 체크 → 추천 1회 → 상권 클릭. SQL Editor에서 `select count(*) from feedback.requests; select kind, count(*) from feedback.events group by 1;`

무료 플랜은 7일간 활동이 없으면 프로젝트가 일시정지된다. 파일럿 기간에는 주기적으로 접속하거나 요청이 들어오도록 유지한다.

## 저장 내용

웹 연구 참여 체크 후 다음 실제 추천부터 저장한다. 샘플은 제외한다. 요청에는 익명 브라우저 ID·목적·이동시간·소수점 3자리로 반올림한 출발 좌표·후보 스냅샷이 들어간다. 출발지명은 `withheld`로 대체하며, 후보 스냅샷에서는 출발지명이 포함된 `recommendation_reason`과 모든 장소의 구간별 `path_coordinates`를 제외한다. 장소·목적지 좌표·이동시간·구간 안내 등 나머지 후보 필드는 유지한다. 화면과 추천 API의 추천 이유·경로 좌표는 그대로 제공하며 연구 DB에 저장할 때만 제외한다. 이 최소화는 새로 등록하는 연구 요청에 적용되며 기존 DB 기록은 자동 수정하지 않는다.

화면에서 50% 이상 보인 항목의 노출과 클릭, 지도 링크 열기를 별도 이벤트로 기록한다. 후보는 요청 내 rank로 연결한다. 현재 외부 제공자 장소 ID는 응답에 없어 전역 item ID가 확정되지 않았다. CF 학습 전 장소 식별자를 정규화해야 한다.

클릭은 implicit 관심 신호이며 방문/만족 라벨이 아니다. 비클릭도 무조건 부정 라벨로 쓰지 않는다. 노출·순위 편향을 고려하고 사용자/시간 분리 검증을 한다. 자동 학습은 실행하지 않는다. DB 공개 조회 API는 제공하지 않는다. 익명 ID는 사람 단위 계정이 아닌 브라우저 단위다.

파일럿 한계: 등록 요청은 클라이언트가 제출하므로 신뢰 가능한 학습 데이터로 쓰기 전 조작·중복 검수 필요. 네트워크 장애 시 이벤트 재시도 큐는 없으며 콘솔에 실패가 표시된다. API에 호출 제한이 없어 공개 모집 전 rate limit을 추가해야 한다. 외부 모집 전 인증·보관기간·철회 데이터 삭제 절차를 정해야 한다.

## 2026-11-12 추가

- 노출 정책 `EXPOSURE_POLICY=mixed`(기본): 점수 상위 20곳 중 3곳 + 나머지 적격 상권 중 2곳 무작위, 화면 순서 섞음. 후보마다 `exposure_pool`, `exposure_probability`, `exposure_pool_size`, `exposure_draws`, `score_rank`가 `requests.candidates`에 저장됨(IPS 보정용). `ranked`면 이전 방식.
- 초기 선호 상권: 연구 동의 사용자가 "좋았던 상권"을 최대 3곳 직접 입력. `GET /v1/areas/search?q=`(자동완성), `POST /v1/feedback/seeds` → `seeds` 테이블(participant, area_code|null, area_name, typed_text ≤40자).
- 운영 반영: 프로젝트 루트에서 `bash scripts/deploy_feedback_20261112.sh`.

## 2026-11-19 추가

- 로그인(선택): 웹이 Supabase Auth(카카오) 토큰을 `Authorization: Bearer` 로 보내면 `requests.user_id`, `seeds.user_id` 에 Supabase 계정 번호를 함께 저장한다. 토큰이 없으면 NULL(익명)이다. 닉네임·프로필 사진·이메일은 Supabase Auth에만 있고 이 스키마에는 넣지 않는다. 필요한 환경 변수: `SUPABASE_URL`, `SUPABASE_ANON_KEY`.
- 목적별 자주 가는 상권: `seeds.purpose`(food·cafe·study·leisure·shopping), `seeds.position`(목적 안 순서). 목적마다 최대 2곳. 저장은 덧붙이기만 하며 `created_at` 이 가장 늦은 묶음이 현재 값이다. `GET /v1/feedback/seeds/me` 는 로그인한 본인의 최근 묶음만 돌려준다.
- 로그인으로 사람 단위 연결이 가능해졌다. 외부 모집 전에 보관 기간과 탈퇴·삭제 절차를 정해야 한다는 위 한계는 그대로다.
- 설정과 배포: `docs/web_login_setup_20261119.md`, `bash scripts/deploy_login_20261119.sh`.

## 숨은 상권 칸 (2026-11-24)

- 노출 정책 `mixed_top_hidden_explore`: 5곳 = 상위 풀 3곳 + 숨은 상권 후보 풀 1곳 + 탐색 풀 1곳. 화면 순서는 섞는다.
- 숨은 상권 후보 풀: 이동 시간 조건을 통과한 상권 중 `app/assets/hidden_areas.json` 조건(매출 하위 50%, 매출 상위 20곳 아님, 선택한 목적마다 점포 5곳 이상, A1 백분위 0.5 이상)을 채우는 곳에서 A1 높은 순 10곳. 상위 풀은 그 나머지의 점수순 20곳이라 세 풀은 겹치지 않는다.
- 후보가 없으면 예전과 같이 상위 3 + 탐색 2. 후보 자료를 끄려면 환경 변수 `HIDDEN_SLOT=off`.
- 저장되는 값: 상권마다 `exposure_pool`(`top`/`hidden`/`explore`), `exposure_probability`, `exposure_pool_size`. 화면에는 숨은 상권 표시를 붙이지 않는다.
- 기준 버전은 응답의 `hidden_criteria_version`. 자료는 `python scripts/build_hidden_area_pool.py`로 다시 만든다(장한별 `final_recommend.py` 2026-11-22 기준).
