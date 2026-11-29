# -*- coding: utf-8 -*-
"""같은 시험 가게에서 메뉴 가격과 방문·면적 정보의 추가 효과를 비교한다."""

import json
import sqlite3

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

from build_label_round import SRC
from eval_tags_pooled import DB, REVIEW, STORE, features, labels
from eval_tags_v5 import R5_CAND, TAGS, lr_pred, r5_labels
from eval_visit_info_v0 import visit_features

GROUP = "단체 회식"
EXTRA_MENU = r"공깃밥|공기밥|사리|추가|음료|콜라|사이다|주류|소주|맥주|하이볼|와인|아이스크림"
PRICE_VARIANTS = {
    "absolute": "abs_log",
    "relative": "rel_log",
    "percentile": "rel_pct",
    "entry": "entry_log",
}


def price_features(categories):
    with sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True) as con:
        menus = pd.read_sql_query(
            "SELECT store_id, name, price_won, is_repr FROM place_menus "
            "WHERE price_type='fixed' AND is_set=0 AND price_won>0", con
        )
    menus = menus[menus.store_id.isin(categories.index) & ~menus.name.str.contains(EXTRA_MENU, na=False)]
    by_store = menus.groupby("store_id").price_won
    enough = by_store.size() >= 3
    representative = menus[menus.is_repr.eq(1)].groupby("store_id").price_won.median()
    central = representative.combine_first(by_store.median().where(enough)).reindex(categories.index)
    entry = by_store.quantile(0.25).where(enough).reindex(categories.index)

    def compare(price):
        by_category = price.groupby(categories)
        comparable = by_category.transform("count").ge(20)
        return by_category.transform("median").where(comparable), by_category.rank(pct=True).where(comparable)

    median, percentile = compare(central)
    entry_median, _ = compare(entry)
    return pd.DataFrame({
        "price_won": central, "category_median_won": median,
        "entry_price_won": entry, "category_entry_median_won": entry_median,
        "abs_log": np.log(central / 10000), "rel_log": np.log(central / median),
        "rel_pct": percentile - 0.5, "entry_log": np.log(entry / entry_median),
    })


def assessments(base, price, context):
    models = {"baseline": base, "missing_only": base.assign(price_missing=price.rel_log.isna().astype(float))}
    for name, feature in PRICE_VARIANTS.items():
        signal = price[feature]
        models[name] = base.assign(price=signal.fillna(0), price_missing=signal.isna().astype(float))
    models["context"] = base.join(context)
    models["context+relative"] = models["relative"].join(context)
    return models


def measure(rows, tag, split, test, estimates, price):
    if test.y.nunique() < 2:
        return
    for model, prob in estimates.items():
        high = prob >= 0.7
        rows.append(dict(
            tag=tag, split=split, model=model, n=len(test), stores=test.store_id.nunique(),
            yes=int(test.y.sum()), price_known=int(test.store_id.map(price.rel_log).notna().sum()),
            auc=roc_auc_score(test.y, prob), ap=average_precision_score(test.y, prob),
            above_07=int(high.sum()), correct_above_07=int(test.y.to_numpy()[high].sum()),
        ))


def cv_predictions(models, test):
    folds = StratifiedGroupKFold(5, shuffle=True, random_state=0)
    prob = {name: np.empty(len(test)) for name in models}
    for tr, te in folds.split(test, test.y, groups=test.store_id):
        assert not set(test.store_id.iloc[tr]) & set(test.store_id.iloc[te])
        for name, X in models.items():
            prob[name][te] = lr_pred(X, test.iloc[tr], test.store_id.iloc[te])
    return prob


def main():
    sets, _ = features()
    base = sets["v3"]
    categories = pd.read_csv(SRC, usecols=["store_id", "category_small"], dtype=str)
    categories = categories.drop_duplicates("store_id").set_index("store_id").category_small.reindex(base.index)
    price = price_features(categories)
    context = visit_features().reindex(base.index)
    visit_ok = context.n_visit.ge(5)
    context = context.where(visit_ok, axis=0).drop(columns="n_visit")
    context = context.fillna(context.mean()).add_prefix("visit_")
    context = context.assign(visit_missing=(~visit_ok).astype(float), area_pct=sets["nojev"].area_pct)
    models = assessments(base, price, context)

    choices = json.loads(R5_CAND.read_text())["stores"]
    kind = {s["store_id"]: s["kind"] for s in choices if not s["id"].startswith("r5retest")}
    earlier, newer = labels(), r5_labels()
    earlier = earlier[earlier.store_id.isin(base.index)]
    newer = newer[newer.store_id.isin(base.index)]
    train = earlier[~earlier.store_id.isin(kind)]
    pooled = pd.concat([earlier, newer], ignore_index=True)
    rows = []
    for tag in TAGS:
        tr = train[train.tag.eq(tag)]
        te = newer[newer.tag.eq(tag)]
        predictions = {name: lr_pred(X, tr, te.store_id) for name, X in models.items()}
        measure(rows, tag, "r5", te, predictions, price)
        random = te.store_id.map(kind).eq("random").to_numpy()
        measure(rows, tag, "r5_random", te[random], {n: p[random] for n, p in predictions.items()}, price)
        known = te.store_id.map(price.rel_log).notna().to_numpy()
        measure(rows, tag, "r5_price_known", te[known], {n: p[known] for n, p in predictions.items()}, price)
        data = pooled[pooled.tag.eq(tag)]
        measure(rows, tag, "store_cv", data, cv_predictions(models, data), price)

    group = pd.read_csv(STORE / "store_tags_v5_1.csv", index_col=0).group_score.reindex(base.index)
    group_models = assessments(group.to_frame(), price, context)
    group_labels = newer[newer.tag.eq(GROUP)]
    measure(rows, GROUP, "r5_store_cv", group_labels, cv_predictions(group_models, group_labels), price)

    result = pd.DataFrame(rows)
    result.to_csv(REVIEW / "menu_price_eval_v1.csv", index=False, encoding="utf-8-sig")
    price.assign(category=categories).to_csv(REVIEW / "menu_price_features_v1.csv", index_label="store_id", encoding="utf-8-sig")
    print(f"가격 산출 {price.price_won.notna().sum():,} / {len(price):,}, 업종 비교 {price.rel_log.notna().sum():,}, 방문 5건 이상 {visit_ok.sum():,}")
    print(result.pivot(index=["tag", "split", "n"], columns="model", values="auc").round(3).to_string())


if __name__ == "__main__":
    main()
