# 네이버 리뷰 파이프라인 인계

[사람용 요약](README.md) · [수집기](../../scripts/naver_review_crawler/) · [분석 코드](../../scripts/naver_review_crawler/analysis/)

원시 수집본과 분석 스냅샷의 기준일을 먼저 고정한다. 공개 저장소에 커밋할 범위는 소스, 검증 방법, 비식별 집계 설명이다. SQLite·로그·리뷰 원문/발췌·작성자·평가 응답과 키는 비공개 입력으로 취급한다. 닉네임을 뺀 `막시무스_리뷰_모음.csv`에도 본문이 남는다.

## 1. 수집 재현

Python 3.11 환경, Playwright Chromium, 이미 준비된 상권–점포 매핑 CSV 또는 CSV가 하나 든 ZIP을 사용한다. 원래 팀 매핑은 [2026-06-30 매핑 파일](https://github.com/editpanda-dev/maximus-analysis-archive/blob/28df5b9ac93f30583fe597f0b854ca3396aea1ea/data/processed/area_store_mapping/area_store_20260630.zip)에 있다. 적재에 필요한 열은 `place_id`(소상공인 점포 키), `place_name`, `area_code`, `area_name`, `address`, `category_name`, `longitude`, `latitude`, `purposes`(JSON 배열)다. 분석 시 같은 매핑에 `subcategory`도 필요하다.

아래 명령은 저장소 루트에서 새 작업용 DB를 준비한다. `import_stores.py`는 `store_id` 기준 중복을 제거하고 이미 적재한 점포의 진행 상태를 보존한다.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r scripts/naver_review_crawler/requirements.txt
python -m playwright install chromium

work="$(mktemp -d)"
mkdir -p "$work/수집/naver-review-crawler"
crawler_db="$work/수집/naver-review-crawler/crawler.db"
mapping_zip=/absolute/path/to/area_store_20260630.zip

python scripts/naver_review_crawler/import_stores.py \
  --source "$mapping_zip" --db "$crawler_db" --purposes food

CRAWLER_DB="$crawler_db" python scripts/naver_review_crawler/run_excel_autonomous.py \
  --limit 5 --max-reviews 20
```

카페는 `--purposes cafe`를 `crawler_other.db`에 적재하고 같은 배치 명령으로 실행한다. 한 DB에는 배치를 하나씩 실행한다. 응답 거부(403/429)나 보안 확인이 감지되면 배치를 멈춘다. 일시 오류는 상태를 대기로 남긴다. 기존 운영 환경은 macOS 스케줄러로 배치와 보강을 순차 호출했고, 이 저장소에서는 배치 진입점을 직접 호출한다.

| 순서 | 코드와 동작 |
|---|---|
| 검색과 매칭 | `run_excel_autonomous.py`가 `research_not_found.find`를 부른다. 상호+상권명, 상호, 지점명이나 표기를 달리한 후보를 보고 같은 구·도로 또는 같은 구와 높은 이름 유사도로 판단한다. 기존 `naver_place_id`가 있으면 재사용한다. |
| 리뷰 읽기 | `ultra_fast_crawler.py`가 공개 리뷰 화면의 초기 페이지 데이터(`__APOLLO_STATE__`)를 먼저 읽고, 필요하면 화면의 더보기를 눌러 다음 묶음을 읽는다. 구조화 데이터가 없으면 화면에서 읽는다. 리뷰 ID 중복을 제거하고 기본 최대 20건을 저장한다. |
| 저장 | `excel_dining_stores`는 식사와 기타 DB에서 공통으로 쓰는 상호·매칭·수집 상태 표다. `reviews` 저장과 `review_status` 갱신은 한 트랜잭션이다. 메뉴는 `place_menus`, 영업시간 등 일부 보조 정보는 `place_details`에 남는다. |
| 보강 | `backfill_place_meta.py`, `backfill_menus.py`, `backfill_visits.py`, `research_not_found.py`를 같은 `CRAWLER_DB`에 필요할 때 호출한다. 과거 미매칭을 재검색하면 `research_log`에 기록한다. 과거 방문 정보 보강은 기존 리뷰 행을 보존하고 `review_visit_info`에 따로 쓴다. 본 수집·보강 방문 정보가 모두 있으면 `analysis/naver_visit_rows.py`가 동일 점포·플레이스·리뷰 ID의 본 수집 행을 우선한다. |

상태를 요약할 때 `COMPLETED`, `NO_REVIEWS`, `NOT_FOUND`, `PENDING`, `REVIEW_TIMEOUT`, `DUPLICATE_CHECK`를 따로 센다. `REVIEW_TIMEOUT`은 반복 조회 시간 초과다. `reviews.id`는 DB 내부 키이고 `naver_review_id`와 다르다. 리뷰 ID를 두 DB 사이에서 합치려면 DB 출처도 보존한다.

12월 서울 확장 때는 2026년 6월 소상공인 서울 상가 파일에서 음식 점포를 추려 식사·카페로 분류한 뒤, 점 좌표를 서울 공식 상권 폴리곤에 공간 결합했다. 결과 `seoul_food_cafe_mapping.csv`에는 `area_code`, `area_name`, `store_id`, `store_name`, `category_small`, `purposes` 등 매핑 필드가 들어 있다. 기존 두 DB에 없는 `store_id`만 목적별로 추가했다. 당시 확장 매핑은 로컬 스냅샷에 있으며 아래 분석에서 선택 입력이다.

## 2. 정리와 집계 재현

기존 분석은 스크립트 폴더의 상위 경로를 작업 공간으로 사용한다. 수집 명령의 `work`를 재사용하거나, 기존 SQLite 사본을 아래 구조에 둔다.

```text
work/
  분석/                              # 이 PR의 analysis/*.py
  수집/naver-review-crawler/crawler.db
  수집/naver-review-crawler/crawler_other.db
  데이터/원천/area_store_20260630.zip
  데이터/가공/naver_reviews/seoul_food_cafe_mapping.csv   # 확장 스냅샷에서만
```

```bash
pip install -r scripts/naver_review_crawler/analysis/requirements.txt
mkdir -p "$work/분석" "$work/데이터/원천"
cp scripts/naver_review_crawler/analysis/*.py "$work/분석/"
cp "$mapping_zip" "$work/데이터/원천/area_store_20260630.zip"
python "$work/분석/build_naver_reviews.py"
# 별도 카페 DB가 있을 때
python "$work/분석/build_naver_reviews_cafe.py"
```

- **매칭 검수.** SQLite 백업을 떠서 작업한다. `judge_naver_match.py`는 도로명주소 일치(`address`), 같은 구에서 이름 유사도 0.8 이상(`name`), 같은 도로에서 건물번호 차이 4 이내 및 유사도 0.6 이상(`near`), 메타 없음(`no_meta`)을 구분한다. 동일 플레이스의 후보는 이 순서와 유사도, `store_id`로 정렬한다. `mismatch`와 `shared_loser`를 제외한다. `no_meta` 유지분과 같은 이름의 다른 지점은 별도 품질 점검 대상이다.
- **리뷰 정제.** `clean_naver_dining_reviews.py`에서 비대상 행, 점포 내 완전 중복, 잘못 매칭된 리뷰를 걸러낸다. 방문일은 요일과 대조하며 연도 없는 표기는 당시 수집 연도인 2026년으로 해석한다. 별점은 0.5~5.0 범위의 0.5 단위만 보존한다. 본문, 선택 칩, 섞여 들어온 추가 태그를 분리하고 제외 사유를 남긴다. 11월 식사는 원시 565,421건 중 497,673건을 정제본에 유지했다.
- **상권 조인.** 수집 DB에는 첫 상권이 들어 있다. `build_naver_reviews.py`는 원래 매핑을 써서 `(area_code, store_id)`를 복원하고 `dining_store_by_area.csv`와 `area_dining_review_summary.csv`를 만든다. 카페는 같은 판정·정제를 별도로 적용한다.
- **피처 집계.** `build_area_review_table.py`는 위 식사 결과에 당시 `store_tags_v5_1.csv`와 `serendipity_ranking_v1_2.csv`를 붙인다. 네이버 전체 리뷰 수 합·중앙값·상위 3개 점포 평균 백분위와 점포별 재방문 비율을 계산한다. 당시 '숨은 가게' 집계 식은 전체 리뷰 수 하위 50%, 수집 10건 이상, 재방문 비율 상위 25%다. [당시 상권별 공개 집계표](https://github.com/editpanda-dev/maximus-analysis-archive/blob/25fc8a15ef8d71cabde5ee2c648f572223003d63/data/processed/area_review_table/area_review_table_v1.csv)

## 3. 점포 태그와 12월 후속 실험

11월 분석의 코드, 라벨·피처 경로, 카드 배정 방식은 [태그 v6 인계](https://github.com/editpanda-dev/maximus-analysis-archive/blob/25fc8a15ef8d71cabde5ee2c648f572223003d63/docs/serendipity_nlp_wrapup/AGENT_HANDOFF.md)에 고정되어 있다. 그 커밋의 `scripts/members/gunwoo/workspace_2026_11/`에서 선행 스크립트를 준비한 뒤 이 PR의 `analysis/*.py`를 덮어쓴다. 과거 DB·가공 CSV·평가 응답은 해당 실행 시점의 내부 자료가 필요하다.

| 실험 | 실행 파일 → 결과 | 읽을 때 주의 |
|---|---|---|
| 점포 태그 v6 | 선행 `build_tags_v4.py → build_tags_v5.py → build_tags_v5_1.py → build_tags_v6.py` | 리뷰 칩 테마·Jev 본문 판단과 업종·면적·메뉴 등으로 태그별 로지스틱 회귀. 회식은 단체/넓이/룸 신호와 면적 기준도 사용한다. R7 합의는 해당 점포·태그를 직접 확정했다. |
| 본문·방문 칩 비교 | `review_purpose_signals_v0.py` → `review_purpose_signals_v0*.csv`, `eval_tags_purpose_signals_v0.py` → `purpose_signals_model_v0.csv` | 본문 신호 분모는 점포별 원시 리뷰 행, 방문 칩 분모는 칩이 있는 방문 정보 행이다. 정규식으로 동행·목적·인원을 집계하고 기존 피처, 본문 추가, 본문과 칩 추가를 비교했다. 원시 DB를 쓴 탐색이라 정제본의 수와 다르다. 학습 라벨은 점포 단위 GroupKFold, 12/10 감사 표본은 평가용이며 판단 불가 답은 AUC에서 제외했다. |
| 부정 리뷰 민감도 | `eval_review_quality_floor.py --as-of 2026-12-04` | 도로명 일치·최근 180일의 본문 있는 리뷰, 중복 본문 제거, 점포·주제별 닉네임 중복 제거. 반복 불만 기본조건은 작성자 표시 5개 이상·같은 불만 2개 이상·15% 이상이었다. 12/04 비교에서 벌점 대상은 1곳이었다. 언급은 제보 신호다. |
| v6.1과 카드 v4 | `build_tags_v6_1.py` → `store_tags_v6_1.csv`, `pick_stores_by_purpose.py --tags … --out … --as-of 2026-12-11` | 기존 후보 밖의 비제외 점포 중 데이트 확률 0.9 이상을 승격했다. 기본 카드에는 최근 180일 위생 언급 필터를 적용했고, 데이트 근거가 없을 때 본문 언급 2건 이상을 근거로 썼다. 숨은 카드에는 `--hidden`을 추가한다. |

12/11 비교에서 데이트 AUC는 학습 라벨 교차검증에서 기존 0.877, 본문 추가 0.882, 본문+칩 추가 0.904였다. 감사 표본 29곳에서는 0.726, 0.700, 0.726이었다. 추가 피처가 일관되게 개선하지 않아 기존 모델을 유지했다. 단체 회식은 본문에서 인원을 찾는 것만으로 현재 좌석·예약 여부를 확인하기 어렵다. 12/11 카드 변경분은 별도 정확도 평가가 남았다.

재현 완료 판단은 입력 기준일, 원시/정제/제외 건수, 매칭 등급 분포, 상권–점포 키 중복, 카드의 상권 내 목적·점포 중복을 비교한다. 모델 비교에는 동일 점포와 동일 평가 라벨을 사용한다. 12/22 수집 진행 중인 DB로 계산하면 11월 보고서의 수치가 바뀐다.

합성 데이터 검증은 두 requirements 파일과 pytest가 설치된 환경에서 실행한다. 네이버에 접속하지 않고 SQLite 매칭·정제·상권 연결과 브라우저 응답 분기를 검사한다.

```bash
python -m pytest -q scripts/naver_review_crawler/tests
```
