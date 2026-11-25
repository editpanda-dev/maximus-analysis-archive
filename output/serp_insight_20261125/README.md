# SERP-v1로 본 동대문구 20대가 덜 가는 상권의 특징 (2026-11-25)

실제 공개 자료(서울 생활이동, 동대문구 출발, 2025-12 ~ 2026-07)로 만든 김건우 님의 SERP-v1(`data/processed/serendipity_v1/`, PR #8)을 다시 분석했다. 가상 자료가 아니다.

- 대상: 20대, 관광특구 제외, 예상 유입 100명 이상, 780개 상권 × 목적 5개
- 안정성: 앞 4달 대 뒤 4달 덜 감 순위 상관 0.91 ~ 0.98
- 매출과 덜 감(peer_ratio)의 순위 상관 −0.03 (−0.06 ~ 0.00). 지금 숨은 상권 칸의 매출 기준 후보 중 실제로 덜 가는 곳 66%, 그 밖 71%
- log 덜 감 회귀(목적 고정, R² 0.30): 20대 유동인구 비중 1 SD당 1.22배, 밤 9~12시 유동 0.92배, 거리 0.90배, 동대문구 안 1.11배. 목적 점포 비율 · 규모 · 매출 · 유형 · 역은 1 포함
- 식사 리뷰(550개 상권): 재방문 비율 −0.29, 리뷰 적은 숨은 가게 비율 −0.18, 느좋 태그 +0.23 (순위 상관)

실행: `python serp_insight.py <serendipity_ranking_v1_2.csv> <serp_v1_monthly_gap.csv> <area_review_table_v1.csv> <commercial_area_candidates_25pct.csv> <확장표.xlsx> <hidden_areas.json> <out_dir>`

같은 결론을 1주 동 단위 OD로 따로 확인한 분석은 `output/od_less_visited_20261125/`에 있다.
