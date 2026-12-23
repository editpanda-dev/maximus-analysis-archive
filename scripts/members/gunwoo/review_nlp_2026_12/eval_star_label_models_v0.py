"""별점을 정답으로 학습한 세 모델 비교: TF-IDF, KURE-v1(고정 임베딩), klue/roberta-base(파인튜닝).

실행: HF_HUB_OFFLINE=1 ~/.venvs/maximus-nlp/bin/python 분석/eval_star_label_models_v0.py <라벨.csv>
출력: 데이터/검토/review_sentiment/star_models_v0.csv, star_models_sentences_v0.csv

별점 2.5 이하 = 부정, 4.5 이상 = 긍정. 3.0~4.0은 뜻이 갈려 쓰지 않는다.
학습·검증·시험은 점포가 겹치지 않고, 라벨 300문장의 점포는 모두 뺀다. 세 모델의 학습 자료는 같다.
시험 점수는 실제 별점 비율로 보정하고, 기준값은 검증셋에서만 정한다.
"""
import sys
import time

import numpy as np
import pandas as pd
import torch
from sentence_transformers import SentenceTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve, precision_recall_fscore_support, roc_auc_score
from sklearn.pipeline import make_pipeline
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

from build_review_label_sheet import OUT, load_embed_reviews
from eval_review_sentiment_v0 import CLASSES, SEEDS, predict_cv, scores, tfidf

KURE = ("nlpai-lab/KURE-v1", "713cb98d202144a8b153da9fe023a4304a7fd097")
ROBERTA = ("klue/roberta-base", "02f94ba5e3fcb7e2a58a390b8639b0fac974a8da")
SIZES = {"test": 1000, "valid": 800, "train": 6000}  # 부정·긍정 각각
MAX_TOKENS = 128
DEVICE = "mps" if torch.backends.mps.is_available() else "cpu"


def make_splits(excluded):
    reviews = load_embed_reviews()
    reviews = reviews.loc[reviews.rating.le(2.5) | reviews.rating.ge(4.5)]
    prior = reviews.low.mean()
    reviews = reviews.loc[~reviews.store_id.isin(excluded)]
    stores = pd.Series(reviews.store_id.unique()).sample(frac=1, random_state=0)
    group = pd.Series(np.select([np.arange(len(stores)) < .15 * len(stores), np.arange(len(stores)) < .27 * len(stores)],
                                ["test", "valid"], "train"), index=stores)
    reviews["split"] = reviews.store_id.map(group)
    parts = {}
    for name, size in SIZES.items():
        rows = reviews.loc[reviews.split.eq(name)]
        parts[name] = pd.concat([g.sample(min(size, len(g)), random_state=0) for _, g in rows.groupby("low")]).sample(frac=1, random_state=0)
        print(name, parts[name].low.value_counts().to_dict(), flush=True)
    return parts, prior


def star_scores(valid_y, valid_s, test_y, test_s, prior):
    def weight(y):
        return np.where(y, prior / y.mean(), (1 - prior) / (1 - y.mean()))
    p, r, t = precision_recall_curve(valid_y, valid_s, sample_weight=weight(valid_y))
    cut = t[np.argmax((2 * p * r / np.maximum(p + r, 1e-9))[:-1])]
    p, r, f, _ = precision_recall_fscore_support(test_y, test_s >= cut, average="binary", sample_weight=weight(test_y))
    return {"PR-AUC": average_precision_score(test_y, test_s, sample_weight=weight(test_y)),
            "ROC-AUC": roc_auc_score(test_y, test_s), "부정 F1": f, "부정 재현율": r, "부정 정밀도": p}


def pick_c(build, parts, inputs):
    fits = [build(c).fit(inputs["train"], parts["train"].low) for c in (0.3, 1, 3, 10)]
    return max(fits, key=lambda m: roc_auc_score(parts["valid"].low, m.decision_function(inputs["valid"])))


def finetune(texts, labels, seed):
    torch.manual_seed(seed)
    tokenizer = AutoTokenizer.from_pretrained(ROBERTA[0], revision=ROBERTA[1])
    model = AutoModelForSequenceClassification.from_pretrained(ROBERTA[0], revision=ROBERTA[1], num_labels=2).to(DEVICE)
    epochs, batch = 2, 32
    steps = epochs * int(np.ceil(len(texts) / batch))
    optimizer = torch.optim.AdamW(model.parameters(), lr=3e-5, weight_decay=0.01)
    schedule = get_linear_schedule_with_warmup(optimizer, steps // 10, steps)
    rng = np.random.default_rng(seed)
    model.train()
    for _ in range(epochs):
        order = rng.permutation(len(texts))
        for i in range(0, len(order), batch):
            pick = order[i:i + batch]
            x = tokenizer([texts[j] for j in pick], padding=True, truncation=True, max_length=MAX_TOKENS, return_tensors="pt").to(DEVICE)
            loss = model(**x, labels=torch.tensor(labels[pick], device=DEVICE)).loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            schedule.step()
            optimizer.zero_grad()
    model.eval()

    @torch.no_grad()
    def score(items):
        out = []
        for i in range(0, len(items), 64):
            x = tokenizer(list(items[i:i + 64]), padding=True, truncation=True, max_length=MAX_TOKENS, return_tensors="pt").to(DEVICE)
            logits = model(**x).logits
            out.append((logits[:, 1] - logits[:, 0]).float().cpu().numpy())
        return np.concatenate(out)
    return score


def main():
    key = pd.read_csv(OUT / "sample_key_300.csv")
    labels = key.merge(pd.read_csv(sys.argv[1], keep_default_na=False), on="item_id", validate="1:1")
    labels = labels.loc[labels["문장 전체"].isin(CLASSES)].reset_index(drop=True)
    parts, prior = make_splits(set(key.store_id))
    print(f"실제 부정 비율(별점 기준) {prior:.3f}", flush=True)
    text = {k: v.review_text.tolist() for k, v in parts.items()} | {"label": labels.sentence.tolist()}
    results = {}

    start = time.time()
    model = pick_c(lambda c: make_pipeline(tfidf(3), LogisticRegression(C=c, max_iter=2000)), parts, text)
    results["TF-IDF"] = {k: model.decision_function(text[k]) for k in ("valid", "test", "label")}
    print(f"TF-IDF {time.time() - start:.0f}초", flush=True)

    start = time.time()
    encoder = SentenceTransformer(KURE[0], revision=KURE[1], device=DEVICE)
    encoder.max_seq_length = MAX_TOKENS
    vectors = {k: encoder.encode(v, batch_size=64, normalize_embeddings=True) for k, v in text.items()}
    model = pick_c(lambda c: LogisticRegression(C=c * 10, max_iter=5000), parts, vectors)
    results["KURE"] = {k: model.decision_function(vectors[k]) for k in ("valid", "test", "label")}
    print(f"KURE {time.time() - start:.0f}초 ({sum(map(len, text.values())):,}건)", flush=True)
    del encoder
    torch.mps.empty_cache()

    for seed in range(3):
        start = time.time()
        score = finetune(text["train"], parts["train"].low.to_numpy().astype(int), seed)
        trained = time.time() - start
        results[f"RoBERTa 시드{seed}"] = {k: score(text[k]) for k in ("valid", "test", "label")}
        print(f"RoBERTa 시드{seed} 학습 {trained:.0f}초 · 예측 {time.time() - start - trained:.0f}초", flush=True)
        del score
        torch.mps.empty_cache()

    y, weight = labels["문장 전체"].to_numpy(), labels.sample_weight.to_numpy()
    table, saved = [], labels[["item_id", "low", "문장 전체", "sentence"]].copy()

    def sentence_scores(features):
        preds = [predict_cv(LogisticRegression(max_iter=5000, class_weight="balanced", C=10), features, y, s) for s in SEEDS]
        plain = pd.DataFrame([scores(y, p) for p in preds]).mean()
        real = pd.DataFrame([scores(y, p, weight) for p in preds]).mean()
        return {f"문장 {k}": v for k, v in plain.items()} | {f"문장(보정) {k}": v for k, v in real.items()}, preds[0]

    length = np.log1p([len(t) for t in text["label"]])
    for name, s in results.items():
        extra, saved[name] = sentence_scores(np.column_stack([s["label"], np.abs(s["label"]), length]))
        table.append({"모델": name, **star_scores(parts["valid"].low.to_numpy(), s["valid"], parts["test"].low.to_numpy(), s["test"], prior), **extra})
    extra, saved["KURE 라벨만"] = sentence_scores(vectors["label"])
    table.append({"모델": "KURE 라벨만(별점 없이)", **extra})
    table = pd.DataFrame(table)
    table.round(4).to_csv(OUT / "star_models_v0.csv", index=False, encoding="utf-8-sig")
    saved.to_csv(OUT / "star_models_sentences_v0.csv", index=False, encoding="utf-8-sig")
    print(table.round(3).T.to_string(header=False))

    # 점포 단위 부트스트랩: 별점 시험셋 PR-AUC 차이
    test, rng = parts["test"], np.random.default_rng(0)
    rows = list(test.reset_index(drop=True).groupby("store_id").indices.values())
    truth = test.low.to_numpy()
    w = np.where(truth, prior / truth.mean(), (1 - prior) / (1 - truth.mean()))
    s = {"TF-IDF": results["TF-IDF"]["test"], "KURE": results["KURE"]["test"], "RoBERTa": results["RoBERTa 시드0"]["test"]}
    for a, b in (("TF-IDF", "KURE"), ("TF-IDF", "RoBERTa"), ("KURE", "RoBERTa")):
        diff = []
        for _ in range(500):
            i = np.concatenate([rows[j] for j in rng.integers(0, len(rows), len(rows))])
            diff.append(average_precision_score(truth[i], s[b][i], sample_weight=w[i]) - average_precision_score(truth[i], s[a][i], sample_weight=w[i]))
        print(f"{b} - {a} PR-AUC 95% 구간 {np.percentile(diff, [2.5, 97.5]).round(3)}")


if __name__ == "__main__":
    main()
