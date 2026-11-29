"""태그 v6의 미검토 점포에서 블라인드 검증 표본을 층화 무작위 추출한다."""

import json

import numpy as np
import pandas as pd

from build_label_round import SRC
from build_tags_v6 import TAG_SNAPSHOT, VIBE, split
from eval_tags_pooled import REVIEW, TAGS, labels
from eval_tags_v5 import r5_labels
from pick_stores_by_purpose import PURPOSES

SEED = 20261129
PER_STRATUM = 10
OUT = REVIEW / "tag_audit_v6"


def seen_store_ids():
    ids = set(labels().store_id) | set(r5_labels().store_id)
    for path in sorted(REVIEW.rglob("*candidates*.json")):
        for store in json.loads(path.read_text(encoding="utf-8"))["stores"]:
            ids.add(store.get("store_id") or store["id"])
    ids.update(pd.read_csv(REVIEW / "joint_label_r7_audit.csv", usecols=["store_id"]).store_id)
    return ids


def draw(tags, seen):
    tags = tags.loc[~tags.excluded & ~tags.index.isin(seen)].sort_index()
    rng = np.random.default_rng(SEED)
    rows = []
    for tag in TAGS:
        if tag == VIBE:
            confirmed = tags[VIBE]
        else:
            column = "card_tags" if tag in PURPOSES else "tags"
            confirmed = tags[column].map(lambda value: tag in split(value))
        ambiguous = tags.ambiguous.map(lambda value: tag in split(value))
        state = np.select([confirmed, ambiguous], ["confirmed", "review"], default="not_shown")
        for stratum in ("confirmed", "review", "not_shown"):
            pool = tags.index[state == stratum]
            if pool.empty:
                raise ValueError(f"표본을 추출할 수 없는 빈 층 {tag} {stratum}")
            n = min(PER_STRATUM, len(pool))
            for sid in rng.choice(pool, n, replace=False):
                rows.append({
                    "store_id": sid, "tag": tag, "stratum": stratum, "stratum_n": len(pool),
                    "draw_n": n, "sample_weight": len(pool) / n, "score": tags.at[sid, f"p_{tag}"],
                    "category": tags.at[sid, "category"], "store_name": tags.at[sid, "store_name"],
                })
    shuffled = pd.DataFrame(rows).iloc[rng.permutation(len(rows))].reset_index(drop=True)
    return shuffled.assign(item_id=[f"audit-{i:03d}" for i in range(1, len(shuffled) + 1)])


def main():
    seen = seen_store_ids()
    tags = pd.read_csv(TAG_SNAPSHOT, index_col=0, keep_default_na=False)
    sample = draw(tags, seen)
    places = pd.read_csv(SRC, usecols=["store_id", "place_id", "address", "naver_place_name"],
                         dtype=str, keep_default_na=False)
    places = places[places.store_id.isin(sample.store_id)].drop_duplicates("store_id").set_index("store_id")
    place_id = sample.store_id.map(places.place_id).fillna("")
    blind = sample[["item_id", "tag", "store_name", "category"]].assign(
        store_name=sample.store_id.map(places.naver_place_name).replace("", np.nan).fillna(sample.store_name),
        address=sample.store_id.map(places.address).fillna(""),
        place_url=place_id.map(lambda v: f"https://m.place.naver.com/restaurant/{v}/home" if v.isdigit() else ""),
        factual_check="", preference_rating="", verdict="", evidence_url="", checked_on="", note="",
    )
    OUT.mkdir(parents=True, exist_ok=True)
    sample.drop(columns=["store_name", "category"]).to_csv(OUT / "sampling_key_private.csv", index=False, encoding="utf-8-sig")
    blind.to_csv(OUT / "blind_review_sheet.csv", index=False, encoding="utf-8-sig")
    print(pd.crosstab(sample.tag, sample.stratum).to_string())
    print(f"{len(blind)}문항 · {sample.store_id.nunique()}곳 · 평가자용 CSV {OUT / 'blind_review_sheet.csv'}")


if __name__ == "__main__":
    main()
