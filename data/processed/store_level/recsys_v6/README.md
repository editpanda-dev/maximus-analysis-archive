# 점포 태그 v6 · 목적 카드 v2 (2026-11-29)

설명: `docs/serendipity_nlp_wrapup/README.md`. 만든 스크립트: `scripts/members/gunwoo/workspace_2026_11/`.

| 파일 | 내용 | 만든 스크립트 |
|---|---|---|
| `store_tags_v6.csv` | 식사 점포 24,370곳 태그 확률(`p_*`), 단체 회식 규칙 점수(`group_score`), 확정 태그(`tags`), 카드용 독립 태그(`card_tags`), 보류(`ambiguous`). 점수는 v5.1과 같고 R7 공동 판정만 덮어씀 | `build_tags_v6.py` |
| `store_purpose_cards_v2.csv` | 일반 카드 660개 상권 1,282장 (혼밥·회식·데이트, 상권 안 목적·점포 중복 없음) | `pick_stores_by_purpose.py` |
| `store_purpose_cards_v2_hidden.csv` | 숨은 가게 카드 612개 상권 1,130장 (비프랜차이즈 · 네이버 리뷰 1,000건 이하) | `pick_stores_by_purpose.py` |
| `joint_label_r7_audit.csv` | R7 공동 라벨 30문항: 장한별·김건우 답, 합의/보류, 적용 전후 | `build_tags_v6.py` |
| `joint_label_r7_eval.csv` | R7 반영 재학습 후보 vs v5.1 (5회차 무작위, 가게 단위 분할) | `build_tags_v6.py` |
| `menu_price_eval_v1.csv` | 메뉴 가격 피처 추가 효과 (태그 5종) | `eval_menu_price_v1.py` |
| `tag_audit_v6_blind_review_sheet.csv` | 독립 검증 150곳 평가자용 표(모델 점수 없음). 층 가중치 키는 공개하지 않음 | `build_tag_audit_sample.py` |

리뷰 본문·발췌는 넣지 않았다(공개 저장소). 리뷰 발췌 실험 산출물(`store_purpose_cards_v3*`)도 제외.
