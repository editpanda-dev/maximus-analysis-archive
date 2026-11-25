"""동대문구 2030은 어떤 동네를 '예상보다 덜' 가나 (실제 공개 생활이동 OD, 2025-10-06~12).
- 단위: 출발 동(동대문구 15개 동) x 도착 동(상권이 있는 서울 211개 동), 같은 동 안의 이동 제외, 한 주 동안 한 번이라도 기록된 쌍만.
- 기대 이동(중력 모형): 포아송 회귀 log E[2030 이동] = 출발 동 고정효과 + b1 log 거리 + b2 log 도착 동 점포 수.
- 덜 감 = 도착 동별 (실제 합 / 기대 합). 1보다 작으면 거리와 규모에 비해 덜 감.
- 특징: 위 식에 도착 동의 상권 구성(표준화)을 더한 포아송 회귀의 계수, 도착 동 단위 묶음 부트스트랩 95% 구간.
- 또래 비교: 같은 쌍의 전체 이동 중 2030 비중 (log 전체 이동을 오프셋으로 둔 포아송).
사용: python od_gravity.py <od_origin_rows.csv.gz> <commercial_area_candidates_25pct.csv> <확장표.xlsx> <hidden_areas.json> <out_dir>"""
import sys, json, numpy as np, pandas as pd
odp, candp, xlsx, hidp, OUT = sys.argv[1:6]
rng = np.random.default_rng(11)
od = pd.read_csv(odp, dtype={'o_admdong_cd': str, 'd_admdong_cd': str})
c = pd.read_csv(candp, dtype={'primary_admin_code': str, 'area_code': str})
x = pd.read_excel(xlsx, sheet_name='상권분석786', dtype={'상권 코드': str}).set_index('상권 코드')
H = json.load(open(hidp, encoding='utf-8'))['areas']
P = ['식사', '카페', '쇼핑', '공부', '여가문화', '생활서비스']
c = c.join(x[['20대 유동인구 비중', '공식 프랜차이즈 점포 비중', '점포 중심 400m 내 철도 역사 ID 수', '21~24시 유동인구 비중', '총 추정 유동인구']], on='area_code')
c['hidden_any'] = [any(H.get(a, {}).get('low', False) and not H[a]['top20'] and H[a]['n'].get(k, 0) >= 5 and H[a]['a1'].get(k, 0) >= .5 for k in ('food', 'cafe', 'study', 'shopping', 'leisure')) if a in H else False for a in c.area_code]
w = c.store_count_total.clip(lower=1)
g = c.assign(w=w).groupby('primary_admin_code')
D = pd.DataFrame({'동': g.primary_admin_name.first(), '구': g.primary_district_name.first(), '상권 수': g.size(), '점포 수': g.store_count_total.sum(), '매출': g.sales_amount_total.sum(),
                  **{f'{p} 비중': g.apply(lambda t, p=p: t[f'store_{p}'].sum() / t.store_count_total.sum()) for p in P},
                  '전통시장 비중': g.apply(lambda t: t.store_count_total[t.area_type_name == '전통시장'].sum() / t.store_count_total.sum()),
                  **{k: g.apply(lambda t, k=k: np.average(t[k], weights=t.w)) for k in ['20대 유동인구 비중', '공식 프랜차이즈 점포 비중', '점포 중심 400m 내 철도 역사 ID 수', '21~24시 유동인구 비중']},
                  '유동인구': g['총 추정 유동인구'].sum(), '숨은 상권 후보 수': g.hidden_any.sum()})
D['점포당 매출(log)'] = np.log(D['매출'] / D['점포 수'])
od = od[od.d_admdong_cd.isin(D.index) & (od.o_admdong_cd != od.d_admdong_cd)]
od['weekend'] = od.date.isin(['2025-10-11', '2025-10-12'])

def pairs(sub):
    t = sub.assign(wd=sub.move_dist * sub.total_cnt).groupby(['o_admdong_cd', 'd_admdong_cd']).agg(y=('2030_cnt', 'sum'), y4050=('4050_cnt', 'sum'), tot=('total_cnt', 'sum'), wd=('wd', 'sum'))
    t['dist'] = (t.wd / t.tot).clip(lower=300); return t.reset_index()

def poisson(X, y, off=None, it=60):
    b = np.zeros(X.shape[1]); b[0] = np.log(y.mean() + 1e-9) if off is None else np.log(y.sum() / np.exp(off).sum())
    o = 0 if off is None else off
    for _ in range(it):
        eta = np.clip(X @ b + o, -30, 30); mu = np.exp(eta); W = mu; z = eta - o + (y - mu) / np.maximum(mu, 1e-9)
        A = X.T @ (X * W[:, None]) + 1e-6 * np.eye(X.shape[1]); nb = np.linalg.solve(A, X.T @ (W * z))
        if np.max(np.abs(nb - b)) < 1e-8: b = nb; break
        b = nb
    return b

FEAT = [f'{p} 비중' for p in ['식사', '카페', '쇼핑', '공부', '여가문화']] + ['전통시장 비중', '20대 유동인구 비중', '공식 프랜차이즈 점포 비중', '점포 중심 400m 내 철도 역사 ID 수', '21~24시 유동인구 비중', '점포당 매출(log)']
Z = (D[FEAT] - D[FEAT].mean()) / D[FEAT].std()

def design(t, feats=True):
    O = pd.get_dummies(t.o_admdong_cd).to_numpy(float)
    base = np.column_stack([O, np.log(t.dist), np.log(D.loc[t.d_admdong_cd, '점포 수'].to_numpy())])
    return np.column_stack([base, Z.loc[t.d_admdong_cd].to_numpy()]) if feats else base

def analyze(t, label, boot=400):
    out = {}
    Xb = design(t, False); bb = poisson(Xb, t.y.to_numpy()); mu = np.exp(Xb @ bb)
    R = pd.DataFrame({'d': t.d_admdong_cd, 'y': t.y, 'mu': mu}).groupby('d').sum(); R['덜감'] = R.y / R.mu
    out['중력 모형'] = {'log 거리 계수': round(float(bb[-2]), 3), 'log 점포 수 계수': round(float(bb[-1]), 3)}
    X = design(t); b = poisson(X, t.y.to_numpy()); k = len(FEAT)
    Xs = design(t)  # 또래 비교: 오프셋 log 전체 이동
    bs = poisson(Xs, t.y.to_numpy(), off=np.log(t.tot.to_numpy()))
    dl = t.d_admdong_cd.to_numpy(); ud = np.unique(dl); idx = {d: np.where(dl == d)[0] for d in ud}; B1, B2 = [], []
    for _ in range(boot):
        s = np.concatenate([idx[d] for d in rng.choice(ud, len(ud))]); B1.append(poisson(X[s], t.y.to_numpy()[s], it=30)[-k:]); B2.append(poisson(Xs[s], t.y.to_numpy()[s], off=np.log(t.tot.to_numpy()[s]), it=30)[-k:])
    B1, B2 = np.array(B1), np.array(B2)
    def tab(bv, Bv):
        r = {}
        for i, f in enumerate(FEAT):
            lo, hi = np.quantile(Bv[:, i], [.025, .975]); r[f] = {'1 SD당 배수': round(float(np.exp(bv[-k + i])), 3), '95% 구간': [round(float(np.exp(lo)), 3), round(float(np.exp(hi)), 3)], '0 포함': bool(lo <= 0 <= hi)}
        return r
    out['특징 (거리 · 규모 · 출발 동을 맞춘 뒤 2030 이동이 몇 배)'] = tab(b, B1)
    out['또래 비교 (같은 쌍의 전체 이동 중 2030 비중이 몇 배)'] = tab(bs, B2)
    return out, R

t_all = pairs(od); t_we = pairs(od[od.weekend]); t_wd = pairs(od[~od.weekend])
res = {'주의': '실제 공개 생활이동 OD(동대문구 출발, 2025-10-06~12). 이동 목적 구분 없음(통근·통학 포함). 동 단위.',
       '자료': {'쌍': len(t_all), '출발 동': int(t_all.o_admdong_cd.nunique()), '도착 동': int(t_all.d_admdong_cd.nunique()), '2030 이동 합': round(float(t_all.y.sum()))}}
for lab, t in (('주말', t_we), ('전체', t_all)):
    r, R = analyze(t, lab); res[lab] = r
    if lab == '주말': RW = R
    else: RA = R
_, RD = analyze(t_wd, '평일', boot=0) if False else (None, None)
Xb = design(t_wd, False); bb = poisson(Xb, t_wd.y.to_numpy()); RD = pd.DataFrame({'d': t_wd.d_admdong_cd, 'y': t_wd.y, 'mu': np.exp(Xb @ bb)}).groupby('d').sum(); RD['덜감'] = RD.y / RD.mu
J = D.join(RW['덜감'].rename('덜감_주말')).join(RD['덜감'].rename('덜감_평일')).join(RA[['y', 'mu']].rename(columns={'y': '실제 2030', 'mu': '기대 2030'})).dropna(subset=['덜감_주말', '덜감_평일'])
sp = lambda a, b: round(float(pd.Series(a).rank().corr(pd.Series(b).rank())), 3)
def boot_sp(a, b, n=2000):
    a, b = np.asarray(a), np.asarray(b); v = [sp(a[i], b[i]) for i in (rng.integers(0, len(a), len(a)) for _ in range(n))]; return [round(float(np.quantile(v, .025)), 3), round(float(np.quantile(v, .975)), 3)]
J['log 덜감_주말'] = np.log(J.덜감_주말.clip(lower=.01))
res['안정성'] = {'평일과 주말의 덜 감 순위 상관': sp(J.덜감_평일, J.덜감_주말), '95% 구간': boot_sp(J.덜감_평일, J.덜감_주말), '동 수': len(J)}
res['매출 기준과의 관계'] = {'점포당 매출과 덜 감(주말)의 순위 상관': sp(J['점포당 매출(log)'], J.덜감_주말), '95% 구간': boot_sp(J['점포당 매출(log)'], J.덜감_주말),
    '숨은 상권 후보가 있는 동의 덜 감 중앙값': round(float(J.덜감_주말[J['숨은 상권 후보 수'] > 0].median()), 3), '없는 동': round(float(J.덜감_주말[J['숨은 상권 후보 수'] == 0].median()), 3),
    '숨은 상권 후보 수와 덜 감의 순위 상관': sp(J['숨은 상권 후보 수'] / J['상권 수'], J.덜감_주말)}
J['거리(km)'] = (t_we.groupby('d_admdong_cd').apply(lambda s: np.average(s.dist, weights=s.tot)) / 1000).reindex(J.index)
keep = ['동', '구', '상권 수', '점포 수', '덜감_주말', '덜감_평일', '거리(km)', '카페 비중', '쇼핑 비중', '전통시장 비중', '20대 유동인구 비중', '숨은 상권 후보 수']
L = J[J['점포 수'] >= 300].sort_values('덜감_주말')
res['덜 가는 동 (주말, 점포 300곳 이상)'] = L.head(12)[keep].round(3).to_dict('records')
res['예상보다 더 가는 동'] = L.tail(8)[keep].round(3).to_dict('records')
J[keep + ['실제 2030', '기대 2030']].round(4).to_csv(f'{OUT}/dong_less_visited.csv', encoding='utf-8-sig')
json.dump(res, open(f'{OUT}/od_gravity.json', 'w'), ensure_ascii=False, indent=1); print(json.dumps(res, ensure_ascii=False, indent=1))
