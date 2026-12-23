"""가게별 특징 단어 시범: 다른 가게에는 드물고 이 가게 리뷰에는 반복되는 명사를 찾는다.

실행: ~/.venvs/maximus/bin/python 분석/eval_store_keywords_v0.py
출력: 데이터/검토/review_sentiment/store_keywords_v0.csv (가게별 상위 단어, 본문 없음)

점수 = 이 가게 리뷰 중 단어가 나온 비율 x log(전체 가게 수 / 단어가 나온 가게 수)
검증 = 가게 리뷰를 반으로 나눠, 한쪽 단어로 나머지 반쪽의 주인 가게를 맞히는 비율
"""
import re

import numpy as np
import pandas as pd
from kiwipiepy import Kiwi
from scipy.sparse import csr_matrix
from sklearn.preprocessing import normalize

from build_review_label_sheet import OUT
from review_filter import OUT as ROUTES, SOURCES

STORES = 3000
MIN_REVIEWS = 10
MIN_REPEAT = 2      # 같은 가게 리뷰 2건 이상
MAX_STORE_SHARE = 0.10  # 전체 가게의 10% 넘게 나오는 단어는 흔한 단어
SEED = 0


def load():
    columns = ["review_id", "store_id", "store_name", "naver_place_name", "area_name", "address", "category_small", "review_text"]
    reviews = pd.concat([pd.read_csv(p, usecols=columns).assign(source_db=n) for n, p in SOURCES.items()], ignore_index=True)
    routes = pd.read_csv(ROUTES / "review_routes.csv", usecols=["source_db", "review_id", "route"])
    reviews = reviews.merge(routes.loc[routes.route.eq("EMBED")], on=["source_db", "review_id"], validate="1:1")
    sizes = reviews.groupby("store_id").size()
    chosen = sizes.index[sizes >= MIN_REVIEWS].to_series().sample(STORES, random_state=SEED)
    return reviews.loc[reviews.store_id.isin(chosen)].reset_index(drop=True)


def words_by_review(reviews):
    rows = []
    for i, tokens in enumerate(Kiwi().tokenize(reviews.review_text)):
        rows += [(i, w) for w in {t.form for t in tokens if t.tag in ("NNG", "NNP") and len(t.form) >= 2}]
    words = pd.DataFrame(rows, columns=["row", "word"])
    words["store_id"] = reviews.store_id.to_numpy()[words.row]
    # 가게 이름·상권·주소에 든 단어는 특징이 아니라 위치와 상호다.
    info = reviews[["store_name", "naver_place_name", "area_name", "address"]].fillna("").agg("".join, axis=1)
    info = info.str.replace(r"\s", "", regex=True).to_numpy()
    return words.loc[[w not in info[r] for r, w in zip(words.row, words.word)]]


def keywords(words, reviews):
    table = words.groupby(["store_id", "word"]).size().rename("reviews").reset_index()
    table["stores"] = table.word.map(table.word.value_counts())
    table["share"] = table.reviews / table.store_id.map(reviews.groupby("store_id").size())
    table["score"] = table.share * np.log(reviews.store_id.nunique() / table.stores)
    return table


def split_half(words, reviews, **limits):
    """무작위 추측이면 1/가게 수. 같은 업종 안에서도 따로 잰다."""
    order = reviews.sample(frac=1, random_state=SEED).groupby("store_id").cumcount().sort_index().to_numpy()
    halves = [words.loc[order[words.row] % 2 == k].groupby(["store_id", "word"]).size() for k in (0, 1)]
    stores = pd.Index(sorted(reviews.store_id.unique()))
    df = halves[0].reset_index().word.value_counts()
    df = df.loc[(df >= limits["low"]) & (df <= limits["high"] * len(stores))]
    vocab, idf = pd.Index(df.index), np.log(len(stores) / df.to_numpy())
    matrices = []
    for half in halves:
        h = half.rename("n").reset_index()
        h = h.loc[h.word.isin(vocab)]
        cols = vocab.get_indexer(h.word)
        matrices.append(normalize(csr_matrix((h.n * idf[cols], (stores.get_indexer(h.store_id), cols)), (len(stores), len(vocab)))))
    similarity = (matrices[0] @ matrices[1].T).toarray()
    similarity += np.random.default_rng(0).random(similarity.shape) * 1e-9
    category = reviews.drop_duplicates("store_id").set_index("store_id").category_small.reindex(stores).to_numpy()
    top1 = (similarity.argmax(1) == np.arange(len(stores))).mean()
    same = category[:, None] == category
    within = (np.where(same, similarity, -1).argmax(1) == np.arange(len(stores))).mean()
    return top1, within, (1 / same.sum(1)).mean()


def main():
    reviews = load()
    words = words_by_review(reviews)
    table = keywords(words, reviews)
    print(f"가게 {STORES:,} · 리뷰 {len(reviews):,} · 단어 {table.word.nunique():,}")
    print("가게 1곳에서 리뷰 1건에만 나온 단어 비율:",
          round((table.groupby("word").reviews.sum() == 1).mean(), 3))
    print("가장 흔한 단어:", table.drop_duplicates("word").nlargest(20, "stores").word.tolist())
    for name, limits in (("흔한 단어 포함", dict(low=1, high=1)), ("10% 넘는 단어 제외", dict(low=1, high=.1)),
                         ("1% 넘는 단어 제외", dict(low=1, high=.01)), ("한 가게에만 나온 단어", dict(low=1, high=1 / STORES))):
        a, b, chance = split_half(words, reviews, **limits)
        print(f"{name}: 전체에서 맞힘 {a:.1%} · 같은 업종에서 맞힘 {b:.1%} (추측 {chance:.1%})")
    kept = table.loc[(table.reviews >= MIN_REPEAT) & (table.stores <= MAX_STORE_SHARE * STORES)]
    top = kept.sort_values(["store_id", "score"], ascending=[True, False]).groupby("store_id").head(8)
    counts = top.groupby("store_id").size().reindex(reviews.store_id.unique(), fill_value=0)
    print("특징 단어 3개 이상인 가게:", f"{(counts >= 3).mean():.1%}", "· 0개:", f"{(counts == 0).mean():.1%}")
    meta = reviews.drop_duplicates("store_id").set_index("store_id")[["store_name", "category_small"]]
    result = top.groupby("store_id").apply(
        lambda g: ", ".join(f"{w}({n})" for w, n in zip(g.word, g.reviews)), include_groups=False).rename("keywords")
    result = meta.join(result).reset_index()
    result.to_csv(OUT / "store_keywords_v0.csv", index=False, encoding="utf-8-sig")
    rare = table.loc[table.stores.eq(1) & table.reviews.eq(1)]
    for row in result.sample(18, random_state=3).itertuples():
        only = rare.loc[rare.store_id.eq(row.store_id)].word.head(6).tolist()
        print(f"- {row.store_name} [{row.category_small}] {row.keywords} || 희귀 단어만: {only}")


if __name__ == "__main__":
    main()
