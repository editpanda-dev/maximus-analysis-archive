# 어디가지 웹: 카카오 로그인과 목적별 자주 가는 상권 (2026-11-19)

## 무엇이 바뀌나

- 연구 참여 패널에 **카카오로 로그인 (선택)** 버튼이 생긴다. 로그인하지 않아도 지금처럼 익명으로 쓸 수 있다.
- 로그인하면 추천 요청 기록과 자주 가는 상권 입력에 **계정 번호(user_id)** 가 함께 저장된다. 기기가 바뀌어도 같은 사람으로 이어진다.
- 자주 가는 상권을 **목적마다 최대 2곳** 입력한다(식사·카페·공부·여가·문화·쇼핑). 다시 저장하면 새 묶음이 덧붙고, 가장 최근 묶음이 현재 값이다.
- 로그인은 Supabase Auth가 맡는다. 닉네임·프로필 사진·이메일은 Supabase Auth(`auth.users`)에만 있고, 연구 표(`feedback.*`)에는 계정 번호만 들어간다.

| 표 | 추가된 열 | 뜻 |
|---|---|---|
| `feedback.requests` | `user_id` | 로그인한 사용자의 Supabase 계정 번호. 익명이면 NULL |
| `feedback.seeds` | `user_id`, `purpose`, `position` | 계정 번호, 목적(food·cafe·study·leisure·shopping), 그 목적 안에서의 순서(1~2) |

열은 API가 첫 요청 때 자동으로 추가한다(`ALTER TABLE … ADD COLUMN IF NOT EXISTS`). 기존 행은 그대로 남는다.

## 설정 순서

### 1. 카카오 개발자 콘솔 (developers.kakao.com)

1. 앱을 만든다(이미 있으면 그 앱을 쓴다).
2. **앱 설정 > 앱 > 플랫폼 키**: REST API 키를 적어 둔다. 이 값이 Supabase의 Client ID다.
3. 같은 화면에서 REST API 키를 눌러 **카카오 로그인 Redirect URI** 에 `https://<프로젝트 ref>.supabase.co/auth/v1/callback` 을 넣는다. 정확한 값은 Supabase의 카카오 설정 화면에 있는 Callback URL을 복사한다.
4. 같은 화면의 **카카오 로그인 Client Secret** 코드를 적어 두고, 활성화 상태인지 확인한다.
5. **제품 설정 > 카카오 로그인 > 일반**: 사용 설정을 ON.
6. **제품 설정 > 카카오 로그인 > 동의항목**: 닉네임(`profile_nickname`), 프로필 사진(`profile_image`), 카카오계정 이메일(`account_email`)을 켠다.
   - 이메일 항목은 **비즈 앱**에서만 보인다. **앱 설정 > 앱 > 일반**에서 비즈 앱으로 전환한다(개인 개발자도 전환할 수 있다).
   - 로그인 때 `KOE205` 오류가 나면 이 동의항목이 빠진 것이다. Supabase가 세 항목을 함께 요청하기 때문이다.
   - `KOE006` 오류는 Redirect URI가 다르다는 뜻이다.

### 2. Supabase 대시보드

1. **Authentication > Sign In / Providers > Kakao**: Kakao Enabled를 켜고, Client ID(REST API 키)와 Client Secret을 넣고 저장한다.
2. **Authentication > URL Configuration**
   - Site URL: `https://eodigaji-web-eight.vercel.app`
   - Redirect URLs에 추가: `https://eodigaji-web-eight.vercel.app/**`, `http://localhost:8443/**`
   - 여기에 없는 주소에서는 로그인 후 돌아오지 못한다.
3. **Project Settings > API**: Project URL과 anon(publishable) 키를 복사해 둔다. 둘 다 브라우저에 공개되는 값이다. `service_role` 키와 DB 비밀번호는 쓰지 않는다.

### 3. 배포

프로젝트 루트에서 실행한다. 테스트가 하나라도 실패하면 배포 전에 멈춘다.

```bash
bash scripts/deploy_login_20261119.sh
```

스크립트가 하는 일: Supabase 값 입력 → 카카오 로그인이 켜져 있는지 확인 → API 테스트 → Vercel 환경 변수 등록(`DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`) → API 배포 → 웹 테스트·타입 검사·빌드·배포 → 운영 확인.

### 4. 로컬에서 볼 때

- API: `services/recommendation-api/.env` 에 `SUPABASE_URL`, `SUPABASE_ANON_KEY` 추가
- 웹: `apps/eodigaji-prototype/.env.local` 에 `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` 추가
- 값을 비워 두면 로그인 버튼이 보이지 않고 익명으로만 동작한다.

## 동작 방식

1. 웹에서 버튼을 누르면 `https://<ref>.supabase.co/auth/v1/authorize?provider=kakao&redirect_to=<현재 주소>` 로 이동한다.
2. 카카오 로그인이 끝나면 Supabase가 웹으로 돌려보내며 주소 뒤(`#access_token=…`)에 토큰을 붙인다. 웹은 토큰을 브라우저에 저장하고 주소에서 바로 지운다.
3. 웹은 추천 기록·자주 가는 상권을 보낼 때 `Authorization: Bearer <토큰>` 을 붙인다.
4. API는 토큰을 Supabase(`/auth/v1/user`)에 확인해 계정 번호로 바꾼다(5분 캐시). 토큰이 틀리면 401, Supabase 설정이 없거나 응답이 없으면 503.
5. 401·503이면 웹이 토큰 없이 한 번 더 보내 익명 기록으로 남긴다. 로그인 문제로 연구 기록이 사라지지 않게 하기 위해서다.

| API | 로그인 | 설명 |
|---|---|---|
| `POST /v1/feedback/requests` | 선택 | 토큰이 있으면 `user_id` 저장 |
| `POST /v1/feedback/seeds` | 선택 | 항목마다 `purpose` 를 받는다. 목적마다 2곳까지. `purpose` 없는 이전 형식(3곳까지)도 받는다 |
| `GET /v1/feedback/seeds/me` | 필수 | 내가 가장 최근에 저장한 묶음만 돌려준다 |

## 알아 둘 점

- **수집 범위가 넓어졌다.** 로그인하면 이메일·닉네임이 Supabase에 저장된다. 연구 참여 문구도 이에 맞춰 고쳤다. 외부 모집 전에 보관 기간, 탈퇴·삭제 요청 처리 방법을 정해야 한다(`services/recommendation-api/FEEDBACK.md` 의 파일럿 한계와 같은 항목).
- **삭제 절차는 아직 없다.** 지금은 Supabase 대시보드에서 계정을 지우고, SQL로 `feedback.requests`·`feedback.seeds` 의 해당 `user_id` 행을 지워야 한다.
- **추천 순서는 아직 바뀌지 않는다.** 입력한 상권은 저장만 되고 추천 점수에는 쓰이지 않는다. 그래서 저장 완료 문구를 "다음 추천부터 참고할게요"에서 "추천을 개선하는 연구에 쓰여요"로 바꿨다.
- 웹은 Supabase 라이브러리 없이 로그인 주소로 직접 이동하는 방식(implicit flow)을 쓴다. 이 탭에서 로그인을 시작한 경우에만 돌아온 토큰을 받는다. 나중에 `@supabase/supabase-js` 로 바꾸면 PKCE 방식을 쓸 수 있다.
- 로그인 화면에는 카카오 앱 이름과 Supabase 주소가 보인다. 자체 도메인으로 바꾸려면 Supabase 유료 기능(Custom Domain)이 필요하다.

## 검증

- API: `python -m pytest -q tests/test_login_seeds.py tests/test_seeds.py tests/test_feedback.py`
- 웹: `npm run test:routes`, `npx tsc --noEmit`, `npm run build`
