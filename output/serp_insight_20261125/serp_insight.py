"""SERP-v1(김건우, PR #8)로 본 '동대문구 20대가 덜 가는 상권'의 특징 (실제 공개 생활이동, 2025-12~2026-07).
- peer_ratio = 동대문구민 실제 유입 ÷ 비슷한 조건의 다른 서울 출발동 120곳으로 학습한 예상 유입. 1 미만 = 덜 감.
- 분석 단위: 상권 x 목적, 20대. 예상 유입 100명 이상만(작은 상권 잡음 제외), 관광특구 제외.
- 1) 안정성: 앞 4달과 뒤 4달 log 비율의 순위 상관
- 2) 매출 기준과의 관계: 순위 상관, 숨은 상권 칸(매출 기준) 후보와 SERP 자격 후보의 겹침
- 3) 특징: log peer_ratio ~ 표준화한 상권 특징 (목적 고정효과), 상권 단위 부트스트랩 95% 구간
사용: python serp_insight.py <serendipity_ranking_v1_2.csv> <serp_v1_monthly_gap.csv> <area_review_table_v1.csv> <candidates_25pct.csv> <확장표.xlsx> <hidden_areas.json> <out_dir>"""
import sys, json, numpy as np, pandas as pd
rp, mp, ap, cp, xp, hp, OUT = sys.argv[1:8]
rng = np.random.default_rng(5)
r = pd.read_csv(rp, dtype={'area_code': str}); m = pd.read_csv(mp, dtype={'area_code': str}); a = pd.read_csv(ap, dtype={'area_code': str}).set_index('area_code')
c = pd.read_csv(cp, dtype={'area_code': str}).set_index('area_code'); x = pd.read_excel(xp, sheet_name='상권분석786', dtype={'상권 코드': str}).set_index('상권 코드')
H = json.load(open(hp, encoding='utf-8'))['areas']; PK = {'식사': 'food', '카페': 'cafe', '공부': 'study', '쇼핑': 'shopping', '여가문화': 'leisure'}
sp = lambda u, v: float(pd.Series(np.asarray(u, float)).rank().corr(pd.Series(np.asarray(v, float)).rank()))
def bsp(u, v, n=2000):
    u, v = np.asarray(u, float), np.asarray(v, float); s = [sp(u[i], v[i]) for i in (rng.integers(0, len(u), len(u)) for _ in range(n))]; return [round(float(np.quantile(s, q)), 3) for q in (.025, .975)]
d = r[(r.age_grp == '20대') & (r.area_type_name != '관광특구') & (r.exp >= 100)].copy()
d['lr'] = np.log(d.peer_ratio)
res = {'주의': '실제 공개 생활이동(동대문구 출발, 2025-12~2026-07) · SERP-v1(김건우, PR #8) 값 사용 · 이동 목적은 도착 시간대로 대신함', '분석 행': len(d), '상권 수': int(d.area_code.nunique())}
# 1) 안정성
mm = m[m.age_grp == '20대'].assign(h=lambda t: np.where(t.month <= 202603, 'a', 'b')).groupby(['purpose', 'area_code', 'h']).log_ratio.mean().unstack().dropna()
mm = mm[mm.index.get_level_values(1).isin(d.area_code)]
res['안정성: 앞 4달 대 뒤 4달 순위 상관'] = {p: round(sp(g.a, g.b), 3) for p, g in mm.groupby(level=0)}
# 2) 매출 기준과의 관계
d['sales'] = c.sales_amount_total.reindex(d.area_code).to_numpy(); d['stores'] = c.store_count_total.reindex(d.area_code).to_numpy()
d['sps'] = np.log(d.sales.clip(lower=1) / d.stores.clip(lower=1))
d['hid_rule'] = [bool(h.get('low')) and not h.get('top20') and h['n'].get(PK[p], 0) >= 5 and h['a1'].get(PK[p], 0) >= .5 if (h := H.get(a_)) else False for a_, p in zip(d.area_code, d.purpose)]
d['serp_ok'] = (d.peer_ratio < 1) & (d.under_months >= 7) & (~d.inertia)
rel = {}
for p, g in d.groupby('purpose'):
    rel[p] = {'매출과 peer_ratio 순위 상관': round(sp(np.log(g.sales.clip(lower=1)), g.peer_ratio), 3), '95% 구간': bsp(np.log(g.sales.clip(lower=1)), g.peer_ratio),
              '매출 기준 후보 중 실제로 덜 가는 곳(SERP 자격) 비율': round(float(g.serp_ok[g.hid_rule].mean()), 3), '매출 기준이 아닌 곳 중 비율': round(float(g.serp_ok[~g.hid_rule].mean()), 3),
              '매출 기준 후보 수': int(g.hid_rule.sum())}
res['매출 기준과의 관계 (목적별)'] = rel
allp = d; res['매출 기준과의 관계 (전체)'] = {'순위 상관': round(sp(np.log(allp.sales.clip(lower=1)), allp.peer_ratio), 3), '95% 구간': bsp(np.log(allp.sales.clip(lower=1)), allp.peer_ratio),
    '매출 기준 후보 중 SERP 자격 비율': round(float(allp.serp_ok[allp.hid_rule].mean()), 3), '그 밖': round(float(allp.serp_ok[~allp.hid_rule].mean()), 3)}
# 3) 특징
F = {'거리 km': d.dist_km.to_numpy(), '대중교통 분': d.transit_min.to_numpy(),
     '동대문구 안': (d.primary_district_name == '동대문구').astype(float).to_numpy(),
     '전통시장': (d.area_type_name == '전통시장').astype(float).to_numpy(), '발달상권': (d.area_type_name == '발달상권').astype(float).to_numpy(),
     'log 점포 수': np.log(d.stores.clip(lower=1)).to_numpy(), '점포당 매출(log)': d.sps.to_numpy(),
     '목적 점포 비율(백분위)': d.path_pct.to_numpy(),
     '20대 유동인구 비중': x['20대 유동인구 비중'].reindex(d.area_code).to_numpy(), '프랜차이즈 비중': x['공식 프랜차이즈 점포 비중'].reindex(d.area_code).to_numpy(),
     '400m 내 역 수': x['점포 중심 400m 내 철도 역사 ID 수'].reindex(d.area_code).to_numpy(), '21~24시 유동인구 비중': x['21~24시 유동인구 비중'].reindex(d.area_code).to_numpy()}
X = pd.DataFrame(F); ok = X.notna().all(1).to_numpy(); X = X[ok]; Y = d.lr.to_numpy()[ok]; A = d.area_code.to_numpy()[ok]; P = d.purpose.to_numpy()[ok]
Xs = (X - X.mean()) / X.std(); PD = pd.get_dummies(P).to_numpy(float)
M = np.column_stack([PD, Xs.to_numpy()]); b = np.linalg.lstsq(M, Y, rcond=None)[0]; k = Xs.shape[1]
ua = np.unique(A); idx = {u: np.where(A == u)[0] for u in ua}; B = []
for _ in range(1000):
    s = np.concatenate([idx[u] for u in rng.choice(ua, len(ua))]); B.append(np.linalg.lstsq(M[s], Y[s], rcond=None)[0][-k:])
B = np.array(B); r2 = 1 - ((Y - M @ b) ** 2).sum() / ((Y - Y.mean()) ** 2).sum()
res['특징 (1 SD 높을 때 peer_ratio가 몇 배, 목적 고정)'] = {f: {'배수': round(float(np.exp(b[-k + i])), 3), '95% 구간': [round(float(np.exp(np.quantile(B[:, i], q))), 3) for q in (.025, .975)]} for i, f in enumerate(Xs.columns)}
res['특징 모형 설명력 R2'] = round(float(r2), 3); res['특징 행'] = int(ok.sum())
# 리뷰 (식사만)
g = d[d.purpose == '식사'].copy(); RV = ['store_pop_top3_pct', 'low_review_share', 'revisit_share', 'share_느좋', 'share_가성비 혼밥', 'share_단체 회식', 'hidden_share']
g = g.join(a[RV], on='area_code').dropna(subset=RV)
g = g[a.reindex(g.area_code).usable_stores.to_numpy() >= 10]
res['리뷰 지표와 peer_ratio 순위 상관 (식사, 20대, 리뷰 가게 10곳 이상)'] = {v: {'상관': round(sp(g[v], g.peer_ratio), 3), '95% 구간': bsp(g[v], g.peer_ratio)} for v in RV}
res['리뷰 분석 상권 수'] = len(g)
# 덜 가는 정도 구간별 거리
d['band'] = pd.cut(d.dist_km, [0, 3, 6, 9, 13])
res['거리 구간별 peer_ratio 중앙값'] = {str(k_): round(float(v), 3) for k_, v in d.groupby('band', observed=True).peer_ratio.median().items()}
res['동대문구 안 / 밖 중앙값'] = [round(float(d.peer_ratio[d.primary_district_name == '동대문구'].median()), 3), round(float(d.peer_ratio[d.primary_district_name != '동대문구'].median()), 3)]
# 예시: 목적 점포 비율 상위 30% + SERP 자격, 목적별 3곳
ex = {}
for p, gg in d[(d.path_pct >= .7) & d.serp_ok].groupby('purpose'):
    ex[p] = gg.sort_values('peer_ratio')[['area_name', 'primary_district_name', 'area_type_name', 'peer_ratio', 'under_months', 'transit_min']].head(4).round(2).to_dict('records')
res['예시: 목적에 맞는데 덜 가는 상권'] = ex
json.dump(res, open(f'{OUT}/serp_insight.json', 'w'), ensure_ascii=False, indent=1); print(json.dumps(res, ensure_ascii=False, indent=1))
