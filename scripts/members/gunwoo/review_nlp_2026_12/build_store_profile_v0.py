"""가게 한 줄 설명 시범: 흔한 단어로 불만을 찾고, 중간·드문 단어로 특징을 찾아 합친다.

실행: ~/.venvs/maximus/bin/python 분석/build_store_profile_v0.py [라벨.csv]
출력: 데이터/가공/review_filter/store_profile_v0.csv (본문·닉네임 없음)

불만: 리뷰의 1% 넘게 나오는 단어로 별점(2.5 이하 / 4.5 이상)을 배운 뒤 문장마다 점수를 매긴다.
      점포를 5묶음으로 나눠 자기 가게 리뷰를 배우지 않은 모델로만 채점한다.
      기준값은 별점 4.5 이상 리뷰의 문장 중 1%만 불만으로 잡히는 점수다.
      같은 속성 불만이 리뷰 2건 이상이고 전체의 15% 이상일 때 반복 불만으로 적는다.
특징: 불만이 아닌 문장의 명사 중 가게의 10% 이하에만 나오고 이 가게 리뷰 2건 이상에 나온 단어.
"""
import re
import sys

import numpy as np
import pandas as pd
from kiwipiepy import Kiwi
from sklearn.feature_extraction.text import CountVectorizer, TfidfTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

from build_review_label_sheet import OUT as LABELS
from eval_review_sentiment_v0 import ASPECT_WORDS
from review_filter import OUT, SOURCES

CHUNK = 5_000
COMMON_REVIEW_SHARE = 0.01
FALSE_ALARM = 0.01
MIN_REVIEWS, MIN_REPORTS, MIN_SHARE = 5, 2, 0.15
MAX_STORE_SHARE, TOP_WORDS = 0.10, 5
SENTIMENT_TAGS = ("NNG", "NNP", "VV", "VA", "MAG", "XR", "VX", "VCN")
STOPWORDS = set("이후 나중 옛날 예전 요즘 이번 저번 지난번 하나 여기저기 정도 부분 경우 상태 느낌 이유 구매 이용 입구 장사 동네 회사 유일 최소한 "
                "반복 고객 외국인 바깥 구경 일반 기본 개인 완전 약간 모두 전부 그날 하루 시간대 후기 네이버 지도 검색 블로그 인스타 재방 저장 영수증".split())


def load():
    columns = ["review_id", "store_id", "store_name", "naver_place_name", "area_name", "address", "category_small", "rating", "review_text"]
    reviews = pd.concat([pd.read_csv(p, usecols=columns).assign(source_db=n) for n, p in SOURCES.items()], ignore_index=True)
    routes = pd.read_csv(OUT / "review_routes.csv", usecols=["source_db", "review_id", "route"])
    return reviews.merge(routes.loc[routes.route.eq("EMBED")], on=["source_db", "review_id"], validate="1:1").reset_index(drop=True)


def split(reviews):
    rows, texts, words, nouns = [], [], [], []
    kiwi, reviews_text = Kiwi(num_workers=6), reviews.review_text.tolist()
    for start in range(0, len(reviews_text), CHUNK):  # 한꺼번에 넣으면 형태소 결과가 쌓여 메모리가 부족해진다
        for i, sentences in enumerate(kiwi.split_into_sents(reviews_text[start:start + CHUNK], return_tokens=True), start):
            for s in sentences:
                rows.append(i)
                texts.append(s.text)
                words.append(" ".join(f"{t.form}/{t.tag}" for t in s.tokens if t.tag.startswith(SENTIMENT_TAGS)))
                nouns.append(" ".join({t.form for t in s.tokens if t.tag in ("NNG", "NNP") and len(t.form) >= 2}))
    return pd.DataFrame({"row": rows, "text": texts, "words": words, "nouns": nouns})


def score_complaints(reviews, sentences):
    """문장별 불만 점수와 기준 초과 여부. 별점 구분 AUC도 함께 돌려준다."""
    documents = sentences.groupby("row").words.agg(" ".join).reindex(range(len(reviews)), fill_value="")
    low, high = reviews.rating.le(2.5).to_numpy(), reviews.rating.ge(4.5).to_numpy()
    score, flag, aucs = np.zeros(len(sentences)), np.zeros(len(sentences), bool), []
    rng = np.random.default_rng(0)
    for train, test in GroupKFold(5, shuffle=True, random_state=0).split(documents, groups=reviews.store_id):
        lows = train[low[train]]
        chosen = np.concatenate([lows, rng.choice(train[high[train]], 3 * len(lows), replace=False)])
        counter = CountVectorizer(analyzer=str.split, binary=True, min_df=COMMON_REVIEW_SHARE).fit(documents.iloc[rng.choice(train, 50_000, replace=False)])
        tfidf = TfidfTransformer()
        model = LogisticRegression(C=3, max_iter=2000, class_weight="balanced").fit(
            tfidf.fit_transform(counter.transform(documents.iloc[chosen])), low[chosen])
        def predict(texts):
            return model.decision_function(tfidf.transform(counter.transform(texts)))
        rated = test[low[test] | high[test]]
        aucs.append(roc_auc_score(low[rated], predict(documents.iloc[rated])))
        sample = sentences.loc[sentences.row.isin(rng.choice(train[high[train]], 20_000, replace=False)), "words"]
        cut = np.quantile(predict(sample), 1 - FALSE_ALARM)
        mine = sentences.row.isin(test).to_numpy()
        score[mine] = predict(sentences.words[mine])
        flag[mine] = score[mine] > cut
    print(f"별점 구분 AUC {np.mean(aucs):.3f} · 흔한 단어 {len(counter.vocabulary_)}개")
    return score, flag


def complaint_table(reviews, sentences):
    flagged = sentences.loc[sentences.complaint]
    store = reviews.store_id.to_numpy()[flagged.row]
    parts = [pd.DataFrame({"store_id": store, "row": flagged.row, "aspect": a})[flagged.text.str.contains(p).to_numpy()]
             for a, p in ASPECT_WORDS.items()]
    table = pd.concat(parts).drop_duplicates().groupby(["store_id", "aspect"]).size().rename("reports").reset_index()
    table["total"] = table.store_id.map(reviews.groupby("store_id").size())
    table["share"] = table.reports / table.total
    return table.loc[(table.total >= MIN_REVIEWS) & (table.reports >= MIN_REPORTS) & (table.share >= MIN_SHARE)]


def feature_table(reviews, sentences):
    good = sentences.loc[~sentences.complaint, ["row", "nouns"]]
    words = good.assign(word=good.nouns.str.split()).explode("word")[["row", "word"]].dropna().drop_duplicates()
    words["store_id"] = reviews.store_id.to_numpy()[words.row]
    table = words.groupby(["store_id", "word"]).size().rename("reports").reset_index()
    stores = reviews.store_id.nunique()
    table["stores"] = table.word.map(table.word.value_counts())
    table = table.loc[(table.reports >= MIN_REPORTS) & (table.stores <= MAX_STORE_SHARE * stores) & ~table.word.isin(STOPWORDS)]
    info = reviews.drop_duplicates("store_id").set_index("store_id")[["store_name", "naver_place_name", "area_name", "address"]]
    info = info.fillna("").agg("".join, axis=1).str.replace(r"\s", "", regex=True)
    areas = set(re.findall("[가-힣]{2,}", " ".join(reviews.area_name.unique()) + " " + " ".join(reviews.address.str.split().str[1].unique())))
    table = table.loc[[w not in s and w not in areas and not (len(w) > 2 and w[-1] in "역동구")
                       for w, s in zip(table.word, table.store_id.map(info))]]
    table["score"] = table.reports / table.store_id.map(reviews.groupby("store_id").size()) * np.log(stores / table.stores)
    return table.sort_values(["store_id", "score"], ascending=[True, False]).groupby("store_id").head(TOP_WORDS)


def check_labels(path, reviews, sentences):
    key = pd.read_csv(LABELS / "sample_key_300.csv")
    data = key.merge(pd.read_csv(path, keep_default_na=False), on="item_id")
    index = pd.Series(reviews.index, index=pd.MultiIndex.from_frame(reviews[["source_db", "review_id"]]))
    data["row"] = index.loc[list(zip(data.source_db, data.review_id))].to_numpy()
    lookup = sentences.assign(sentence=sentences.text.str.strip()).drop_duplicates(["row", "sentence"])
    data = data.merge(lookup[["row", "sentence", "complaint", "score"]], on=["row", "sentence"], how="left", validate="m:1")
    assert data.complaint.notna().all()
    data = data.loc[data["문장 전체"].ne("판단 불가")]
    y, hit, w = data["문장 전체"].eq("부정"), data.complaint.astype(bool), data.sample_weight
    print(f"라벨 대조: 찾음 {(y & hit).sum()}/{y.sum()} · 맞음 {(y & hit).sum()}/{hit.sum()} · "
          f"보정 정밀도 {w[y & hit].sum() / w[hit].sum():.2f} · 보정 재현율 {w[y & hit].sum() / w[y].sum():.2f} · AUC {roc_auc_score(y, data.score):.3f}")


def main():
    reviews = load()
    sentences = split(reviews)
    print(f"리뷰 {len(reviews):,} · 문장 {len(sentences):,}")
    sentences["score"], sentences["complaint"] = score_complaints(reviews, sentences)
    low = reviews.rating.le(2.5).to_numpy()[sentences.row]
    high = reviews.rating.ge(4.5).to_numpy()[sentences.row]
    print(f"불만 문장: 전체 {sentences.complaint.mean():.1%} · 낮은 별점 {sentences.complaint[low].mean():.1%} · 높은 별점 {sentences.complaint[high].mean():.1%}")
    if len(sys.argv) > 1:
        check_labels(sys.argv[1], reviews, sentences)
    complaints, features = complaint_table(reviews, sentences), feature_table(reviews, sentences)

    profile = reviews.groupby("store_id").agg(
        store_name=("store_name", "first"), category=("category_small", "first"), reviews=("review_id", "size"),
        rated=("rating", "count"), low_star=("rating", lambda r: r.le(2.5).sum()))
    profile["features"] = features.groupby("store_id")[["word", "reports"]].apply(
        lambda g: ", ".join(f"{w}({n})" for w, n in g.itertuples(index=False)))
    profile["complaints"] = complaints.sort_values("reports", ascending=False).groupby("store_id")[["aspect", "reports"]].apply(
        lambda g: ", ".join(f"{a}({n})" for a, n in g.itertuples(index=False)))
    profile = profile.fillna({"features": "", "complaints": ""}).reset_index()
    profile["on_hold"] = profile.reviews < MIN_REVIEWS
    profile.to_csv(OUT / "store_profile_v0.csv", index=False, encoding="utf-8-sig")

    usable = profile.loc[~profile.on_hold]
    has = usable.complaints.ne("")
    print(f"가게 {len(profile):,} · 판단 보류 {profile.on_hold.sum():,} · 특징 있음 {usable.features.ne('').mean():.1%} · 반복 불만 {has.sum():,} ({has.mean():.1%})")
    print("속성별 불만 가게:", complaints.aspect.value_counts().to_dict())
    rated = usable.loc[usable.rated >= 5]
    share = rated.low_star / rated.rated
    print(f"낮은 별점 비율: 불만 가게 {share[has].mean():.1%} · 나머지 {share[~has].mean():.1%} (별점 5건 이상 {len(rated):,}곳)")


if __name__ == "__main__":
    main()
