"""점포 태그(느좋·감성 모임 등)에 리뷰 본문을 넣으면 적중률이 오르는지 비교한다.

실행: HF_HUB_OFFLINE=1 ~/.venvs/maximus-nlp/bin/python 분석/eval_tags_review_text_v0.py [--roberta]
출력: 데이터/검토/store_level/tag_review_text_v0.csv, tag_review_text_v0_pred.csv

방법
  현행       v3 피처(Jev 원자 판단 + 칩 순위 + 프랜차이즈) 로지스틱
  단어       가게 리뷰 전체의 명사·형용사 TF-IDF 로지스틱
  KURE       리뷰별 KURE-v1 임베딩의 가게 평균 + 로지스틱
  RoBERTa    klue/roberta-base를 태그 5개 동시에 파인튜닝 (리뷰 묶음 256토큰, 예측은 4묶음 평균)
  현행+X     두 모델 로짓의 단순 평균 (추가 학습 없음)
평가
  1) 학습 라벨: 가게 단위 5겹. 모든 방법이 같은 묶음을 쓴다. 남긴 가게는 다수결로 채점한다.
  2) 감사 150곳: 학습에 없는 가게. 태그별 약 30곳이라 방향만 본다.
설정은 미리 고정했고 이 점수로 고르지 않았다.
"""
import sys
import time

import numpy as np
import pandas as pd
import torch
from kiwipiepy import Kiwi
from sentence_transformers import SentenceTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from build_tags_v5 import labels_with_r5
from eval_star_label_models_v0 import DEVICE, KURE, ROBERTA
from eval_tags_pooled import C, REVIEW, TAGS, features, majority
from review_filter import OUT as ROUTES, SOURCES

AUDIT = REVIEW / "tag_audit_v6/audit_answers_all150_20261210.csv"
OUT = REVIEW / "tag_review_text_v0.csv"


def load_texts(stores):
    routes = pd.read_csv(ROUTES / "review_routes.csv", usecols=["source_db", "review_id", "store_id", "route"])
    routes = routes.loc[routes.store_id.isin(stores) & routes.route.eq("EMBED")]
    parts = [pd.read_csv(p, usecols=["review_id", "review_text"]).assign(source_db=n) for n, p in SOURCES.items()]
    return routes.merge(pd.concat(parts), on=["source_db", "review_id"]).groupby("store_id").review_text.agg(list)


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def fit_linear(X, c):
    def run(train, ids):
        out = pd.DataFrame(index=ids, columns=TAGS, dtype=float)
        for tag in TAGS:
            t = train.loc[train.tag.eq(tag)]
            out[tag] = LogisticRegression(C=c, max_iter=5000).fit(X.loc[t.store_id], t.y).decision_function(X.loc[ids])
        return out
    return run


def fit_roberta(texts):
    tokenizer = AutoTokenizer.from_pretrained(ROBERTA[0], revision=ROBERTA[1])

    def bundle(ids, rng):
        joined = [" ".join(rng.permutation(np.array(texts[i], dtype=object))) for i in ids]
        return tokenizer(joined, padding=True, truncation=True, max_length=256, return_tensors="pt").to(DEVICE)

    def run(train, ids):
        torch.manual_seed(0)
        rng, start = np.random.default_rng(0), time.time()
        target = train.pivot_table(index="store_id", columns="tag", values="y", aggfunc="mean").reindex(columns=TAGS)
        model = AutoModelForSequenceClassification.from_pretrained(ROBERTA[0], revision=ROBERTA[1], num_labels=len(TAGS)).to(DEVICE)
        optimizer = torch.optim.AdamW(model.parameters(), lr=3e-5, weight_decay=0.01)
        model.train()
        for _ in range(6):
            order = rng.permutation(target.index.to_numpy())
            for i in range(0, len(order), 16):
                y = torch.tensor(target.loc[order[i:i + 16]].to_numpy(), dtype=torch.float32, device=DEVICE)
                known = ~torch.isnan(y)
                raw = model(**bundle(order[i:i + 16], rng)).logits
                loss = torch.nn.functional.binary_cross_entropy_with_logits(raw[known], y[known])
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                optimizer.zero_grad()
        model.eval()
        with torch.no_grad():
            out = sum(np.concatenate([model(**bundle(ids[i:i + 32], rng)).logits.cpu().numpy() for i in range(0, len(ids), 32)])
                      for _ in range(4)) / 4
        print(f"  RoBERTa 1회 {time.time() - start:.0f}초", flush=True)
        torch.mps.empty_cache()
        return pd.DataFrame(out, index=ids, columns=TAGS)
    return run


def mean_auc(truth, pred, rows=None):
    values = []
    for tag in TAGS:
        t = truth[tag].dropna()
        if rows is not None:
            t = t.reindex(rows[rows.isin(t.index)])
        if t.nunique() == 2:
            values.append(roc_auc_score(t, pred.loc[t.index, tag]))
    return np.mean(values)


def main():
    base = features()[0]["v3"]
    labels = labels_with_r5()
    audit = pd.read_csv(AUDIT).dropna(subset=["y"])
    texts = load_texts(set(labels.store_id) | set(audit.store_id))
    usable = base.index.intersection(texts.index)
    labels = labels.loc[labels.tag.isin(TAGS) & labels.store_id.isin(usable)]
    audit = audit.loc[audit.store_id.isin(usable)]
    stores = pd.Index(sorted(set(labels.store_id) | set(audit.store_id)))
    texts = texts.loc[stores]
    print(f"학습 라벨 {len(labels):,}개 · 가게 {labels.store_id.nunique()} · 감사 {len(audit)} · 리뷰 {texts.map(len).sum():,}", flush=True)

    kiwi = Kiwi()
    docs = [" ".join(t.form for t in kiwi.tokenize(" ".join(r)) if t.tag.startswith(("NNG", "NNP", "VA", "XR"))) for r in texts]
    words = TfidfVectorizer(analyzer=str.split, min_df=3, sublinear_tf=True).fit_transform(docs)  # 라벨을 쓰지 않는다
    start = time.time()
    encoder = SentenceTransformer(KURE[0], revision=KURE[1], device=DEVICE)
    encoder.max_seq_length = 192
    flat = encoder.encode([t for r in texts for t in r], batch_size=32, normalize_embeddings=True)
    ends = np.cumsum(texts.map(len))
    vectors = np.stack([v.mean(0) for v in np.split(flat, ends[:-1])])
    print(f"KURE {time.time() - start:.0f}초", flush=True)
    del encoder
    torch.mps.empty_cache()

    methods = {"현행": fit_linear(base, C),
               "단어": fit_linear(pd.DataFrame(words.toarray(), index=stores), 10),
               "KURE": fit_linear(pd.DataFrame(vectors, index=stores), 10)}
    if "--roberta" in sys.argv:
        methods["RoBERTa"] = fit_roberta(texts)

    train_ids = pd.Index(labels.store_id.unique())
    folds = list(GroupKFold(5, shuffle=True, random_state=0).split(train_ids, groups=train_ids))
    truth = {"학습 라벨 5겹": pd.DataFrame({t: majority(labels.loc[labels.tag.eq(t)]) for t in TAGS}),
             "감사 150": audit.pivot(index="store_id", columns="tag", values="y").reindex(columns=TAGS)}
    preds = {k: {} for k in truth}
    for name, run in methods.items():
        preds["학습 라벨 5겹"][name] = pd.concat([run(labels.loc[labels.store_id.isin(train_ids[a])], train_ids[b]) for a, b in folds])
        preds["감사 150"][name] = run(labels.loc[~labels.store_id.isin(audit.store_id)], truth["감사 150"].index)
    for p in preds.values():
        for name in list(p)[1:]:
            p[f"현행+{name}"] = (p["현행"] + p[name]) / 2
        if "RoBERTa" in p:
            p["현행+KURE+RoBERTa"] = (p["현행"] + p["KURE"] + p["RoBERTa"]) / 3

    rows, saved = [], []
    for sample, p in preds.items():
        for name, pred in p.items():
            hits = []
            for tag in TAGS:
                y = truth[sample][tag].dropna()
                s = pred.loc[y.index, tag]
                sure = s > logit(np.array(0.7))
                rows.append({"평가": sample, "방법": name, "tag": tag, "n": len(y), "해당": int(y.sum()), "AUC": roc_auc_score(y, s),
                             "정확도": ((s > 0) == (y == 1)).mean(), "확정 수": int(sure.sum()), "확정 적중": y[sure].mean()})
                saved.append(pd.DataFrame({"평가": sample, "방법": name, "tag": tag, "store_id": y.index, "y": y.values, "logit": s.values}))
    table = pd.DataFrame(rows)
    table.round(4).to_csv(OUT, index=False, encoding="utf-8-sig")
    pd.concat(saved).to_csv(OUT.with_stem(OUT.stem + "_pred"), index=False, encoding="utf-8-sig")
    for sample, g in table.groupby("평가", sort=False):
        print(f"\n[{sample}] AUC")
        print(g.pivot(index="방법", columns="tag", values="AUC").reindex(preds[sample])[TAGS].assign(평균=lambda d: d.mean(axis=1)).round(3).to_string())
        print(g.groupby("방법", sort=False)[["정확도"]].mean().round(3).T.to_string())
        rng, ids = np.random.default_rng(0), truth[sample].index
        for name in list(preds[sample])[1:]:
            diff = []
            for _ in range(500):
                pick = pd.Series(rng.choice(ids, len(ids)))
                diff.append(mean_auc(truth[sample], preds[sample][name], pick) - mean_auc(truth[sample], preds[sample]["현행"], pick))
            print(f"  {name} - 현행: 평균 AUC 차이 95% 구간 {np.percentile(diff, [2.5, 97.5]).round(3)}")


if __name__ == "__main__":
    main()
