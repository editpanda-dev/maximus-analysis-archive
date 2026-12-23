"""리뷰 문장 감성 시범 비교 (TF-IDF). 라벨 300문장을 5겹 교차검증한다.

실행: ~/.venvs/maximus/bin/python 분석/eval_review_sentiment_v0.py <라벨.csv>
라벨 열: item_id, 문장 전체, 맛, 가격, 서비스, 분위기, 청결, 대기 (빈칸 = 언급 없음)

비교
    규칙   PR #15 불만 정규식 (부정만)
    A1     라벨 300문장으로만 학습한 TF-IDF + 로지스틱
    A2     별점 있는 리뷰로 학습한 긍정·부정 점수 -> 라벨로 3분류 경계만 학습
속성은 사전으로 찾고 문장 감성을 붙이는 방법과, 속성별로 직접 학습하는 방법을 비교한다.
"""
import re
import sys
import time

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_recall_fscore_support
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline

from build_review_label_sheet import ASPECTS, OUT, load_embed_reviews
from eval_review_quality_floor import review_issues

CLASSES = ["긍정", "부정", "중립"]
SEEDS = range(5)
ASPECT_WORDS = {
    "맛": r"맛|짜|달달|달콤|담백|고소|매콤|매워|느끼|쫄깃|부드러|바삭|신선|육즙|퍽퍽|질기|싱거|풍미",
    "가격": r"가격|가성비|비싸|비싼|저렴|싸고|싸서|\d\s*만?\s*원|혜자|돈\s*아깝",
    "서비스": r"친절|사장|직원|서비스|응대|서빙|알바|무례|사모님|이모님",
    "분위기": r"분위기|인테리어|아늑|조용|시끄|감성|뷰|음악|예쁘|이쁘|넓|좁|자리|좌석",
    "청결": r"깨끗|청결|깔끔|위생|더럽|더러|지저분|벌레|머리카락|이물질",
    "대기": r"웨이팅|대기|기다|줄\s*서|줄이|오래\s*걸|금방\s*나|빨리\s*나|늦게\s*나",
}


def tfidf(min_df):
    return TfidfVectorizer(analyzer="char", ngram_range=(2, 4), sublinear_tf=True, min_df=min_df, max_features=300_000)


def star_model(excluded_stores):
    reviews = load_embed_reviews()
    reviews = reviews.loc[~reviews.store_id.isin(excluded_stores)]
    low = reviews.loc[reviews.rating.le(2.5)]
    high = reviews.loc[reviews.rating.ge(4.5)].sample(3 * len(low), random_state=0)
    train = pd.concat([low, high])
    model = make_pipeline(tfidf(5), LogisticRegression(C=2, max_iter=1000, class_weight="balanced"))
    return model.fit(train.review_text, train.rating.le(2.5)), len(low), len(high)


def predict_cv(model, x, y, seed):
    folds = StratifiedKFold(5, shuffle=True, random_state=seed)
    return cross_val_predict(model, x, y, cv=folds)


def scores(y, pred, weight=None):
    p, r, _, _ = precision_recall_fscore_support(y, pred, labels=["부정"], sample_weight=weight, zero_division=0)
    macro = f1_score(y, pred, labels=CLASSES, average="macro", sample_weight=weight, zero_division=0)
    return {"Macro F1": macro, "부정 재현율": r[0], "부정 정밀도": p[0]}


def bootstrap_difference(y, a, b):
    rng, n = np.random.default_rng(0), len(y)
    picks = [rng.integers(0, n, n) for _ in range(2000)]
    diff = [scores(y[i], b[i])["Macro F1"] - scores(y[i], a[i])["Macro F1"] for i in picks]
    return np.percentile(diff, [2.5, 97.5])


def main():
    key = pd.read_csv(OUT / "sample_key_300.csv")
    data = key.merge(pd.read_csv(sys.argv[1], keep_default_na=False), on="item_id", validate="1:1")
    print("문장 전체:", pd.crosstab(data.low, data["문장 전체"]).to_dict("index"))
    print("부정 비율 추정(표본 보정):",
          round(np.average(data["문장 전체"].eq("부정"), weights=data.sample_weight), 3))
    star, n_low, n_high = star_model(set(data.store_id))
    print(f"별점 학습: 부정 {n_low:,} · 긍정 {n_high:,}")

    use = data.loc[data["문장 전체"].isin(CLASSES)].reset_index(drop=True)
    y, text, weight = use["문장 전체"].to_numpy(), use.sentence.to_numpy(), use.sample_weight.to_numpy()
    margin = star.decision_function(text)
    feature = np.column_stack([margin, np.abs(margin), np.log1p([len(t) for t in text])])
    a1 = make_pipeline(tfidf(1), LogisticRegression(C=10, max_iter=2000, class_weight="balanced"))
    a2 = LogisticRegression(max_iter=2000, class_weight="balanced")
    predictions = {
        "규칙": [np.array(["부정" if any(True for _ in review_issues(t)) else "중립" for t in text], dtype=object)],
        "A1 라벨만": [predict_cv(a1, text, y, s) for s in SEEDS],
        "A2 별점+라벨": [predict_cv(a2, feature, y, s) for s in SEEDS],
    }
    rows = []
    for name, preds in predictions.items():
        for scope, mask, w in (("표본 300", slice(None), None), ("일반 리뷰", ~use.low.to_numpy(), None),
                               ("실제 비율 보정", slice(None), weight)):
            values = pd.DataFrame([scores(y[mask], p[mask], w) for p in preds]).mean()
            rows.append({"방법": name, "범위": scope, **values.round(3)})
    print(pd.DataFrame(rows).to_string(index=False))
    a1_pred, a2_pred = predictions["A1 라벨만"][0], predictions["A2 별점+라벨"][0]
    print("A2-A1 Macro F1 95% 구간:", bootstrap_difference(y, a1_pred, a2_pred).round(3))
    print(pd.crosstab(y, a2_pred, rownames=["정답"], colnames=["A2"]))

    sentence_label = pd.Series(a2_pred, index=use.item_id)
    use = use.assign(pred=a2_pred)
    rows = []
    for aspect in ASPECTS:
        truth = use[aspect].where(use[aspect].isin(["긍정", "부정"]), "없음").to_numpy()
        found = use.sentence.str.contains(ASPECT_WORDS[aspect]).to_numpy()
        by_words = np.where(found & (use.pred != "중립"), use.pred, "없음")
        counts = pd.Series(truth).value_counts()
        row = {"속성": aspect, "긍정 수": counts.get("긍정", 0), "부정 수": counts.get("부정", 0)}
        learned = predict_cv(a1, text, truth, 0) if counts.min() >= 5 and len(counts) == 3 else None
        for name, pred in (("사전", by_words), ("학습", learned)):
            for value in ("긍정", "부정"):
                row[f"{name} {value}F1"] = None if pred is None else round(
                    f1_score(truth, pred, labels=[value], average="macro", zero_division=0), 2)
        rows.append(row)
    print(pd.DataFrame(rows).to_string(index=False))

    wrong = use.loc[use.pred.ne(use["문장 전체"]), ["item_id", "low", "문장 전체", "pred", "sentence"]]
    wrong.to_csv(OUT / "errors_a2_v0.csv", index=False, encoding="utf-8-sig")
    start = time.perf_counter()
    star.decision_function(np.resize(text, 10_000))
    print(f"1만 문장 {time.perf_counter() - start:.1f}초 · 오답 {len(wrong)}개 -> errors_a2_v0.csv")


if __name__ == "__main__":
    main()
