"""R7 공동 검토를 점포 태그에 적용하고 재학습 후보를 별도로 평가한다."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold

from build_tags_v5_1 import G, M, OUT as BASELINE, SRC, confirmed_for_cards, split
from eval_tags_pooled import C, REVIEW, STORE, TAGS, features, labels, majority
from eval_tags_v5 import R5_CAND, r5_labels

KEY = ["store_id", "tag"]
BATCH = "wherego-r7-joint"
SELECTION = REVIEW / "joint_label_r7_selection_private.csv"
TAG_SNAPSHOT = STORE / "store_tags_v6.csv"
VIBE = "느좋"
STATE_COLUMNS = {"yes": "tags", "no": "dropped", "review": "ambiguous"}


def load_reviews(paths, selection):
    expected = pd.MultiIndex.from_frame(selection[KEY])
    if selection.empty or not selection.store_id.is_unique:
        raise ValueError("R7 후보 표에는 점포마다 한 문항이 필요합니다.")

    responses = {}
    for path in paths:
        data = pd.read_csv(path, dtype=str, encoding="utf-8-sig", keep_default_na=False)
        if not {"batch", "labeler", "answer", *KEY}.issubset(data.columns):
            raise ValueError(f"R7 CSV의 필수 열을 확인하세요. {path}")
        labelers = data.labeler.str.strip().unique()
        if len(labelers) != 1 or not labelers[0] or labelers[0] in responses:
            raise ValueError(f"CSV별로 서로 다른 평가자 한 명이 필요합니다. {path}")
        if not data.batch.eq(BATCH).all() or not data.answer.isin(["yes", "no", "unsure"]).all():
            raise ValueError(f"R7 배치 또는 응답값이 다릅니다. {path}")
        answers = data.set_index(KEY).answer
        if not answers.index.is_unique or len(answers) != len(expected) or not expected.isin(answers.index).all():
            raise ValueError(f"R7 후보 표와 점포·태그가 일치해야 합니다. {path}")
        responses[labelers[0]] = answers.reindex(expected)

    pair = pd.DataFrame(responses)
    yes, no = pair.eq("yes").all(axis=1), pair.eq("no").all(axis=1)
    status = np.select([yes, no], ["yes", "no"], default="review")
    return selection.join(pair.add_prefix("answer_"), on=KEY).assign(decision=status)


def update_membership(value, tag, include):
    members = [item for item in split(value) if item != tag]
    if include:
        members.append(tag)
    return "|".join(members)


def tag_state(row, tag):
    if tag == VIBE and row[VIBE]:
        return "yes"
    for state, column in STATE_COLUMNS.items():
        if tag in split(row[column]):
            return state
    if tag == VIBE and row["느좋_업종내"]:
        return "category"
    return "unassigned"


def apply_reviews(baseline, before, reviews):
    out = baseline.copy()
    out["card_tags"] = confirmed_for_cards(out, before)
    for row in reviews.itertuples(index=False):
        sid, tag, decision = row.store_id, row.tag, row.decision
        if out.at[sid, "excluded"]:
            continue
        for state, column in STATE_COLUMNS.items():
            include = state == decision and (tag != VIBE or state != "yes")
            out.at[sid, column] = update_membership(out.at[sid, column], tag, include)
        if tag == VIBE:
            out.at[sid, VIBE] = decision == "yes"
            out.at[sid, "느좋_업종내"] = False
            continue
        out.at[sid, "card_tags"] = update_membership(out.at[sid, "card_tags"], tag, decision == "yes")
        if tag in (G, M):
            other = M if tag == G else G
            other_pass = other in split(out.at[sid, "card_tags"])
            other_shown = other_pass and decision != "yes"
            if other_pass:
                for state, column in STATE_COLUMNS.items():
                    include = state == ("yes" if other_shown else "no")
                    out.at[sid, column] = update_membership(out.at[sid, column], other, include)
            label = {"yes": "해당", "no": "비해당", "review": "보류"}[decision]
            out.at[sid, "exclusive_note"] = f"공동 검토 · {tag} {label}"
    return out


def revised_labels(historical, reviewed):
    keys = pd.MultiIndex.from_frame(reviewed[KEY])
    original = historical[~pd.MultiIndex.from_frame(historical[KEY]).isin(keys)]
    consensus = reviewed[reviewed.decision.isin(["yes", "no"])]
    consensus = consensus[KEY].assign(y=consensus.decision.eq("yes").astype(int))
    return pd.concat([original, consensus], ignore_index=True)


def evaluate(baseline, reviews):
    """동일한 검증 점포에서 R7 반영 전후 로지스틱 점수를 비교한다."""
    X = features()[0]["v3"]
    earlier, newest = labels(), r5_labels()
    historical = pd.concat([earlier[earlier.tag.ne(G)], newest], ignore_index=True)
    random_ids = {
        store["store_id"] for store in json.loads(R5_CAND.read_text())["stores"]
        if store["kind"] == "random"
    }
    reviewed_ids = set(reviews.store_id)
    rows = []
    for tag in TAGS:
        predictors = baseline[["group_score"]] if tag == G else X
        regularization = 1e3 if tag == G else C
        old = historical[historical.tag.eq(tag) & historical.store_id.isin(predictors.index)]
        reviewed = reviews[reviews.tag.eq(tag) & reviews.store_id.isin(predictors.index)]
        updated = revised_labels(old, reviewed)
        test = majority(old[~old.store_id.isin(reviewed_ids)])
        folds = StratifiedKFold(5, shuffle=True, random_state=0)
        validation = [("store_cv", test.iloc[held], set(test.index[held])) for _, held in folds.split(test, test)]
        random_test = newest[
            newest.tag.eq(tag) & newest.store_id.isin((random_ids - reviewed_ids) & set(predictors.index))
        ].set_index("store_id").y
        validation.append(("r5_random", random_test, random_ids))
        for version, training in [("v5.1", old), ("r7_candidate", updated)]:
            predictions = []
            for sample, targets, held in validation:
                train = training[~training.store_id.isin(held)]
                model = LogisticRegression(C=regularization, max_iter=5000)
                model.fit(predictors.loc[train.store_id], train.y)
                probability = model.predict_proba(predictors.loc[targets.index])[:, 1]
                predictions.append(pd.DataFrame({"sample": sample, "y": targets, "p": probability}))
            for sample, out in pd.concat(predictions).groupby("sample"):
                rows.append({
                    "tag": tag, "sample": sample, "version": version, "n": len(out), "yes": int(out.y.sum()),
                    "auc": roc_auc_score(out.y, out.p) if out.y.nunique() == 2 else np.nan,
                    "brier": brier_score_loss(out.y, out.p),
                })
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", nargs=2, type=Path, metavar="CSV")
    args = parser.parse_args()
    selection = pd.read_csv(SELECTION, encoding="utf-8-sig")
    reviews = load_reviews(args.labels, selection)
    baseline = pd.read_csv(BASELINE, index_col=0, keep_default_na=False)
    before = pd.read_csv(SRC, index_col=0, keep_default_na=False)
    if not reviews.store_id.isin(baseline.index).all() or not reviews.tag.isin(TAGS).all():
        raise ValueError("R7 점포 ID와 태그를 기준 모델에서 확인하세요.")
    out = apply_reviews(baseline, before, reviews)
    for version, frame in [("before", baseline), ("after", out)]:
        reviews[version] = [tag_state(frame.loc[r.store_id], r.tag) for r in reviews.itertuples()]
    results = evaluate(baseline, reviews)
    reviews.to_csv(REVIEW / "joint_label_r7_audit.csv", index=False, encoding="utf-8-sig")
    results.to_csv(REVIEW / "joint_label_r7_eval.csv", index=False, encoding="utf-8-sig")
    out.to_csv(TAG_SNAPSHOT, encoding="utf-8-sig")
    print(pd.crosstab(reviews.tag, reviews.decision).to_string())
    print(results.pivot(index=["tag", "sample", "n"], columns="version", values=["auc", "brier"]).round(3).to_string())


if __name__ == "__main__":
    main()
