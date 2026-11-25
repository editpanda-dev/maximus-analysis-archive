"""숨은 상권 후보 자료 생성 (서비스 탐색 칸용).

장한별 `final_recommend.py`(2026-11-22)의 3·4단계 값을 상권 786곳 전체에 대해 계산해
추천 API가 읽는 `services/recommendation-api/app/assets/hidden_areas.json`으로 저장한다.

  a1   : 목적 적합도 A1 = (목적 점포 수 + k*서울 평균 비율) / (전체 점포 수 + k), k는 베타-이항 적률추정. 저장값은 786곳 안 백분위(0~1)
  n    : 목적 점포 수 (잡음 기준용)
  low  : 매출 하위 50% 여부 (덜 알려짐의 임시 대리값)
  top20: 매출 상위 20곳 여부 (늘 가던 곳)

원 방식과 다른 점 (2026-11-24 서비스 반영 결정)
  - 30분 도달률 필터(1단계)는 쓰지 않는다. 서비스의 이동 시간 거르기가 그 역할을 한다(세 대학 x 10·20·30분).
  - "회기역에서 가까운 20곳" 제외는 넣지 않았다. 출발지마다 달라지고 짧은 이동 시간에서는 후보가 전부 빠진다.
    팀 결정(늘 가던 곳을 OD 실제 유입으로 바꿀지)이 나면 이 스크립트에 추가한다.
  - MMR(5단계)은 쓰지 않는다. 서비스는 숨은 상권을 한 칸만 넣고 후보 묶음에서 확률로 뽑는다.

실행: python scripts/build_hidden_area_pool.py [archive의 data/processed 경로]
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parents[1]
P = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / '_archive/2026-11-10/maximus-analysis-archive/data/processed'
OUT = ROOT / 'services/recommendation-api/app/assets/hidden_areas.json'
KEY = {'식사': 'food', '카페': 'cafe', '공부': 'study', '쇼핑': 'shopping', '여가문화': 'leisure'}
VERSION = 'hanbyeol_v1_service_20261124'

r = pd.read_csv(P / 'commercial_area_purpose_features/official_area_purpose_latest_rankings.csv')
c = pd.read_csv(P / 'commercial_area_accessibility/commercial_area_candidates_25pct.csv')
d = r.merge(c[['area_code', 'store_count_total', 'sales_amount_total']], on='area_code')


def a1(x):
    n = x.purpose_store_count.fillna(0); N = x.store_count_total.clip(lower=1); m = N >= 30
    p = n[m] / N[m]; mu = n[m].sum() / N[m].sum()
    v = np.average((p - mu) ** 2, weights=N[m]) - mu * (1 - mu) * np.mean(1 / N[m])
    k = max(mu * (1 - mu) / max(v, 1e-9) - 1, 1.0)
    return (n + k * mu) / (N + k), k


areas = {str(a): dict(low=bool(l), top20=False, a1={}, n={}) for a, l in zip(c.area_code, c.sales_amount_total.rank(pct=True) <= 0.5)}
for a in c.nlargest(20, 'sales_amount_total').area_code: areas[str(a)]['top20'] = True
ks = {}
for pu, x in d.groupby('purpose'):
    if pu not in KEY: continue
    A, k = a1(x); ks[KEY[pu]] = round(float(k), 1); pct = A.rank(pct=True)
    for code, pc, n in zip(x.area_code, pct, x.purpose_store_count.fillna(0)):
        areas[str(code)]['a1'][KEY[pu]] = round(float(pc), 4); areas[str(code)]['n'][KEY[pu]] = int(n)
out = dict(criteria_version=VERSION, source='장한별 final_recommend.py (2026-11-22), 서울시 상권분석서비스 2025년 4분기',
           rule='매출 하위 50% · 매출 상위 20곳 아님 · 목적 점포 5곳 이상 · A1 백분위 0.5 이상', k=ks, areas=areas)
OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
print(OUT, len(areas), 'k', ks, 'low', sum(a['low'] for a in areas.values()), 'top20', sum(a['top20'] for a in areas.values()))
for key in KEY.values():
    print(key, sum(1 for a in areas.values() if a['low'] and not a['top20'] and a['n'].get(key, 0) >= 5 and a['a1'].get(key, 0) >= .5))
