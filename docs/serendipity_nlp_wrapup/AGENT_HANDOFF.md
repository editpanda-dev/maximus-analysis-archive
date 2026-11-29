# AGENT_HANDOFF: 세렌디피티 · 리뷰 NLP 점포 태그 (기준 2026-11-29)

이 문서는 다른 사람의 코딩 에이전트(Claude Code, Codex 등)가 이 작업을 이어받을 때 첫 컨텍스트로 읽도록 쓴 것이다. 사람용 요약은 [README.md](README.md)에 있다.

## 0. 먼저 지킬 것

- 저장소는 **공개**다. API 키, 생활이동 OD 원본, 네이버 리뷰 본문·발췌, 크롤러 DB, 150곳 표본의 `sampling_key_private.csv`는 커밋하지 않는다.
- `main`에 직접 push하지 않는다. 브랜치를 만들고 PR을 연다. 커밋 형식은 `<type>(<scope>): <what>`이고 파일명에 `final`을 쓰지 않는다. 남의 소유 파일은 직접 고치지 않는다.
- 이 작업의 PR 체인: #7 `gunwoo/od-eval-serp-v1-team` ← #9 `gunwoo/store-recsys-v5` ← 이 PR `gunwoo/serendipity-nlp-wrapup`.
- 모델 수식과 임계값은 **고정 상태**다. 바꾸려면 아래 §5의 '열린 쟁점'에서 출발하고, 바꾼 뒤 전후 상위 10 겹침을 보고한다.
- 로컬 LLM은 쓰지 않는다(정확도 0.68로 탈락). 리뷰 원자 판단은 Jev(TypeSafe)를 쓴다. 키는 환경변수(`TYPESAFE_API_KEY`/`JEV_API_KEY`)로만 받는다.

## 1. 스크립트 실행 환경

`scripts/members/gunwoo/workspace_2026_11/`의 스크립트는 저장소 밖 작업 폴더 구조를 가정한다(`Path(__file__).parents[1]`이 작업 폴더).

```
<작업 폴더>/
├── 분석/                         ← workspace_2026_11 내용
├── 데이터/원천 · 데이터/가공 · 데이터/검토
├── 수집/naver-review-crawler/crawler.db   (리뷰 DB, 비공개)
└── maximus-analysis-archive/     ← 이 저장소
```

Python 3.11, pandas·scikit-learn·geopandas·kiwipiepy. 원천이 없으면 재학습은 못 한다. 저장소에 있는 가공 CSV로 할 수 있는 일(순위 재구성, 카드 조회, 지표 재계산)부터 한다.

## 2. 파일 지도 (저장소 경로)

| 목적 | 파일 |
|---|---|
| SERP-v1.2 구현 | `scripts/members/gunwoo/workspace_2026_11/serendipity_v1.py` (`--origin 1106089`로 출발동 하나, `--refit`이면 월별 모형 재학습) |
| SERP 순위 | `data/processed/serendipity_v1/serendipity_ranking_v1_2.csv`, `data/processed/serendipity_v1/campus_1106089/serendipity_ranking_v1_2_1106089.csv` (열: `relevance`=R, `unexpectedness`=U, `r_flow`=pct(E), `act`=A, `exp`=E, `under_months`, `inertia`, `eligible`, `assigned`, `mmr_rank`, `transit_min`) |
| 숨은 상권 결합안 | `.../hidden_area_combined_v1.py` → `data/processed/hidden_area_combined/hidden_area_combined_top10.csv`, `_metrics.csv` |
| 점포 태그 | `.../build_tags_v6.py` → `data/processed/store_level/recsys_v6/store_tags_v6.csv` (v4→v5→v5.1→v6 체인: `build_tags_v4.py`, `build_tags_v5.py`, `build_tags_v5_1.py`) |
| 목적 카드 | `.../pick_stores_by_purpose.py` → `store_purpose_cards_v2.csv`, `_hidden.csv` |
| 라벨 | `data/processed/store_level/recsys_v5/labels_r1_r5_team.csv`, `recsys_v6/joint_label_r7_audit.csv` |
| 검증 결과 | `recsys_v5/pooled_eval.csv`(3인 라벨 홀드아웃), `recsys_v5/v5_eval.csv`, `recsys_v6/joint_label_r7_eval.csv`, `recsys_v6/menu_price_eval_v1.csv` |
| 독립 검증 표본 | `recsys_v6/tag_audit_v6_blind_review_sheet.csv` (150곳, 응답 미수집) |
| 수식·근거 문서 | 이 폴더의 `어디가지_*.md`, `점포*.md` (본문의 `데이터/…`·`분석/…` 경로는 작업 폴더 기준) |

## 3. 수식 요약

**SERP-v1.2 (상권 의외성)**

```
A[a]  = 동대문구(또는 출발동) 출발, 도착유형 E, 목적 시간대, 8달 합의 상권 a 유입
E[a]  = HistGB(동대문 밖 120개 출발동 학습) 예측 비중 × 층별 실제 총량, 8달 합
U     = pct( -log((A+5)/(E+5)) )
R     = pct( 목적 PATH 점수 )
자격   = R≥0.5 & pct(E)≥0.5 & 7/8달 덜 감 & 비관성 & 비관광특구
S     = R × U  → 상권당 목적 1개 배정 → MMR(λ=0.7)
```

**숨은 상권 결합안 v1**

```
도달률(8·14·19시 평균) ≥ 0.5 → 회기역 근접 20 ∪ 매출 상위 20 ∪ SERP 관성 제외 → under_months ≥ 7
A1 = (n + kμ)/(N + k),  n = 4분기 목적 점포, N = n / purpose_store_share (4분기 5개 목적 합)
k  = max(1, μ(1−μ)/v̂ − 1), v̂ = 가중분산 − μ(1−μ)·mean(1/N)  (N≥30 상권으로 추정)
상위 10 중 매출 하위 50% 4곳 보장 → MMR(0.7·A1 백분위 − 0.3·max 유사도)
```

**점포 태그 v6**

```
피처: 리뷰 칩 테마 12개 전체 순위 + 업종 내 순위, Jev 원자 판단 15개, 면적·메뉴 중앙가 순위, 리뷰 수(log), 프랜차이즈
태그별 LogisticRegression(C=0.5), 라벨 1행 = 라벨러 1명 답 1개
판정: p≥0.7 확정, 0.3~0.7 보류, R7 합의는 직접 덮어씀
단체 회식: 규칙 점수(단체·넓어요·룸 칩 + 면적 순위) ≥0.65 & 면적 ≥50㎡
카드: 혼밥·회식·데이트 확정 태그 + 유효 점수 + 근거 문구, 상권 안 목적·점포 중복 없이 채울 수 있는 목적 수 최대화
```

## 4. 검증된 숫자 (발표·보고서와 맞출 때 기준)

| 항목 | 값 |
|---|---|
| E 모형 NDCG@10 (동대문 전체 / 이문1동) | 0.726 대 거리순 0.623 / 0.782 대 0.788 |
| 검산 행 (이문1동·20대·식사·공릉동 국수거리) | A 293.47, E 1,185.66, R 0.875, U 0.936, S 0.819, 21.9분 |
| E 문턱 제거 시 | 후보 113→248, 30분 이내 69→94, S 상위 10 중 5곳만 유지 |
| 결합안 A1 수정 전후 상위 10 겹침 | 20대 식사 9, 전체 식사 4, 쇼핑 5~7, 여가 6, 카페 7~8, 공부 9 |
| 결합안 20대 식사 상위 10 중 저장 교통시간 30분 이하 | 2곳 |
| 느좋 학습 외 116곳 | AUC 0.82, p≥0.7 정밀도 90%, p<0.3 해당 37% |
| team1 라벨 κ | 한별–우진 0.59, 3인 Fleiss 0.57 (67문항) |
| R7 | 19/30 일치, κ 0.327 |
| 카드 v2 | 일반 1,282장(660개 상권), 숨은 1,130장(612개 상권), 상권 안 목적·점포 중복 0 |

## 5. 열린 쟁점 (우선순위 순)

1. **태그 독립 정확도 없음.** 150곳 블라인드 평가 응답을 받으면 층 가중 정밀도·재현율을 계산한다. 가중치 키는 김건우에게 요청한다. team1·R7 라벨은 학습에 들어갔으므로 v6 시험셋으로 쓰지 않는다.
2. **개인 30분과 결합안 도달률 불일치.** 서비스에서는 출발지 교통시간 필터를 먼저 적용하고 A1·MMR을 다시 돌리는 판과 비교한다.
3. **E 오차의 같은 방향 반영.** 문턱 0.3, 또는 비모형 기준선과 상위 10 겹침을 비교한다. 7달 조건은 체계적 편향을 막지 못한다는 점을 기억한다.
4. **리뷰 NLP 검증.** 리뷰 문장 단위(부정·가정·타 점포 비교)를 사람과 대조한 뒤 점포 단위로 비교한다. 같은 가게의 리뷰가 학습과 시험에 나뉘지 않게 GroupKFold(store_id)를 쓴다.
5. **명칭.** 발표·보고서에서 "느좋"은 "분위기 양호"로 부른다. 코드 열 이름(`p_느좋`)은 그대로 둔다.

## 6. 끝났다고 말하기 전 확인할 것

- 바꾼 스크립트를 다시 실행해 CSV를 만들고, 이전 CSV와 상위 10 겹침이나 `diff`를 보고한다.
- 카드를 바꿨으면 상권 안 목적 중복, 점포 중복, v6에 없는 store_id가 각각 0인지 확인한다.
- 문서의 숫자를 바꿨으면 README §1~3과 이 파일 §4를 함께 갱신한다.
