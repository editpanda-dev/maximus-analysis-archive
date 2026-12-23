"""카페 태그: 리뷰 본문만으로 규칙 태그(cafe_tags_v0)를 맞히는 모델을 만들고, 떼어 둔 카페의 임시 라벨로 비교한다.

실행(순서대로)
  ~/.venvs/maximus/bin/python 분석/eval_cafe_tags_review_text_v0.py sample
  HF_HUB_OFFLINE=1 ~/.venvs/maximus-nlp/bin/python 분석/eval_cafe_tags_review_text_v0.py fit
  ~/.venvs/maximus/bin/python 분석/eval_cafe_tags_review_text_v0.py eval <라벨.csv>
출력: 데이터/검토/cafe_tags_v1/ (표본, 교차검증, 평가), 데이터/가공/store_level/cafe_tag_text_scores_v0.csv

약한 정답은 네이버 칩 비율 규칙이다. 교차검증 점수는 규칙을 얼마나 따라 하는지일 뿐 실제 정확도가 아니다.
칩은 모델 입력에 넣지 않는다. 평가용 카페 100곳은 학습과 교차검증에서 모두 뺀다.
양성이 MIN_POSITIVE곳보다 적은 태그는 학습하지 않는다.
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from review_filter import OUT as ROUTES, ROOT, SOURCES

STORE = ROOT / "데이터/가공/store_level"
OUT = ROOT / "데이터/검토/cafe_tags_v1"
SCORES = STORE / "cafe_tag_text_scores_v0.csv"
KURE = ("nlpai-lab/KURE-v1", "713cb98d202144a8b153da9fe023a4304a7fd097")
TAGS = ["카공·작업", "대화·모임", "감성·사진", "조용·차분", "뷰·야외", "디저트·베이커리", "커피·차 맛집", "가성비", "반려동물 동반", "아이 동반"]
STAY = TAGS[:4]
MIN_CHIPS, MIN_TEXTS, MIN_POSITIVE = 8, 8, 200
QUOTA = {"아이 동반": 8, "반려동물 동반": 8, "뷰·야외": 14, "그 밖의 태그": 50, "태그 없음": 20}


def load():
    """규칙 태그 표와 가게별 리뷰 목록. 칩과 본문이 모두 8건 이상인 카페만 쓴다."""
    rule = pd.read_csv(STORE / "cafe_tags_v0.csv", keep_default_na=False).set_index("store_id")
    routes = pd.read_csv(ROUTES / "review_routes.csv", usecols=["source_db", "review_id", "route"])
    routes = routes.loc[routes.source_db.eq("cafe") & routes.route.eq("EMBED")]
    reviews = pd.read_csv(SOURCES["cafe"], usecols=["review_id", "store_id", "review_text"]).merge(routes, on="review_id", validate="1:1")
    texts = reviews.groupby("store_id").review_text.agg(list)
    rule = rule.loc[(rule.n_chip_reviews >= MIN_CHIPS) & rule.index.isin(texts.index[texts.map(len) >= MIN_TEXTS])]
    y = pd.DataFrame({t: rule.tags.str.split("|").map(lambda x: t in x) for t in TAGS})
    return rule, y, texts.loc[rule.index]


def sample():
    rule, y, texts = load()
    stratum = pd.Series(np.select([y["아이 동반"], y["반려동물 동반"], y["뷰·야외"], y.any(axis=1)], list(QUOTA)[:4], "태그 없음"), index=y.index)
    picked = pd.concat([stratum[stratum.eq(k)].sample(n, random_state=0) for k, n in QUOTA.items()]).rename("stratum").to_frame()
    picked["stratum_n"] = picked.stratum.map(stratum.value_counts())
    picked["draw_n"] = picked.stratum.map(QUOTA)
    picked["probability"] = picked.draw_n / picked.stratum_n
    picked = picked.sample(frac=1, random_state=1).reset_index()
    picked.insert(0, "item_id", [f"c{i:03d}" for i in range(1, len(picked) + 1)])
    OUT.mkdir(parents=True, exist_ok=True)
    assert not (OUT / "eval_sample_key.csv").exists()
    picked.to_csv(OUT / "eval_sample_key.csv", index=False, encoding="utf-8-sig")
    print(f"대상 카페 {len(rule):,} · 리뷰 {texts.map(len).sum():,}")
    print(picked.drop_duplicates("stratum")[["stratum", "stratum_n", "draw_n"]].to_string(index=False))
    print("규칙 해당 수", y.sum().to_dict())


def fit():
    import torch
    from kiwipiepy import Kiwi
    from sentence_transformers import SentenceTransformer
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.model_selection import GroupKFold

    rule, y, texts = load()
    held = set(pd.read_csv(OUT / "eval_sample_key.csv").store_id)
    train = y.index[~y.index.isin(held)]
    tags = [t for t in TAGS if y.loc[train, t].sum() >= MIN_POSITIVE]
    kiwi, docs = Kiwi(), []
    for r in texts:
        docs.append(" ".join(t.form for t in kiwi.tokenize(" ".join(r)) if t.tag.startswith(("NNG", "NNP", "VA", "XR"))))
    words = TfidfVectorizer(analyzer=str.split, min_df=3, sublinear_tf=True).fit_transform(docs)
    print(f"단어 {words.shape}", flush=True)

    cache = ROOT / "데이터/캐시/cafe_kure_mean_v0.npz"
    if cache.exists() and list(np.load(cache, allow_pickle=True)["ids"]) == list(texts.index):
        vectors = np.load(cache, allow_pickle=True)["vectors"]
    else:
        encoder = SentenceTransformer(KURE[0], revision=KURE[1], device="mps" if torch.backends.mps.is_available() else "cpu")
        encoder.max_seq_length = 192
        flat, parts, start = [t for r in texts for t in r], [], time.time()
        for i in range(0, len(flat), 4096):
            parts.append(encoder.encode(flat[i:i + 4096], batch_size=32, normalize_embeddings=True, show_progress_bar=False))
            done = min(i + 4096, len(flat))
            print(f"KURE {done:,}/{len(flat):,} · {time.time() - start:.0f}초 · 남은 시간 약 {(time.time() - start) / done * (len(flat) - done) / 60:.0f}분", flush=True)
            torch.mps.empty_cache()
        ends = np.cumsum(texts.map(len))
        vectors = np.stack([v.mean(0) for v in np.split(np.concatenate(parts), ends[:-1])])
        np.savez(cache, ids=np.array(texts.index, dtype=object), vectors=vectors)

    at = pd.Series(range(len(y)), index=y.index)
    rows, scores = [], pd.DataFrame(index=y.index)
    folds = list(GroupKFold(5, shuffle=True, random_state=0).split(train, groups=train))
    for name, X in {"단어": words, "KURE": vectors}.items():
        for tag in tags:
            target = y[tag].to_numpy()
            out = pd.Series(np.nan, index=y.index)
            for a, b in folds:
                i, j = at[train[a]].to_numpy(), at[train[b]].to_numpy()
                out[train[b]] = LogisticRegression(C=10, max_iter=5000).fit(X[i], target[i]).decision_function(X[j])
            i, j = at[train].to_numpy(), at[~at.index.isin(train)].to_numpy()
            out.iloc[j] = LogisticRegression(C=10, max_iter=5000).fit(X[i], target[i]).decision_function(X[j])
            scores[f"{name}_{tag}"] = out  # 모든 카페의 점수가 그 카페를 배우지 않은 모델에서 나온다
            t, s = target[i], out[train]
            rows.append({"방법": name, "tag": tag, "n": len(t), "해당": int(t.sum()), "규칙 재현 AUC": roc_auc_score(t, s)})
        print(name, "끝", flush=True)
    table = pd.DataFrame(rows)
    table.round(4).to_csv(OUT / "rule_cv.csv", index=False, encoding="utf-8-sig")
    scores.round(4).to_csv(SCORES, encoding="utf-8-sig")
    print(table.pivot(index="tag", columns="방법", values="규칙 재현 AUC").reindex(tags).round(3).to_string())
    print("학습 안 함:", [t for t in TAGS if t not in tags])


def evaluate(path):
    rule, y, _ = load()
    key = pd.read_csv(OUT / "eval_sample_key.csv")
    labels = key.merge(pd.read_csv(path, keep_default_na=False), on="item_id", validate="1:1").set_index("store_id")
    text = pd.read_csv(SCORES).set_index("store_id")
    rng, rows = np.random.default_rng(0), []
    for tag in TAGS:
        base = rule[f"score_{tag}"].where(~(rule.takeout.astype(str).eq("True") & (tag in STAY)), 0)
        methods = {"규칙": base.rank(pct=True)}
        if f"단어_{tag}" in text:
            for m in ("단어", "KURE"):
                methods[m] = text[f"{m}_{tag}"].rank(pct=True)
            for m in ("단어", "KURE"):
                methods[f"규칙+{m}"] = (methods["규칙"] + methods[m]) / 2
        known = labels.loc[labels[tag].isin(["해당", "아님"])]
        truth = known[tag].eq("해당").to_numpy()
        hit = y.loc[known.index, tag].to_numpy()
        if min(truth.sum(), (~truth).sum()) < 5:
            rows.append({"tag": tag, "방법": "규칙", "해당": truth.sum(), "아님": (~truth).sum(), "규칙 태그 맞음": (hit & truth).sum(), "규칙 태그 수": hit.sum()})
            continue
        s = pd.DataFrame(methods).loc[known.index].to_numpy()
        picks = [p for p in rng.integers(0, len(truth), (2000, len(truth))) if 0 < truth[p].sum() < len(p)]
        boot = np.array([[roc_auc_score(truth[p], s[p, k]) for k in range(s.shape[1])] for p in picks])
        for k, m in enumerate(methods):
            low, high = np.percentile(boot[:, k], [2.5, 97.5])
            dlow, dhigh = np.percentile(boot[:, k] - boot[:, 0], [2.5, 97.5])
            rows.append({"tag": tag, "방법": m, "해당": truth.sum(), "아님": (~truth).sum(), "AUC": roc_auc_score(truth, s[:, k]), "하한": low, "상한": high,
                         "규칙과 차이 하한": dlow, "규칙과 차이 상한": dhigh, "규칙 태그 맞음": (hit & truth).sum(), "규칙 태그 수": hit.sum()})
    table = pd.DataFrame(rows)
    table.round(4).to_csv(OUT / "eval_methods.csv", index=False, encoding="utf-8-sig")
    print(table.round(3).to_string(index=False))


if __name__ == "__main__":
    {"sample": sample, "fit": fit}[sys.argv[1]]() if sys.argv[1] != "eval" else evaluate(sys.argv[2])
