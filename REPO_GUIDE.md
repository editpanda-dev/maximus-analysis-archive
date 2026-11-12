# 막시무스 저장소 안내 (팀원용)

이 저장소에는 두 가지가 함께 들어 있다.

1. **분석 아카이브** — DAT 캡스톤 "Where Do We Go?"의 데이터 수집·전처리·분석 기록
2. **서비스 '어디가지.'** — 창업동아리에서 만드는 동네 추천 서비스(웹 베타, iOS 프로토타입, 추천 API)

처음 들어왔다면 아래 "처음 읽는 순서"부터 보면 된다.

---

## 1. 처음 읽는 순서

| 순서 | 문서 | 알 수 있는 것 |
|---|---|---|
| 1 | `README.md` | 프로젝트 한 줄 요약, 데이터 폴더 규칙 |
| 2 | `docs/PROJECT_SUMMARY.md` | 실행 관점 요약 |
| 3 | `docs/commercial_area_definition.md` | 분석·추천 단위(행정동 → 공식 상권 → 점포) |
| 4 | `docs/team_week2_workplan.md` | 역할 분담, 브랜치·커밋 규칙 |
| 5 | `docs/startup/` | 창업동아리 보고 내용과 12월 로드맵 |
| 6 | `docs/review/` | 최근 검토 질문과 답변(단위, 점수 공정성, 이벤트 유실, 비정형 데이터) |

---

## 2. 폴더 구조

```text
.
├── README.md / PROJECT_CONTEXT.md / PRD-Where-Do-We-Go.md   프로젝트 개요·원문·PRD
├── REPO_GUIDE.md        이 문서
├── docs/                모든 설명 문서 (아래 3절)
├── scripts/             데이터 수집·전처리·피처·순위 생성 스크립트 (python -m scripts.<이름>)
├── tests/               scripts/ 에 대응하는 테스트 (test_<스크립트명>.py)
├── notebooks/           Colab에서 돌리는 접근성·EDA 노트북
├── data/                데이터 (대부분 Git 미추적, 4절)
├── reports/             EDA 리포트, NotebookLM 결과, 주차별 보고서
├── output/              발표자료(pptx/pdf)·보고서·UI 캡처 등 산출물
├── assets/              브랜드·폰트·생성 이미지·카드뉴스 컨셉
├── apps/
│   ├── eodigaji-prototype/   웹 베타 (Vite + TypeScript)
│   └── eodigaji-ios/         iOS 프로토타입 (SwiftUI, 현재 보류)
├── services/
│   └── recommendation-api/   추천 API (Python)
├── archives/            과거 원본 보관
├── tools/               문서 압축 등 보조 도구
└── requirements-*.txt   분석 환경별 패키지 목록
```

### 어디에 무엇을 넣나

| 하려는 일 | 넣을 곳 |
|---|---|
| 새 분석 스크립트 | `scripts/` + 같은 이름의 테스트를 `tests/` |
| 분석 결과 요약 CSV | `data/processed/<주제>_<날짜>/` + 그 폴더 `README.md` |
| 방법·결과 설명 문서 | `docs/<주제>_<YYYYMMDD>.md` |
| 피드백과 대응 | `docs/feedback/` |
| 창업동아리·사업 문서 요약 | `docs/startup/` |
| 질문에 대한 검토 메모 | `docs/review/` |
| 발표자료·제출용 파일 | `output/` (개인정보 포함 파일은 커밋 금지) |
| 설계 → 구현 계획 | `docs/superpowers/specs/`(설계), `docs/superpowers/plans/`(구현 계획) |

---

## 3. docs/ 안내

| 묶음 | 대표 문서 | 내용 |
|---|---|---|
| 프로젝트 기본 | `PROJECT_SUMMARY.md`, `SRS-Eodigaji-F0.md`, `HANDOFF_FOR_NEXT_GPT.md` | 요약, 요구사항 명세, 인수인계 |
| 데이터 | `data_sources.md`, `data_source_access_strategy.md`, `model_dataset_grain.md` | 출처·접근 제약·분석 단위 |
| 분석 | `analysis_roadmap.md`, `eda_plan.md`, `purpose_feature_*`, `*_reanalysis_*` | 연구질문, EDA, 목적 피처 탐색 |
| 상권·교통 | `commercial_area_definition.md`, `local_transit_30min_colab.md`, `odsay_30min_pipeline.md` | 공식 상권 정의, 30분 접근성 |
| 선행연구·시장 | `week2_prior_research_review.md`, `paper_review_*`, `market_validation_source_memo.md` | 논문·시장 근거 |
| 웹 서비스 기록 | `web_*.md`, `store_dedup_*.md`, `multi_purpose_harmonic_*.md` | 웹 베타 변경 이력(내부용) |
| 피드백 | `feedback/` | 교수·멘토 피드백과 대응 계획 |
| 설계·계획 | `superpowers/specs/`, `superpowers/plans/` | 기능별 설계서와 구현 계획 |
| 창업 | `startup/` | 창업동아리 보고 요약, 로드맵 |
| 검토 | `review/` | 질문별 검토 메모 |

문서 이름은 `주제_YYYYMMDD.md` 형식을 지킨다. 같은 주제를 다시 쓰면 날짜만 바꾼 새 파일로 남겨 이력을 보존한다.

---

## 4. 데이터 규칙

| 폴더 | 의미 | Git |
|---|---|---|
| `data/raw/` | 원본. 절대 수정하지 않음 | 미추적 |
| `data/external/` | 외부 공개 원본(API 수집분 포함) | 미추적 |
| `data/interim/` | 중간 산출물 | 미추적 |
| `data/processed/` | 분석용 결과 | 기본 미추적, 재현용 요약 CSV와 README만 예외적으로 커밋 |

- 대용량 원본 대신 **출처 URL, 기준일, 컬럼 설명, 재현 스크립트**를 커밋한다.
- 빅데이터캠퍼스(B078/B079) 등 반출 제한 자료, API 캐시는 커밋하지 않는다.
- `.env`, API 키, 개인정보(연락처·주소·영수증 등)는 절대 커밋하지 않는다. 키가 필요한 곳은 `.env.example`만 둔다.

---

## 5. 서비스 실행 (개발자용)

| 구성 | 위치 | 실행 |
|---|---|---|
| 웹 베타 | `apps/eodigaji-prototype` | `npm install` → `npm run dev` / 테스트 `npm run test:routes` |
| 추천 API | `services/recommendation-api` | `.env.example`을 복사해 `.env` 작성 후 `requirements.txt` 설치 |
| iOS | `apps/eodigaji-ios` | Xcode로 `Eodigaji.xcodeproj` 열기 (크로스플랫폼 전환 전까지 보류) |

배포 주소와 키 설정은 문서에 적지 않고 팀 내부 채널로만 공유한다.

---

## 6. 브랜치 규칙

| 브랜치 | 용도 |
|---|---|
| `main` | 공유 기준 스냅샷. 직접 커밋하지 않고 PR로만 병합 |
| `codex/<이름>/<주제>` | 개인 분석 작업 (예: `codex/hanbyeol/study-public-poi`) |
| `codex/<주제>` | 공통 기준·통합 작업 (예: `codex/study-stay-baseline`) |
| `feature/<주제>` | 서비스 기능 개발 (예: `feature/api-env-study`) |

1. 개인 브랜치는 합의된 기준 브랜치에서 만들고, 다른 팀원 개인 브랜치에서 분기하지 않는다.
2. 다른 사람이 담당하는 파일은 직접 고치지 말고 먼저 공유한다.
3. 작업이 끝나면 기준 브랜치로 PR을 연다.

---

## 7. 커밋 규칙

```text
<type>(<scope>): <무엇을 바꿨는지>
```

| type | 쓰는 경우 |
|---|---|
| `feat` | 새 기능·분석 추가 |
| `fix` | 버그·계산 오류 수정 |
| `data` | 데이터 수집·피처 생성 |
| `docs` | 문서만 수정 |
| `test` | 테스트 추가·수정 |
| `refactor` | 동작 변화 없는 구조 정리 |

- 한 커밋에는 하나의 논리적 변경만 넣는다.
- 스크립트를 만들거나 고치면 테스트도 함께 커밋한다.

---

## 8. 지금 상태 메모 (2026-11-12)

- `feature/api-env-study` 브랜치에 웹 베타·추천 API 작업이 진행 중이며, 로컬에 아직 커밋되지 않은 변경이 많다. 정리해서 나눠 커밋할 예정이다.
- `main`은 분석 아카이브 기준이고, 서비스 코드는 아직 `main`에 병합되지 않았다.
- 저장소 공개 범위를 확인할 것. 공개 상태라면 신청서·보고서 docx처럼 개인정보가 들어간 파일은 저장소에서 빼야 한다.
