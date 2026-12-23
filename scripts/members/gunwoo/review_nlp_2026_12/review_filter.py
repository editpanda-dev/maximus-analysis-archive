"""네이버 리뷰 필터. 리뷰를 지우지 않고 처리 경로(route)와 가중치(weight)만 붙인다.

실행:
    ~/.venvs/maximus/bin/python 분석/review_filter.py

출력 (데이터/가공/review_filter/, 본문·닉네임 없음):
    review_routes.csv  리뷰별 경로·가중치. 키는 source_db + review_id
    store_summary.csv  점포별 건수, 가중치 합, 판단 보류 여부

기준: review_filter_design_20261222.md 4절. 수치는 모두 시작값이다.
부정 단서는 리뷰를 남기기 위한 표시이며 불만 판정이 아니다("웨이팅 없이 입장"도 걸린다).
"""
import re
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import HashingVectorizer, TfidfTransformer

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "dining": ROOT / "데이터/가공/naver_reviews/막시무스_리뷰_모음.csv",
    "cafe": ROOT / "데이터/가공/naver_reviews_cafe/cafe_reviews_clean.csv",
}
OUT = ROOT / "데이터/가공/review_filter"
COLUMNS = ["review_id", "store_id", "review_text", "visit_date", "match_status"]

MIN_CHARS = 10
SIMILARITY = 0.85
DUPLICATE_DAYS = 30
COMMON_STORES = 5
MIN_STORE_WEIGHT = 5

NEGATIVE = re.compile(
    r"불친절|무례|별로|비싸|비싼|비쌈|웨이팅|대기|기다|아쉬|아쉽|실망|최악|맛\s*없|노맛|비추|"
    r"더럽|더러|지저분|벌레|머리카락|이물질|냄새|짜요|짜서|짰|짠\s*편|느끼|질기|질겨|눅눅|식어|차가|"
    r"느리|느려|늦게|시끄|불편|좁"
)
EVENT = re.compile(
    r"(?:리뷰|영수증|후기)\s*이벤트|"
    r"(?:리뷰|후기)\s*(?:를|을)?\s*(?:쓰면|쓰니|남기면|남기니|작성하면|작성하니).{0,20}(?:서비스|음료|증정|공짜|무료|주[시셨는])"
)
NOT_EVENT = re.compile(r"이벤트\s*(?:가|는|도|를)?\s*(?:없|아니|아닌|안\s*하|안\s*해|때문이?\s*아)")


def tfidf(texts):
    counts = HashingVectorizer(
        analyzer="char", ngram_range=(2, 4), n_features=2**20,
        alternate_sign=False, norm=None, dtype=np.float32,
    ).transform(texts)
    return TfidfTransformer(sublinear_tf=True).fit_transform(counts)


def find_duplicates(rows):
    """같은 점포에서 먼저 나온 대표와 비슷한 리뷰를 True로 표시한다. 방문일이 없으면 묶지 않는다."""
    duplicate = np.zeros(len(rows), dtype=bool)
    if rows.empty:
        return duplicate
    vectors = tfidf(rows.text)
    days = (rows.date - pd.Timestamp("2000-01-01")).dt.days.to_numpy()
    negative = rows.negative.to_numpy()
    for index in rows.reset_index(drop=True).groupby("store_id").indices.values():
        if len(index) < 2:
            continue
        index = index[np.argsort(days[index], kind="stable")]
        similar = (vectors[index] @ vectors[index].T).toarray() >= SIMILARITY
        close = np.abs(days[index][:, None] - days[index]) <= DUPLICATE_DAYS
        linked = similar & close & (negative[index][:, None] == negative[index])
        for i in range(1, len(index)):
            duplicate[index[i]] = (linked[i, :i] & ~duplicate[index[:i]]).any()
    return duplicate


def route_reviews(reviews):
    """COLUMNS 열이 있는 표를 받아 route, weight와 근거 열을 붙여 돌려준다."""
    out = reviews.reset_index(drop=True).copy()
    out["text"] = out.review_text.fillna("").str.replace(r"\s+", " ", regex=True).str.strip()
    out["date"] = pd.to_datetime(out.visit_date, format="%Y-%m-%d", errors="coerce")
    out["negative"] = out.text.str.contains(NEGATIVE)
    out["event"] = out.text.str.contains(EVENT) & ~out.text.str.contains(NOT_EVENT)
    out["common"] = out.text.ne("") & (out.groupby("text").store_id.transform("nunique") >= COMMON_STORES)

    out["route"] = "EMBED"
    out.loc[~out.negative & out.text.str.len().lt(MIN_CHARS), "route"] = "COUNT_ONLY"
    out.loc[out.text.eq(""), "route"] = "EMPTY"
    embed = out.index[out.route.eq("EMBED")]
    out.loc[embed[find_duplicates(out.loc[embed])], "route"] = "DUPLICATE"

    # 부정 단서가 있으면 이벤트·흔한 문구여도 가중치를 깎지 않는다.
    discount = np.where(out.event, 0.5, 1.0) * np.where(out.common, 0.5, 1.0)
    out["weight"] = np.where(out.route.eq("EMBED"), np.where(out.negative, 1.0, discount), 0.0)
    return out


def summarize_stores(routed):
    table = pd.crosstab(routed.store_id, routed.route).reindex(
        columns=["EMBED", "COUNT_ONLY", "DUPLICATE", "EMPTY"], fill_value=0
    )
    table["text_reviews"] = table[["EMBED", "COUNT_ONLY", "DUPLICATE"]].sum(axis=1)
    table["weight_sum"] = routed.groupby("store_id").weight.sum()
    table["on_hold"] = table.weight_sum < MIN_STORE_WEIGHT
    return table.reset_index()


def load_reviews():
    frames = [pd.read_csv(path, usecols=COLUMNS).assign(source_db=name) for name, path in SOURCES.items()]
    reviews = pd.concat(frames, ignore_index=True)
    return reviews.loc[reviews.match_status.eq("address")]


def main():
    routed = route_reviews(load_reviews())
    assert not routed.duplicated(["source_db", "review_id"]).any()
    stores = summarize_stores(routed)
    OUT.mkdir(parents=True, exist_ok=True)
    columns = ["source_db", "review_id", "store_id", "route", "weight", "negative", "event", "common"]
    routed[columns].to_csv(OUT / "review_routes.csv", index=False)
    stores.to_csv(OUT / "store_summary.csv", index=False)
    print(pd.crosstab(routed.source_db, routed.route, margins=True).to_string())
    print(f"부정 단서 {routed.negative.sum():,} · 이벤트 {routed.event.sum():,} · 흔한 문구 {routed.common.sum():,}")
    print(f"점포 {len(stores):,} · 판단 보류 {stores.on_hold.sum():,} ({stores.on_hold.mean():.1%})")


if __name__ == "__main__":
    main()
