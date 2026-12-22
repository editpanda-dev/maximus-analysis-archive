"""리뷰 본문 방문 목적 신호를 태그 모형에 넣었을 때의 효과 (12-11).

비교 피처 (eval_tags_pooled.features 기준)
  v3        현행 학습 피처: Jev 원자 판단 + 전체 기준 칩 순위 + 프랜차이즈
  v3+본문   + 리뷰 본문 목적·동행 언급 비율(review_purpose_signals_v0), 전체 순위로 변환
  v3+본문+칩 + 방문 정보 칩(회식·연인·데이트·친구·가족·혼자·지인동료) 비율
평가
  1) 학습 라벨(1~5회차 건우 + 팀) 가게 단위 5겹 CV, 로지스틱(현행 C)
  2) 감사 150곳: 감사 가게를 뺀 학습 라벨로 적합 → 감사 라벨 예측 (태그별 n≈30이라 방향만)
단체 회식은 현행이 규칙 점수라 1)에서 빠진다(학습 라벨 기준 미달). 2)에서만 본다.
실행: ~/.venvs/maximus/bin/python 분석/eval_tags_purpose_signals_v0.py
출력: 데이터/검토/store_level/purpose_signals_model_v0.csv
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).parent))
from build_tags_v5 import labels_with_r5  # noqa: E402
from eval_tags_pooled import C, features  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "데이터/가공/store_level"
AUDIT = ROOT / "데이터/검토/store_level/tag_audit_v6/audit_answers_all150_20261210.csv"
OUT = ROOT / "데이터/검토/store_level/purpose_signals_model_v0.csv"
MIN_EACH = 15


def signal_sets(base):
    s = pd.read_csv(STORE / "review_purpose_signals_v0.csv", index_col="store_id").reindex(base.index)
    rate = [c for c in s if c.endswith("_비율")]
    text = [c for c in rate if not c.startswith("칩_")]
    chip = [c for c in rate if c.startswith("칩_")]
    pct = s[rate].rank(pct=True).fillna(0.5)
    return {"v3": base,
            "v3+본문": pd.concat([base, pct[text].add_prefix("txt_")], axis=1),
            "v3+본문+칩": pd.concat([base, pct[text + chip].add_prefix("txt_")], axis=1)}


def fit(X, ids, y):
    return LogisticRegression(C=C, max_iter=5000).fit(X.loc[ids], y)


def main():
    sets, _ = features()
    sets = signal_sets(sets["v3"])
    lab = labels_with_r5()
    lab = lab[lab.store_id.isin(sets["v3"].index)]
    audit = pd.read_csv(AUDIT, encoding="utf-8-sig").dropna(subset=["y"])
    audit = audit[audit.store_id.isin(sets["v3"].index)]
    rows = []
    for tag, g in lab.groupby("tag"):
        if min(g.y.sum(), (1 - g.y).sum()) < MIN_EACH:
            continue
        for name, X in sets.items():
            p = pd.Series(np.nan, index=g.index)
            for tr, te in GroupKFold(5).split(g, groups=g.store_id):
                p.iloc[te] = fit(X, g.store_id.iloc[tr], g.y.iloc[tr]).predict_proba(X.loc[g.store_id.iloc[te]])[:, 1]
            rows.append({"평가": "학습 라벨 CV", "tag": tag, "피처": name, "n": len(g), "AUC": roc_auc_score(g.y, p)})
    for tag, a in audit.groupby("tag"):
        g = lab[(lab.tag == tag) & ~lab.store_id.isin(audit.store_id)]
        if g.y.nunique() < 2 or a.y.nunique() < 2:
            continue
        for name, X in sets.items():
            p = fit(X, g.store_id, g.y).predict_proba(X.loc[a.store_id])[:, 1]
            rows.append({"평가": "감사 150", "tag": tag, "피처": name, "n": len(a), "AUC": roc_auc_score(a.y, p)})
        rows.append({"평가": "감사 150", "tag": tag, "피처": "현행 점수(score)", "n": len(a), "AUC": roc_auc_score(a.y, a.score)})
    res = pd.DataFrame(rows)
    res.to_csv(OUT, index=False, encoding="utf-8-sig")
    for k, r in res.groupby("평가"):
        print(f"\n[{k}] AUC")
        print(r.pivot_table(index=["tag", "n"], columns="피처", values="AUC").round(3).to_string())


if __name__ == "__main__":
    main()
