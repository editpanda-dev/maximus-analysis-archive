# 피처 발굴 구현 검수 기록

## 실행 범위

2026-10-07 승인된 네 작업을 실행했다. 실제 피처 카탈로그·가용성 감사, 학습 내부 변환, 공개 OD 피처 묶음 제거 실험, 독립 목적 평가 양식이다. 2026 POI를 과거 OD 입력에 넣거나 기존 점수를 목적 정답으로 바꾸지 않았다. 원천·기존 보고서·PPTX는 수정하지 않았다. 새 코드·테스트·결과 문서는 로컬 커밋했으며 원격 push·merge는 하지 않았다.

## 새 컨텍스트 검수와 수정

전체 구현에 대해 읽기 전용 독립 검수를 진행했다. Critical 및 Minor 지적은 없었고 Important 세 건을 단일 수정 회차에 반영했다.

|지적|실제 수정|실패→통과 테스트|
|---|---|---|
|분모0인 시간비율14건이 정상0으로 들어감|실험 피벗 전 분자/분모를 재계산해 분모0·미확인 값을 NaN으로 남김. 결측 표시를 함께 학습하고 5개 날짜 모형 전체 재학습|test_experiment_invalidates_zero_and_missing_time_denominators|
|점포·매출 비중 분모를 전체업종으로 잘못 설명|원천 생성 코드를 확인해 5목적에 매핑된 업종 합으로 수정, 분자도 원시 컬럼으로 표기|test_share_lineage_uses_mapped_purposes_not_all_industries|
|tie와 선호가 충돌해도 라벨 검사 통과|tie는 독립 결과로 충돌 감지하고 unknown은 판단유보로 명시. 반대 방향 쌍도 같은 검사를 적용|test_tie_preference_conflict_blocks_learning_even_reversed|

세 회귀 테스트가 실제 실패한 뒤 수정 후 통과했다. 재실행 결과만 최종 결과 문서와 CSV에 반영했다. 목적 응답은 여전히 0건이고 목적 학습은 `blocked_no_independent_labels` 상태다.

## 최신 테스트

- 신규 네 테스트 파일: **26개 통과**.
- `python3 -m pytest tests -q`: **121개 통과**.
- `python3 -m pytest -q`: 아래 기존 **수집 오류7개**로 중단. 전체 저장소 통합 검사가 통과했다고 주장하지 않는다.

|파일|기존 실패 이유|
|---|---|
|services/recommendation-api/test_kakao.py|서비스 환경 파일 미존재|
|services/recommendation-api/tests/test_district_http_api.py|dotenv 미설치|
|services/recommendation-api/tests/test_http_api.py|dotenv 미설치|
|services/recommendation-api/tests/test_live_http_api.py|dotenv 미설치|
|tmp/hanbyeol_oct06_review/maximus_cafe_study_oct06_20261003/tests/test_hanbyeol_oct06_integration.py|추출된 검토본 의존 모듈 build_hanbyeol_20261006_integration 미존재|
|tmp/hanbyeol_oct06_review/maximus_cafe_study_oct06_20261003/tests/test_hanbyeol_walk_access.py|추출된 검토본 의존 모듈 build_hanbyeol_walk_access 미존재|
|tmp/hanbyeol_oct06_review/maximus_cafe_study_oct06_20261003/tests/test_prepare_hanbyeol_steps_1_3.py|추출된 검토본 의존 모듈 prepare_hanbyeol_steps_1_3 미존재|

## 실행 중 내린 판단과 비용

1. 새 worktree 대신 기존 비-main 작업 브랜치를 재사용했다. 무시된 데이터와 미추적 이전 실험 파일이 있는 환경에서 별도 새 파일만 선택 커밋했다. 비용: 작업공간 격리가 약하며 기존 변경을 보존해야 한다.
2. 검수 범위는 이번 구현 시작점 `2ba4f06` 이후로 제한했다. 비용: 이전 전체 분석의 타당성을 이번 검수로 보증하지 않는다.
3. 새 실험은 미추적 과거 모듈에 의존하지 않는 독립 실행 코드로 만들었다. 비용: 후보 마트 로직이 중복된다. 실험의 동일 키·라벨 검사를 적용하고 기존 전방평가와 동일 조건을 유지했지만 추후 공통화가 필요하다.

Minor 보류 사항은 없다. 전체 검사 오류가 남으므로 통합·배포 완료 단계로 넘어가지 않았고 브랜치와 검수 로그는 보존한다.

## 해석 경계

이번 피처 발견은 **행정동 전체 이동량 예측의 그룹 기여**다. 개별 목적 피처의 인과효과, 목적별 추천 성능, 소규모 상권 만족도 또는 낮은 인지도 검증이 아니다. 서울 전체 분모·상업용 연면적·완전 보행권·영업시간은 미확보 상태다. 과거 기준분기는 일치하지만 당시 공개일은 미확인이라 회고적 평가로만 보고한다. EBM·Elastic Net 목적 모형 및 SHAP 재분석은 실행하지 않았다.
