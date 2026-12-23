"""기존 모델에 리뷰 단어(TF-IDF)를 합치면 정말 더 정확한지, 저장된 예측으로 짝지어 비교한다. 새 학습은 없다.

실행: ~/.venvs/maximus/bin/python 분석/eval_combined_vs_base_v0.py <카페 라벨.csv>
출력: 데이터/검토/combined_vs_base_v0/ 의 dining.csv, cafe.csv (태그별·평균 수치만. 점포·본문 없음)

지표(모두 '결합 - 비교 대상')
  AUC         순서를 얼마나 잘 매기나
  맞다/아니다  확률 0.5 기준 정확도(식사). 카페는 태그를 붙였나로 본다
  같은 수     비교 대상이 붙인 수만큼 결합 점수 상위에도 붙였을 때 맞은 수
구간은 가게를 다시 뽑는 짝지은 부트스트랩 95%다. 같은 수 비교에서 붙인 태그는 원래 표본에서 한 번 정하고 고정한다.

배포 점수(v6)는 교차검증 가게의 라벨을 이미 배웠다. 그래서 배포 점수와의 비교는 학습에 없던 감사 가게에서만 한다.
"""
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from review_filter import ROOT

REVIEW = ROOT / "데이터/검토"
OUT = REVIEW / "combined_vs_base_v0"
DRAWS = 2000


def top(score, k):
    """점수 상위 k곳만 True."""
    chosen = np.zeros(len(score), bool)
    chosen[np.argsort(-np.asarray(score), kind="stable")[:k]] = True
    return chosen


def compare(rows, draws=DRAWS):
    """rows: tag, store_id, y, base, new, base_yes, new_yes, base_tag, new_tag. 태그별과 태그 평균의 차이와 구간."""
    rows = rows.reset_index(drop=True)
    y, tags = rows.y.to_numpy(bool), rows.tag.unique()
    index = [np.flatnonzero(rows.tag.eq(t)) for t in tags]
    stores, code = np.unique(rows.store_id, return_inverse=True)
    column = {c: rows[c].to_numpy() for c in ("base", "new", "base_yes", "new_yes", "base_tag", "new_tag")}

    def measure(weight):
        out = np.full((len(tags), 6), np.nan)
        for i, at in enumerate(index):
            w, t = weight[at], y[at]
            if w.sum() == 0:
                continue
            if 0 < w[t].sum() < w.sum():
                out[i, :2] = [roc_auc_score(t, column[c][at], sample_weight=w) for c in ("base", "new")]
            out[i, 2:4] = [np.average(column[c][at] == t, weights=w) for c in ("base_yes", "new_yes")]
            out[i, 4:] = [(w * (column[c][at] & t)).sum() for c in ("base_tag", "new_tag")]
        mean = np.append(np.nanmean(out[:, :4], axis=0), out[:, 4:].sum(axis=0))
        return np.vstack([out, mean])

    rng = np.random.default_rng(0)
    point = measure(np.ones(len(rows)))
    boot = np.array([measure(np.bincount(rng.integers(0, len(stores), len(stores)), minlength=len(stores))[code].astype(float))
                     for _ in range(draws)])
    table = pd.DataFrame({"tag": [*tags, "평균(같은 수는 합계)"], "n": [*map(len, index), len(rows)],
                          "해당": [*(int(y[at].sum()) for at in index), int(y.sum())]})
    for j, name in enumerate(["AUC", "정확도", "같은 수 맞음"]):
        diff = boot[:, :, 2 * j + 1] - boot[:, :, 2 * j]
        table[f"{name} 기존"], table[f"{name} 결합"] = point[:, 2 * j], point[:, 2 * j + 1]
        table[f"{name} 차이"] = point[:, 2 * j + 1] - point[:, 2 * j]
        table[f"{name} 하한"], table[f"{name} 상한"] = np.nanpercentile(diff, [2.5, 97.5], axis=0)
    for name, c in (("기존", "base_tag"), ("결합", "new_tag")):
        table[f"붙인 수 {name}"] = [*(int(column[c][at].sum()) for at in index), int(column[c].sum())]
    return table


def dining():
    pred = pd.read_csv(REVIEW / "store_level/tag_review_text_v0_pred.csv")
    wide = pred.pivot(index=["평가", "tag", "store_id", "y"], columns="방법", values="logit").reset_index()
    key = pd.read_csv(REVIEW / "store_level/tag_audit_v6/audit_answers_all150_20261210.csv")[["store_id", "tag", "stratum", "score"]]
    audit = wide.loc[wide["평가"].eq("감사 150")].merge(key, on=["store_id", "tag"], validate="1:1")
    sure = np.log(0.7 / 0.3)
    tables = []
    for label, data, base, tagged in [
        ("교차검증: 기존 신호", wide.loc[wide["평가"].ne("감사 150")], lambda d: d["현행"], lambda d: d["현행"] > sure),
        ("감사: 기존 신호", audit, lambda d: d["현행"], lambda d: d["현행"] > sure),
        ("감사: 배포 점수 v6", audit, lambda d: d.score - 0.5, lambda d: d.stratum.eq("confirmed")),
    ]:
        rows = data[["tag", "store_id", "y"]].assign(base=base(data), new=data["현행+단어"])
        rows["base_yes"], rows["new_yes"], rows["base_tag"] = rows.base > 0, rows.new > 0, tagged(data)
        rows["new_tag"] = False
        for _, g in rows.groupby("tag"):
            rows.loc[g.index, "new_tag"] = top(g.new, int(g.base_tag.sum()))
        tables.append(compare(rows).assign(비교=label))
    return pd.concat(tables)


def cafe(path):
    from eval_cafe_tags_review_text_v0 import OUT as CAFE, SCORES, STAY, TAGS, load

    rule, assigned, _ = load()
    text = pd.read_csv(SCORES).set_index("store_id").reindex(rule.index)
    labels = pd.read_csv(CAFE / "eval_sample_key.csv").merge(pd.read_csv(path, keep_default_na=False), on="item_id", validate="1:1").set_index("store_id")
    sample, everyone = [], []
    for tag in TAGS:
        known = labels.loc[labels[tag].isin(["해당", "아님"])]
        y = known[tag].eq("해당")
        if f"단어_{tag}" not in text or min(y.sum(), (~y).sum()) < 5:
            continue
        base = rule[f"score_{tag}"].where(~(rule.takeout.astype(str).eq("True") & (tag in STAY)), 0).rank(pct=True)
        new = (base + text[f"단어_{tag}"].rank(pct=True)) / 2
        picked = pd.Series(top(new, int(assigned[tag].sum())), index=rule.index)  # 전체 카페에서 같은 수
        rows = pd.DataFrame({"tag": tag, "store_id": known.index, "y": y.to_numpy(), "base": base[known.index].to_numpy(),
                             "new": new[known.index].to_numpy(), "base_tag": assigned.loc[known.index, tag].to_numpy()})
        for out, chosen in ((sample, top(rows.new, int(rows.base_tag.sum()))), (everyone, picked[known.index].to_numpy())):
            out.append(rows.assign(new_tag=chosen, base_yes=rows.base_tag, new_yes=chosen))
    return pd.concat([compare(pd.concat(sample)).assign(비교="카페: 표본 안에서 같은 수"),
                      compare(pd.concat(everyone)).assign(비교="카페: 전체 카페에서 같은 수")])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, table in (("dining", dining()), ("cafe", cafe(sys.argv[1]))):
        table = table[["비교", *table.columns.drop("비교")]].round(4)
        table.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8-sig")
        print(table.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
