# 목적 피처 발굴: 현재 실행 결과 (2026-10-07)

## 무엇을 검증했는가
공급·소비·시간활동 피처 묶음이 **행정동 전체 2030 이동량** 예측에 주는 추가 정보를 비교했다. 식사·카페·공부의 실제 선택 라벨은 없으므로 목적별 추천 정확도나 저인지 소규모 상권 발굴을 입증한 실험은 아니다.

## 고정 설계
2025-10-06~12의 7일 원천 중 10-08~12를 하루씩 평가한다. 매 평가일 이전 날짜만 학습한다. 2025Q3 151개 행정동의 30개 대리지표를 사용하며, ID·이동시간·시간구간·시각을 통제한다. 시간비율의 분모가 0 또는 미확인인 14건은 NaN으로 정정하고 결측 표시를 만든다. 피처값은 기존 log1p 후 학습 중앙값·척도로 변환한다. 제거 모형은 매번 재학습한다. 목적별 결측 표시도 해당 묶음과 함께 제거한다. 점포·매출 비중의 분모는 모든 업종이 아니라 원천에서 5목적에 매핑된 업종의 합이다.

## 동일 조건 성능
|공개기록 평가정책|모형|유효 쿼리|Recall@5|NDCG@5|
|---|---|---:|---:|---:|
|missing_as_zero_legacy|ID_time_only|1798|0.4138|0.8241|
|missing_as_zero_legacy|full|1798|0.4221|0.8373|
|missing_as_zero_legacy|minus_consumption|1798|0.4206|0.8363|
|missing_as_zero_legacy|minus_supply|1798|0.4196|0.8340|
|missing_as_zero_legacy|minus_temporal_activity|1798|0.4219|0.8381|
|missing_as_zero_legacy|prior_od_popularity|1798|0.4051|0.8215|
|observed_records_only|ID_time_only|1798|0.4410|0.8447|
|observed_records_only|full|1798|0.4447|0.8545|
|observed_records_only|minus_consumption|1798|0.4443|0.8539|
|observed_records_only|minus_supply|1798|0.4426|0.8513|
|observed_records_only|minus_temporal_activity|1798|0.4456|0.8555|
|observed_records_only|prior_od_popularity|1798|0.4420|0.8498|

Recall@5는 상위5 안의 양의 이동 목적지 수 / 모든 양의 이동 목적지 수다. 목적 라벨 없이도 이동량을 관련도로 사용해 계산할 수 있으나 목적 적합성 지표는 아니다. NDCG@5는 log₂(1+이동량)을 순위별 log₂(순위+1)로 할인한 합을 이상적 이동량 순서의 합으로 나눈다. 동점은 목적지 코드 순으로 고정하며 영합 쿼리는 평가값을 NaN으로 남긴다.

## 묶음을 제거했을 때
양의 차이는 해당 묶음을 포함한 full 모형이 더 높다는 뜻이다. 음수는 제거 모형이 더 높다는 뜻이며 숨기지 않는다. 공급과 소비처럼 상관된 묶음의 단독 제거를 개별 변수의 인과효과나 무용성으로 해석하지 않는다.

|정책|full − 비교모형|NDCG 차이|출발지 군집 95% 구간|
|---|---|---:|---|
|missing_as_zero_legacy|full - ID_time_only|0.01319|[0.00833, 0.01816]|
|missing_as_zero_legacy|full - minus_consumption|0.00095|[-0.00153, 0.00335]|
|missing_as_zero_legacy|full - minus_supply|0.00330|[0.00059, 0.00592]|
|missing_as_zero_legacy|full - minus_temporal_activity|-0.00076|[-0.00277, 0.00114]|
|missing_as_zero_legacy|full - prior_od_popularity|0.01575|[0.00894, 0.02147]|
|observed_records_only|full - ID_time_only|0.00983|[0.00624, 0.01347]|
|observed_records_only|full - minus_consumption|0.00057|[-0.00153, 0.00258]|
|observed_records_only|full - minus_supply|0.00322|[0.00113, 0.00522]|
|observed_records_only|full - minus_temporal_activity|-0.00097|[-0.00249, 0.00054]|
|observed_records_only|full - prior_od_popularity|0.00474|[-0.00009, 0.00934]|

## 해석 경계
- 관측기록만 평가는 미공개 후보를 제거하므로 전체 후보 적합성 평가가 아니며 두 정책의 점수를 그대로 비교해 성능 개선이라 할 수 없다. 학습의 누락=0 가정은 아직 남아 있다.
- 군집 구간은 동일 주·고정 모형에서 출발지 간 변동만 반영한다. 다른 주·공간 일반화, 반복 학습 불확실성, 다중비교 보정은 아니다.
- 후보는 학습 통행의 관측 평균시간 조건이다. 대중교통 경로의 실제30분 가능성·모든 서울 목적지를 검증한 결과가 아니다.
- Q3 기준기간은 맞췄지만 당시 공개일은 미확인이다. 회고적 실험이지 실제 배포 시점 누수차단을 완전히 증명한 것은 아니다.
- 서울 전체 업종 분모·상업용 연면적·완전 보행권·좌석·영업시간 피처는 미확보로 차단했다. 과거 원천의 공부·여가 정의도 목적 라벨이 아니다.
- EBM, 독립 목적 라벨 학습, 안정성 선택, SHAP 재분석 및 폴리곤 저평가 검증은 이번 실행에 포함하지 않았다.

## 다음 검증
780개 하위 상권에서 블라인드 목적 쌍대평가를 수집한다. 기존 점수를 라벨로 쓰지 않고, 목적 적합성·인지도·실제 방문을 별도 측정한다. 이 라벨로 Elastic Net·EBM·LightGBM을 비교하고 소규모 후보의 적합성이 외부 상권에서도 유지되는지 검증한다.

## 재실행과 산출물
`python3 -m scripts.purpose_feature_catalog` 및 `python3 -m scripts.run_purpose_feature_ablation`. 출력은 `data/processed/purpose_feature_discovery_20261007/`의 카탈로그·예측·분할 명세·평가표·감사 파일이다. 두 입력 CSV는 별도 로컬 원천이며 저장소의 생성 스크립트만으로 원천 배포권한이 생기지 않는다.