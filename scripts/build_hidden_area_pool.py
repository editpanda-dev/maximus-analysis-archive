"""숨은 상권 후보 자료 생성 (서비스 숨은 상권 칸용).

v2 (2026-12-02): 숨은 상권 기준을 매출에서 이동 자료로 바꿨다. 최종보고서 3장 3·4절의 결합안을 서비스에 맞게 옮긴 것이다.
매출과 방문 비율의 순위 상관이 목적별로 0과 구별되지 않아(행정동 군집 구간 −0.10~+0.04) 매출 하위 조건은 저방문을 가려내지 못한다.

상권마다, 목적마다 저장하는 값
  a1    : 목적 적합도 A1 = (목적 점포 수 + k*μ) / (5개 목적 점포 합 + k)의 786곳 안 백분위(0~1).
          분자·분모 모두 2025년 4분기. 5개 목적 점포 합 = purpose_store_count / purpose_store_share (김건우 PR #10과 같은 기준).
          k는 베타-이항 적률추정(5개 목적 점포 합 30곳 이상인 상권으로 추정).
  n     : 목적 점포 수 (잡음 기준용)
  under : 20대 기준 생활이동 8개월 중 7개월 이상 관측 유입 < 기대 유입 (SERP-v1.2 under_months >= 7)
  inert : 관성 상권 (관측 유입 상위 20곳, 또는 상위 5% 중 관측/기대 > 3)
상권마다 저장하는 값
  top20 : 매출 상위 20곳 (늘 가던 곳)
  low   : 매출 하위 50% (v1 기준. v2에서는 판정에 쓰지 않고 참고로만 남긴다)

서비스 판정 (local_planning.hidden_fit): 선택한 목적 전부에서 under이고 inert가 아니며 n >= 5, a1 >= 0.5, 매출 상위 20곳이 아님.

결합안과 다른 점
  - 30분 도달률 필터(1단계)는 쓰지 않는다. 서비스의 이동 시간 거르기가 그 역할을 한다.
  - "회기역에서 가까운 20곳" 제외는 넣지 않았다. 출발지마다 달라지고 짧은 이동 시간에서는 후보가 전부 빠진다.
  - 매출 하위 4곳 보장과 MMR은 쓰지 않는다. 서비스는 숨은 상권을 한 칸만 넣고 후보 묶음에서 확률로 뽑는다.

실행: python scripts/build_hidden_area_pool.py [archive의 data/processed 경로]
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parents[1]
P = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / '_archive/2026-11-10/maximus-analysis-archive/data/processed'
OUT = ROOT / 'services/recommendation-api/app/assets/hidden_areas.json'
KEY = {'식사': 'food', '카페': 'cafe', '공부': 'study', '쇼핑': 'shopping', '여가문화': 'leisure'}
VERSION = 'serp_combined_v2_service_20261202'
SERP = ROOT / 'data/processed/serendipity_v1/serendipity_ranking_v1_2.csv'

r = pd.read_csv(P / 'commercial_area_purpose_features/official_area_purpose_latest_rankings.csv')
c = pd.read_csv(P / 'commercial_area_accessibility/commercial_area_candidates_25pct.csv')
d = r.merge(c[['area_code', 'store_count_total', 'sales_amount_total']], on='area_code')


def a1(x):
    # 분자와 분모를 같은 분기(2025 4분기)·같은 범위(5개 목적 점포)로 맞춘다. store_count_total은 4개 분기 합 × 전 업종이라 쓰지 않는다.
    n = x.purpose_store_count.fillna(0)
    N = (n / x.purpose_store_share.where(x.purpose_store_share > 0)).fillna(x.store_count_total / 4).clip(lower=1); m = N >= 30
    p = n[m] / N[m]; mu = n[m].sum() / N[m].sum()
    v = np.average((p - mu) ** 2, weights=N[m]) - mu * (1 - mu) * np.mean(1 / N[m])
    k = max(mu * (1 - mu) / max(v, 1e-9) - 1, 1.0)
    return (n + k * mu) / (N + k), k


areas = {str(a): dict(low=bool(l), top20=False, a1={}, n={}, under={}, inert={}) for a, l in zip(c.area_code, c.sales_amount_total.rank(pct=True) <= 0.5)}
for a in c.nlargest(20, 'sales_amount_total').area_code: areas[str(a)]['top20'] = True
ks = {}
for pu, x in d.groupby('purpose'):
    if pu not in KEY: continue
    A, k = a1(x); ks[KEY[pu]] = round(float(k), 1); pct = A.rank(pct=True)
    for code, pc, n in zip(x.area_code, pct, x.purpose_store_count.fillna(0)):
        areas[str(code)]['a1'][KEY[pu]] = round(float(pc), 4); areas[str(code)]['n'][KEY[pu]] = int(n)
serp = pd.read_csv(SERP, dtype={'area_code': str})
serp = serp[serp.age_grp.eq('20대') & serp.purpose.isin(list(KEY))]
for code, pu, um, inert in zip(serp.area_code, serp.purpose, serp.under_months, serp.inertia):
    if code in areas:
        areas[code]['under'][KEY[pu]] = bool(um >= 7); areas[code]['inert'][KEY[pu]] = bool(inert)
out = dict(criteria_version=VERSION, source='서울 생활이동 2025-12~2026-07 (SERP-v1.2, 20대), 서울시 상권분석서비스 2025년 4분기',
           rule='8개월 중 7개월 이상 기대보다 덜 방문(20대) · 관성 상권 아님 · 매출 상위 20곳 아님 · 목적 점포 5곳 이상 · A1 백분위 0.5 이상', k=ks, areas=areas)
OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
print(OUT, len(areas), 'k', ks, 'low', sum(a['low'] for a in areas.values()), 'top20', sum(a['top20'] for a in areas.values()))
for key in KEY.values():
    print(key, sum(1 for a in areas.values() if a['under'].get(key) and not a['inert'].get(key) and not a['top20'] and a['n'].get(key, 0) >= 5 and a['a1'].get(key, 0) >= .5))
