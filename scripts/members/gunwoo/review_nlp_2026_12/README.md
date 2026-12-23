# 리뷰 NLP 실험 (2026-12)

개인 작업 폴더의 `분석/`을 옮긴 사본이다. 결과 설명은 `docs/review_nlp/README.md`에 있다.
네이버 리뷰 본문이 저장소에 없어서 분석 스크립트는 이 폴더만으로 다시 돌릴 수 없다. 테스트는 지어낸 자료만 써서 바로 돌아간다.

```bash
python -m pytest -q scripts/members/gunwoo/review_nlp_2026_12
```

스크립트는 자기 위치의 한 단계 위를 작업 폴더로 본다. `<작업 폴더>/분석/`에 두고 그 옆에 `데이터/`를 둔다.

| 스크립트 | 하는 일 |
|---|---|
| `review_filter.py` | 리뷰마다 처리 경로와 가중치를 붙인다(지우지 않음) |
| `build_store_profile_v0.py`, `eval_store_keywords_v0.py` | 가게별 특징 단어, 반복 불만 |
| `build_distinct_stores_v0.py`, `distinct_stores_stopwords.txt` | 특징이 뚜렷한 가게 목록 |
| `build_review_label_sheet.py`, `eval_review_sentiment_v0.py`, `eval_star_label_models_v0.py` | 감성 라벨 시트, TF-IDF·KURE·RoBERTa 비교 |
| `eval_tags_review_text_v0.py` | 식사 태그: 기존 신호와 리뷰 본문 모델 결합 |
| `eval_cafe_tags_review_text_v0.py`, `build_cafe_label_sheet.py` | 카페 태그: 규칙과 리뷰 본문 모델 비교, 라벨 시트 |
| `eval_combined_vs_base_v0.py` | 결합 모델이 기존보다 나은지 짝지은 비교 |

환경: Python 3.11, pandas, scikit-learn, kiwipiepy, openpyxl, pytest. KURE·RoBERTa를 쓰는 두 `eval_*`와 카페 `fit`은 torch, transformers, sentence-transformers도 필요하다.

다른 PR에 있는 파일을 불러 쓰는 스크립트
- `eval_tags_review_text_v0.py`: `build_tags_v5.py`, `eval_tags_pooled.py` (PR #9)
- `eval_review_sentiment_v0.py`와 이것을 불러 쓰는 `build_store_profile_v0.py`, `eval_star_label_models_v0.py`: `eval_review_quality_floor.py` (PR #15)
