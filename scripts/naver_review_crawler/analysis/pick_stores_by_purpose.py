# -*- coding: utf-8 -*-
"""상권별로 가성비 혼밥·단체 회식·데이트 카드를 다른 가게에 배정한다."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

from build_label_round import area_features
from build_tags_v5_1 import confirmed_for_cards
from build_tags_v6 import TAG_SNAPSHOT
from eval_tags_pooled import STORE
from pick_vibe_by_origin import REVIEW_CAP, ROOT

PURPOSES = ("가성비 혼밥", "단체 회식", "데이트·기념일")
OUT = STORE / "store_purpose_cards_v2.csv"
COLUMNS = [
    "area_code", "area_name", "purpose", "store_id", "store_name", "purpose_score",
    "tags", "vibe_score", "naver_review_total", "franchise", "evidence",
]


def candidates(hidden, area_code, tag_file=TAG_SNAPSHOT):
    mapping = pd.read_csv(
        ROOT / "데이터/가공/naver_reviews/dining_store_by_area.csv",
        dtype={"area_code": str},
    )
    mapping = mapping[mapping.usable].drop_duplicates(["area_code", "store_id"])
    if area_code is not None:
        mapping = mapping[mapping.area_code.eq(area_code)]
    tags = pd.read_csv(tag_file, index_col=0)
    tags = tags.loc[~tags.excluded].fillna({"tags": ""})
    # 원래 기준을 각각 통과했다면 두 태그를 유지한다. 중복 제한은 카드 배정에서 적용한다.
    if "card_tags" in tags:
        tags["tags"] = tags.card_tags.fillna("")
    else:
        before = pd.read_csv(STORE / "store_tags_v5.csv", index_col=0, keep_default_na=False)
        tags["tags"] = confirmed_for_cards(tags, before)
    stores = mapping.join(tags, on="store_id", how="inner", rsuffix="_tag", validate="many_to_one")
    if hidden:
        stores = stores[~stores.franchise & stores.naver_review_total.le(REVIEW_CAP)]
    return stores


def purpose_evidence(stores):
    """목적 카드의 설명을 만들 수 있는 근거만 반환한다."""
    reasons = pd.read_csv(STORE / "store_tags_v2.csv", index_col="store_id").tag_reasons.map(json.loads)
    meta = stores[["store_id", "category"]].drop_duplicates("store_id").set_index("store_id")
    sizes = area_features(meta.rename(columns={"category": "category_small"})).area_m2
    evidence = {p: meta.index.to_series().map(reasons.map(lambda d: d.get(p, ""))).fillna("").str.strip()
                for p in PURPOSES if p != "단체 회식"}
    # v2 후보 밖에서 승격된 데이트 가게(v6_1)는 v2 근거가 없다. 리뷰 본문의 연인·데이트 방문 언급으로 채운다.
    sig = pd.read_csv(STORE / "review_purpose_signals_v0.csv", index_col="store_id").reindex(meta.index)
    fallback = ("리뷰 " + sig.리뷰수.fillna(0).astype(int).astype(str) + "건 중 "
                + sig.데이트_건수.fillna(0).astype(int).astype(str) + "건이 연인·데이트 방문 언급")
    date = "데이트·기념일"
    evidence[date] = evidence[date].mask(evidence[date].eq("") & sig.데이트_건수.fillna(0).ge(2), fallback)
    group = stores.drop_duplicates("store_id").set_index("store_id").group_score
    evidence["단체 회식"] = pd.Series("", index=meta.index)
    # 태그 판정의 기존 점수·면적 기준을 재사용한다. 면적은 예약 가능 인원의 확인값이 아니다.
    for sid in sizes.index[np.isfinite(sizes) & np.isfinite(group)]:
        evidence["단체 회식"].at[sid] = (
            f"단체모임·넓은 매장·룸 리뷰와 면적 종합 점수 {group.at[sid]:.3f}"
            f" · 인허가 면적 {sizes.at[sid]:g}㎡"
        )
    return pd.DataFrame(evidence)


def assign(area, evidence):
    tags = area.tags.str.split("|")
    scores = area[[f"p_{p}" for p in PURPOSES]].to_numpy().T
    # 확정 태그와 해당 목적의 근거가 모두 있어야 한다. 빈자리는 허용한다.
    confirmed = np.array([[p in group for group in tags] for p in PURPOSES])
    described = evidence.loc[area.store_id, list(PURPOSES)].fillna("").ne("").to_numpy().T
    allowed = confirmed & described & np.isfinite(scores)
    # 목적별 점수의 척도가 달라도 각 목적 안에서의 순위는 비교할 수 있다.
    within_purpose = pd.DataFrame(scores).where(allowed).rank(axis=1, pct=True).fillna(0).to_numpy()
    # 적합한 목적 수를 먼저 최대화하고, 같은 수라면 각 목적 내 순위가 높은 가게를 고른다.
    match = np.where(allowed, len(PURPOSES) + within_purpose, -1)
    costs = np.hstack([match, np.zeros((len(PURPOSES), len(PURPOSES)))])
    purposes, stores = linear_sum_assignment(costs, maximize=True)
    return [(PURPOSES[i], area.iloc[j], scores[i, j]) for i, j in zip(purposes, stores) if j < len(area)]


def drop_sanitation(stores, as_of):
    """최근 180일 리뷰에 위생 문제(이물질·벌레·식기 오염) 언급이 한 건이라도 있으면 뺀다(12-11 사용자 결정)."""
    from eval_review_quality_floor import SANITATION, load_signals, select_flags

    _, counts, _ = load_signals(set(stores.store_id), as_of)
    flagged = {sid for sid, issues in select_flags(counts, 1, 1, 0).items() if issues & SANITATION}
    print(f"위생 언급 제외 {len(flagged):,}곳")
    return stores[~stores.store_id.isin(flagged)]


def make_cards(stores):
    evidence = purpose_evidence(stores)
    rows = []
    for _, area in stores.sort_values("store_id").groupby("area_code"):
        for purpose, store, score in assign(area, evidence):
            rows.append({
                "area_code": store.area_code, "area_name": store.area_name, "purpose": purpose,
                "store_id": store.store_id,
                "store_name": store.naver_place_name if pd.notna(store.naver_place_name) else store.store_name,
                "purpose_score": score, "tags": store.tags, "vibe_score": store["p_느좋"],
                "naver_review_total": store.naver_review_total, "franchise": store.franchise,
                "evidence": evidence.at[store.store_id, purpose],
            })
    return pd.DataFrame(rows, columns=COLUMNS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--area-code", help="지정한 상권만 추천")
    parser.add_argument("--hidden", action="store_true", help=f"프랜차이즈 제외, 리뷰 {REVIEW_CAP:,}건 이하")
    parser.add_argument("--tags", type=Path, default=TAG_SNAPSHOT, help="점포 태그 CSV. 기본값은 R7 반영 v6")
    parser.add_argument("--as-of", default=pd.Timestamp.today().strftime("%Y-%m-%d"), help="위생 언급을 보는 180일 창의 끝 날짜")
    parser.add_argument("--keep-sanitation", action="store_true", help="위생 언급 한 건 제외를 끈다")
    parser.add_argument("--out", type=Path, help="저장 경로. 특정 상권은 지정하지 않으면 화면에만 출력")
    args = parser.parse_args()

    stores = candidates(args.hidden, args.area_code, args.tags)
    if not args.keep_sanitation:
        stores = drop_sanitation(stores, pd.Timestamp(args.as_of).normalize())
    cards = make_cards(stores)
    if args.out is not None or args.area_code is None:
        output = args.out or (OUT.with_stem(OUT.stem + "_hidden") if args.hidden else OUT)
        cards.to_csv(output, index=False, encoding="utf-8-sig")
    if args.area_code is not None:
        print(cards[["purpose", "store_name", "purpose_score", "evidence"]].to_string(index=False))
    count = cards.groupby("area_code").size().value_counts().reindex([1, 2, 3], fill_value=0)
    print(f"상권 {stores.area_code.nunique():,}곳 · 카드 {len(cards):,}장 · 1/2/3개 목적 제공 {count.tolist()}곳")


if __name__ == "__main__":
    main()
