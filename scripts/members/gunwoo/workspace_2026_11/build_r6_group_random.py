# -*- coding: utf-8 -*-
"""6회차 라벨 후보: 단체 회식 기준선 검증용 층화 무작위 30곳 (2026-11-25).

5회차 단체 라벨 44곳은 단체 후보 위주로 뽑아서(예 59%), 서울 식당 중 단체 회식 가게가 몇 %인지,
v5.1 기준선(해당 = 점수 ≥ 0.65 & 50㎡, 아님 ≤ 0.4)이 맞는지 알 수 없었다.
v5.1 판정 세 층(해당 / 애매 / 아님)에서 10곳씩 무작위로 뽑는다. 층마다 모집단 수를 같이 남겨,
라벨이 모이면 층별 정밀도와 가중 유병률(서울 식당 중 단체 회식 비율)을 계산한다.
묻는 것: 단체 회식, 감성 모임 (둘은 배타. 모델 판정은 가린다)
대상: v5.1 태그 대상 24,370곳 중 제외 표시 아님, 이전 회차·팀 라벨 가게 아님
출력: 데이터/검토/store_level/label_pages/main/candidates_r6.json (id = "r6:<store_id>")
실행: ~/.venvs/maximus/bin/python 분석/build_r6_group_random.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from build_label_round import ROOT, SEED, area_features, evidence, load, store_features  # noqa: E402
from build_r5_group import GROUP_DESC, MOIM_DESC, TEAM  # noqa: E402

PAGES = ROOT / "데이터/검토/store_level/label_pages/main"
OUT = PAGES / "candidates_r6.json"
V51 = ROOT / "데이터/가공/store_level/store_tags_v5_1.csv"
G, PER = "단체 회식", 10


def main():
    rng = np.random.default_rng(SEED + 625)
    v = pd.read_csv(V51, keep_default_na=False, index_col=0)
    d = load()
    meta, n, pct_cat, _, _, _ = store_features(d, min_n=10)
    area = area_features(meta)

    seen = {s.get("store_id", s["id"]).split(":", 1)[-1] if s["id"].startswith("r5retest") else s.get("store_id", s["id"])
            for p in PAGES.glob("candidates*.json") if p != OUT for s in json.loads(p.read_text())["stores"]}
    seen |= {s["id"] for s in json.loads(TEAM.read_text())["stores"]}
    ok = v.index.isin(meta.index) & ~v.index.isin(seen) & (v.excluded.astype(str) == "False")
    state = np.where(v.tags.str.contains(G), "해당", np.where(v.ambiguous.str.contains(G), "애매", "아님"))
    state = pd.Series(state, index=v.index)
    pop = state[v.excluded.astype(str) == "False"].value_counts().to_dict()

    n_by = pd.Series(n, index=meta.index)
    stores = []
    for st in ["해당", "애매", "아님"]:
        pool = v.index[ok & (state == st)]
        for sid in rng.choice(pool, size=PER, replace=False):
            r = v.loc[sid]
            chips, snippets = evidence(d, meta, sid, n_by[sid], pct_cat)
            a = area.area_m2.get(sid)
            stores.append({
                "id": f"r6:{sid}", "store_id": sid, "kind": "group_random", "stratum": st,
                "name": r.store_name, "naver_name": meta.at[sid, "naver_place_name"], "area": meta.at[sid, "area_name"],
                "category": r.category, "naver_reviews": int(float(meta.at[sid, "naver_review_total"] or 0)),
                "collected": int(n_by[sid]), "place_url": f"https://m.place.naver.com/restaurant/{meta.at[sid, 'place_id']}/home",
                "area_m2": None if pd.isna(a) else round(float(a)),
                "lic_uptae": None if pd.isna(area.lic_uptae.get(sid)) else area.lic_uptae.get(sid),
                "rep_menu": r.rep_menu, "signature_menu": r.signature_menu, "flags": r["flags"],
                "chips": chips, "snippets": snippets, "ask": [G, "감성 모임"],
                "claims": [{"tag": G, "claim": None}, {"tag": "감성 모임", "claim": None}],
                "model": {"p_group": float(r[f"p_{G}"]), "group_score": float(r.group_score)},
            })
    stores = [stores[i] for i in rng.permutation(len(stores))]
    out = {"round": 6, "mode": "confirm", "population": pop,
           "tags": [{"name": G, "desc": GROUP_DESC}, {"name": "감성 모임", "desc": MOIM_DESC}], "stores": stores}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"6회차 {len(stores)}곳 → {OUT}\n모집단 {pop}")
    for s in stores:
        print(f"  [{s['stratum']}] {s['name']} | {s['category']} | {s['area_m2']}㎡ | p {s['model']['p_group']:.2f}")


if __name__ == "__main__":
    main()
