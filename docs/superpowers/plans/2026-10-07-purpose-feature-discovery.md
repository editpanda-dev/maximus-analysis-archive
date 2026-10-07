# Purpose Feature Discovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans for native implementation, or superpowers:subagent-driven-development if the user selects delegated execution. Steps use checkbox syntax for tracking.

**Goal:** 현재 실제 원천으로 생성 가능한 피처를 감사하고, 공개 이동량에서 피처 묶음의 추가 기여를 검증하며, 독립적인 목적 적합성 평가 수집을 준비한다.

**Architecture:** 기존 원천·모형·보고서를 보존한 독립 파이프라인이다. 카탈로그와 train-only 변환을 분리하고, 동일 날짜·후보의 모형 제거 실험을 수행한다. 목적 평가 라벨이 없으면 이동량 탐색만 실행하고 목적 학습을 명시적으로 차단한다.

**Tech Stack:** Python, pandas, numpy, scikit-learn, LightGBM, pytest. EBM/InterpretML은 현재 미설치이고 목적 라벨도 없으므로 이번 공개 OD 실험의 완료 조건이 아니다. 사용자 평가 라벨 확보 후 호환 환경에서 비교 모형으로 구현한다.

**Spec:** docs/superpowers/specs/2026-10-07-purpose-feature-discovery-design.md

## Global Constraints

- 원천 786개, 관광특구 상위 권역 6개 제외한 연구 모집단 780개. 행정동 OD 라벨을 폴리곤에 복제하지 않는다.
- 기존 점수·발굴 지수·미래 이동량을 정답 또는 입력으로 재사용하지 않는다.
- 과거 OD 피처는 2025Q3로 제한. 당시 공개일 미확인 상태 및 회고적 평가 표시를 유지한다.
- 미공개·미확인·관측 0을 구별한다. 기존 랭커 누락=0 평가와 관측기록만의 민감도를 별도로 보고한다.
- 피처 생성·선택·기대값 적합은 각 학습 분할 내부에서 수행한다. 후보나 임계값을 평가 결과에 맞춰 변경하지 않는다.
- 넓은 피처 후보군은 계획이다. 서울 전체 분모·상업용 면적·실제 보행·운영조건 미확보 피처를 만들어낸 것으로 표시하지 않는다.
- 이번 실행은 트랙 A와 트랙 B 수집 준비까지다. 목적 적합성 학습·인지도 검증·사용자 모집·외부 게시·보고서 수정은 이 실행의 완료 조건에 포함하지 않는다.
- 신규 산출물은 data/processed/purpose_feature_discovery_20261007/ 및 docs/purpose_feature_discovery_results_20261007.md에 저장한다.

## Review Focus

1. 서울 전체 업종 분모가 없을 때 151개 행정동 평균을 서울 평균으로 표기하지 않을 것 — Task 1 테스트.
2. 2026 스냅샷·잘못된 공간 단위를 과거 OD 피처로 결합하지 않을 것 — Task 2 테스트.
3. 작은 분모·모든 점포 0·결측 비율을 유효한 특화로 과장하지 않을 것 — Task 2 테스트.
4. 제거 실험의 기준선과 확장모형이 서로 다른 후보·쿼리로 평가되지 않을 것 — Task 3 테스트.
5. 목적 평가가 없거나 서로 모순된 반복 평가가 들어오면 임의 라벨 생성 대신 차단·표시할 것 — Task 4 테스트.

## 현재 확인된 연결점

- 현재 점수표: data/processed/cafe_study_leisure_integrated_20261006/five_purpose_scorecard_786.csv, 786행·고유키 786·적격 780.
- 행정동 목적 표: data/processed/purpose_features/purpose_dong_quarter_features.csv, 9,060행·151개 행정동·5목적·2023Q1~2025Q4 12분기.
- 기존 학습 함수: scripts/retrain_od_discovery.py의 fit_rank(train, columns), mark_label_observation(mart, od), time_bucket(series), add_popularity(train, test).
- 기존 마트: scripts/train_public_od_baseline.py의 build_candidate_mart(od, dest_features, train_dates). 현재 이 함수는 누락 이동량을 0으로 채우므로 라벨 관측 상태를 반드시 별도 결합한다.
- 순차 분할: scripts/validate_discovery_evidence.py의 forward_splits(dates).
- 순위 평가: scripts/train_public_od_baseline.py의 ranking_metrics(actual, predicted, k=5).

### Task 1: 실제 컬럼 기반 카탈로그와 가용성 감사

**Files:** Create scripts/purpose_feature_catalog.py; Test tests/test_purpose_feature_catalog.py.

**Interfaces:** catalog(current: pd.DataFrame, historical: pd.DataFrame) -> pd.DataFrame; audit_availability(catalog: pd.DataFrame, sources: dict[str, pd.DataFrame]) -> dict. 카탈로그 필드는 spec의 정의·분자·분모·시점·공간·결측 정책에 status와 blocked_reason을 추가한다. 상태는 available_raw, available_proxy, requires_train_fit, blocked_missing_source, explanation_only다.

- [ ] Step 1: 실패 테스트 작성. 서울 전체 비교분모가 없는 입력에서 LQ 상태가 blocked_missing_source임을 검사한다. 현재 score 열은 explanation_only이고 과거 OD 입력으로 허용되지 않는지 검사한다. 786개 중 관광특구 6개는 원천에서 보존하되 학습 적격 수 780으로 감사되는지 검사한다.
- [ ] Step 2: `python3 -m pytest tests/test_purpose_feature_catalog.py -q` 실행, 신규 행동 부재로 FAIL 확인.
- [ ] Step 3: 두 함수를 구현하고 CLI로 기존 두 원천을 읽는다. 출처·필드·행 수·고유키·분기·결측 수 및 차단 이유를 출력한다. 생성 가능한 피처 수를 결과에서 집계하며 임의로 30~50개를 맞추지 않는다.
- [ ] Step 4: 테스트 PASS 및 실제 CLI 감사 결과를 확인한다. feature_catalog.csv와 feature_availability_audit.json의 raw와 proxy를 구별한다.
- [ ] Step 5: 새 모듈과 해당 테스트만 선택 커밋한다. 원천·기존 작업을 포함하지 않는다.

### Task 2: 학습 내부 피처 생성과 공간·시점 차단

**Files:** Create scripts/purpose_feature_transforms.py; Test tests/test_purpose_feature_transforms.py.

**Interfaces:** fit_transforms(train: pd.DataFrame, columns: list[str]) -> dict; transform(frame: pd.DataFrame, fitted: dict) -> pd.DataFrame; validate_scope(frame: pd.DataFrame, quarter: int, spatial_unit: str) -> None. fitted에는 학습행 키 해시, 중앙값·척도·사용 변수 목록을 저장한다. 기대 공급 잔차는 대응 면적·총 점포·목적 점포가 모두 검증될 때만 별도 적합한다.

- [ ] Step 1: 실패 테스트 작성. 학습값 [1,3], 평가값 [1000]에서 학습 중앙값이 2로 고정되는지 확인한다. 2026 기준자료와 polygon→dong 암묵적 복제는 ValueError인지 확인한다. 0분모 비율은 NaN·무효 표시이며 유효 0비율과 구별되는지 확인한다.
- [ ] Step 2: `python3 -m pytest tests/test_purpose_feature_transforms.py -q` 실행, FAIL 확인.
- [ ] Step 3: 함수 구현. 현재 가능한 원시 공급·소비·시간 비중과 학습 내 변환을 사용한다. 미확보 면적·거리·운영조건은 차단 상태 유지. 최종점수와 당일 라벨 필드는 입력 목록에서 거부한다.
- [ ] Step 4: 테스트 PASS. 학습·평가의 열 목록과 학습행 해시를 split_manifest.json에 저장한다.
- [ ] Step 5: 새 모듈과 해당 테스트만 선택 커밋한다.

### Task 3: 동일 조건 피처 묶음 제거 실험

**Files:** Create scripts/run_purpose_feature_ablation.py; Test tests/test_purpose_feature_ablation.py; Create docs/purpose_feature_discovery_results_20261007.md.

**Interfaces:** feature_groups(columns: list[str]) -> dict[str, list[str]]; model_specs(groups: dict[str, list[str]]) -> dict[str, list[str]]; compare_predictions(predictions: pd.DataFrame, label_policy: str) -> pd.DataFrame. label_policy는 missing_as_zero_legacy 또는 observed_records_only다. 관측기록만 평가는 전체 후보의 실제 관련도 검증과 다르다는 한계를 출력한다.

- [ ] Step 1: 실패 테스트 작성. 목적 supply는 count/share, consumption은 sales amount/share, temporal_activity는 time amount/share 열로 매핑되고 ID·이동시간은 별도 통제인지 검사한다. 동일 query_id·목적지 키가 아닌 비교는 ValueError인지 검사한다. 관측 0은 유지하고 공개누락 행만 observed_records_only에서 제외되는지 검사한다.
- [ ] Step 2: `python3 -m pytest tests/test_purpose_feature_ablation.py -q` 실행, FAIL 확인.
- [ ] Step 3: 5개 순차 평가일에 같은 학습·후보·쿼리를 사용한다. 고정 LightGBM 사양으로 ID_time_only, full, minus_supply, minus_consumption, minus_temporal_activity를 적합한다. 과거 OD 인기순을 기준선으로 유지한다. 제거한 그룹은 재학습하며, 같은 모델의 값을 0으로 치환하는 것으로 대체하지 않는다. 누락=0과 관측기록만의 동일 모형 민감도를 각각 계산한다.
- [ ] Step 4: 외부 예측과 날짜·출발지별 NDCG/Recall을 저장한다. 출발지 군집 CI는 해당 주 조건부 결과로 명시한다. 아직 EBM·독립 목적 라벨·폴리곤 저평가 검증이 아니라고 결과 문서에 기록한다. 성능이 나빠진 그룹도 숨기지 않는다.
- [ ] Step 5: 테스트 PASS 후 `python3 -m pytest tests -q` 및 `python3 -m pytest -q` 실행. 전체 저장소 수집 오류가 있으면 파일명을 명시하고 해당 실험 통과와 구분한다. 구현·테스트·결과 문서만 선택 커밋한다.

### Task 4: 독립 목적 평가 양식과 라벨 수문

**Files:** Create scripts/purpose_label_contract.py; Test tests/test_purpose_label_contract.py; Create docs/purpose_pairwise_pilot_protocol.md.

**Interfaces:** validate_labels(frame: pd.DataFrame) -> dict; require_independent_labels(frame: pd.DataFrame) -> None. 필수 필드: rater_id, purpose, left_area_code, right_area_code, presentation_order, choice(left/right/tie/unknown), visit_time_context, evaluated_at, evidence_version, label_source, consent_recorded. 실제 개인정보는 수집하지 않고 익명 평가자 ID를 쓴다.

- [ ] Step 1: 실패 테스트 작성. 빈 데이터 또는 label_source=existing_purpose_score는 목적 학습을 차단한다. 동일 상권 양쪽 비교와 780개 밖 상권 키는 오류다. tie/unknown은 유효 응답이지만 이진 선택 학습에서 제외 상태로 기록한다. 동일 사람·목적·쌍에서 모순된 평가를 발견하면 자동 다수결 대신 충돌로 표시한다.
- [ ] Step 2: `python3 -m pytest tests/test_purpose_label_contract.py -q` 실행, FAIL 확인.
- [ ] Step 3: 함수와 헤더 전용 양식 생성 구현. 완성된 라벨 데이터처럼 표기하지 않는다. 별도 블라인드 목적 평가·인지도 질문·실제 방문 평가를 문서에서 구별한다. 층화 모집·노출 무작위화·평가자 반복과 상권 중복의 처리 원칙을 작성한다. 외부 모집·메시지는 보내지 않는다.
- [ ] Step 4: 테스트 PASS. 실제 응답 0건을 audit에 기록하고 목적 적합성 모형 상태를 blocked_no_independent_labels로 출력한다. 이후 EBM 환경·표본 계획·상권과 사용자 홀드아웃 구현은 별도 후속 계획으로 연결한다.
- [ ] Step 5: 모듈·테스트·양식 설명만 선택 커밋한다.

## 최종 검수와 전달

- [ ] 모든 신규 테스트, tests/ 범위, 전체 저장소 수집 결과를 각각 보고한다.
- [ ] 산출물의 모든 모델 결과가 실제 실행한 분할·대상·목표를 명시하는지 검사한다.
- [ ] 작은 상권 보너스·합성 목적 라벨·미확보 피처·서울 평균의 대체 분모가 섞이지 않았는지 확인한다.
- [ ] 목적 모델과 EBM 미실행 상태, 보행 검수 및 과거 공개일 미확인을 숨기지 않는다.
- [ ] DOCX·PPTX·기존 원천은 이번 구현에서 수정하지 않고 별도 반영 요청 때 업데이트한다.

## 후속 범위

독립 라벨 파일럿 검토 후 EBM·Elastic Net·LightGBM의 쌍대 선호 비교, 안정성 선택, 평가자·상권 묶음 검증, 목적별 발굴 후보 평가를 별도 계획으로 수행한다. 따라서 이 계획 완료를 전체 연구 완료로 표현하지 않는다.

## 실행 방식

이 계획은 모듈 간 계약을 확인하며 직접 순차 구현하는 Native 방식을 권장한다. 설계의 경계가 명확하고 기존 데이터 손상을 피하기 쉽다. 사용자 검토 및 실행 방식 선택 전에는 구현을 시작하지 않는다.
