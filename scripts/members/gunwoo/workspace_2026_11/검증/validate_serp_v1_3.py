"""SERP v1.3 + 결합안(출발 동 30분·규모 보정 쿼터) 적합성 검증 (2026-12-08).

1) 덜 간 달 판정의 시간 안정성: 앞 4달·뒤 4달 따로 '4달 중 3달 이상 덜 감'을 판정해 일치도(코헨 카파)를 절대·상대 기준으로 비교
2) 규모 편향: R·쿼터 기준과 점포수 순위상관, 상위 10 점포수 중앙값
3) 결합안 전후: 30분 안(출발 동 기준) 비율, 늘 가는 곳(동대문구 실제 유입 상위 10%) 섞임, 목적 점포 5개 미만 잡음, 서울 총매출 상위 10% 섞임
실행: ~/.venvs/maximus/bin/python 분석/검증/validate_serp_v1_3.py
"""
import io
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
E = ROOT / "데이터/가공/elastic_net"
REPO = ROOT / "maximus-analysis-archive"
ORIGIN = "1106089"


def git_csv(rev, path):
    b = subprocess.run(["git", "-C", str(REPO), "show", f"{rev}:{path}"], capture_output=True, check=True).stdout
    return pd.read_csv(io.BytesIO(b), dtype={"area_code": str})


def kappa(a, b):
    a, b = np.asarray(a, bool), np.asarray(b, bool)
    po = (a == b).mean()
    pe = a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean())
    return (po - pe) / (1 - pe) if pe < 1 else np.nan


m = pd.read_csv(E / "serp_v1_monthly_gap.csv", dtype={"area_code": str, "month": str})
m["rel"] = m.log_ratio - m.groupby(["purpose", "age_grp", "month"]).log_ratio.transform("median")
months = sorted(m.month.unique())
h1, h2 = months[:4], months[4:]
print("1) 덜 간 달 판정 안정성 (앞 4달 vs 뒤 4달, 3/4 이상 덜 감, 코헨 카파)")
rows = []
for (p, g), x in m.groupby(["purpose", "age_grp"]):
    r = {"목적": p, "연령": g}
    for col, lab in [("log_ratio", "절대"), ("rel", "상대")]:
        a = x[x.month.isin(h1)].groupby("area_code")[col].apply(lambda s: (s < 0).sum() >= 3)
        b = x[x.month.isin(h2)].groupby("area_code")[col].apply(lambda s: (s < 0).sum() >= 3)
        a, b = a.align(b, join="inner")
        r[f"{lab}_통과율"] = round(a.mean(), 2)
        r[f"{lab}_카파"] = round(kappa(a, b), 2)
    rows.append(r)
st = pd.DataFrame(rows)
print(st.to_string(index=False))

c = git_csv("12ebf44", "data/processed/commercial_area_accessibility/commercial_area_candidates_25pct.csv")
c = c[["area_code", "store_count_total", "sales_amount_total"]]
v12 = pd.read_csv(E / "serendipity_ranking_v1_2.csv", dtype={"area_code": str}).merge(c)
v13 = pd.read_csv(E / "serendipity_ranking_v1_3.csv", dtype={"area_code": str}).merge(c)
print("\n2) 규모 편향 (R–점포수 순위상관 / SERP 상위 10 점포수 중앙값)")
rows = []
for (p, g), x in v12.groupby(["purpose", "age_grp"]):
    y = v13[(v13.purpose == p) & (v13.age_grp == g)]
    rows.append({"목적": p, "연령": g,
                 "R상관_v12": round(x.relevance.corr(x.store_count_total, method="spearman"), 2),
                 "R상관_v13": round(y.relevance.corr(y.store_count_total, method="spearman"), 2),
                 "상위10점포_v12": int(x[x.mmr_rank <= 10].store_count_total.median()),
                 "상위10점포_v13": int(y[y.mmr_rank <= 10].store_count_total.median()),
                 "상위10실제유입순위_v12": int(x[x.mmr_rank <= 10].act.rank(pct=False).median()) if False else int(x.act.rank(ascending=False)[x.mmr_rank <= 10].median()),
                 "상위10실제유입순위_v13": int(y.act.rank(ascending=False)[y.mmr_rank <= 10].median())})
print(pd.DataFrame(rows).to_string(index=False))
sps = c.sales_amount_total / c.store_count_total.clip(lower=1)
band = pd.qcut(c.store_count_total.rank(method="first"), 5, labels=False)
q_old = c.sales_amount_total.rank(pct=True) <= 0.5
q_new = sps.groupby(band).rank(pct=True) <= 0.5
print(f"쿼터 '매출 하위 50%'와 점포수 순위상관: 총매출 기준 {pd.Series(q_old.astype(int)).corr(c.store_count_total, method='spearman'):.2f}"
      f" → 규모대 안 점포당 매출 기준 {pd.Series(q_new.astype(int)).corr(c.store_count_total, method='spearman'):.2f}")

print("\n3) 결합안 상위 10 (전 = HEAD: v1.2·동대문 평균 30분·총매출 쿼터, 후 = v1.3·이문1동 30분·규모 보정 쿼터)")
old = git_csv("HEAD", "data/processed/hidden_area_combined/hidden_area_combined_top10.csv")
new = pd.read_csv(REPO / "data/processed/hidden_area_combined/hidden_area_combined_top10.csv", dtype={"area_code": str})
tt = pd.read_csv(ROOT / "데이터/가공/od_eval/transit_time_origin_area.csv", dtype={"origin": str, "area_code": str})
tt = tt[tt.origin == ORIGIN].set_index("area_code").transit_min
act = v13[(v13.purpose == "식사") & (v13.age_grp == "전체")].set_index("area_code").act
busy = set(act[act.rank(pct=True) >= 0.9].index)
big = set(c.area_code[c.sales_amount_total.rank(pct=True) >= 0.9])
rows = []
for lab, t in [("전", old), ("후", new)]:
    t = t.merge(c, on="area_code", how="left")
    rows.append({"판": lab, "자리": len(t),
                 "이문1동_30분안": int((t.area_code.map(tt) <= 30).sum()),
                 "동대문_실제유입_상위10%": int(t.area_code.isin(busy).sum()),
                 "서울_총매출_상위10%": int(t.area_code.isin(big).sum()),
                 "목적점포5미만": int((t.목적점포수 < 5).sum()),
                 "점포수_중앙": int(t.store_count_total.median()),
                 "고유상권": t.area_code.nunique()})
print(pd.DataFrame(rows).to_string(index=False))
ov = sum(len(set(old[(old.연령 == a) & (old.목적 == p)].area_code) & set(new[(new.연령 == a) & (new.목적 == p)].area_code))
         for a in ["전체", "20대"] for p in old.목적.unique())
print("전후 겹침:", ov, "/", len(new))
