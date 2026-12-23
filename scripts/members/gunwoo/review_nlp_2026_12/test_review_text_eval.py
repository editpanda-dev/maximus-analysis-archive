"""실행: ~/.venvs/maximus/bin/python -m pytest -q 분석/test_review_text_eval.py (가짜 자료만 쓴다)"""
import numpy as np
import pandas as pd
import pytest

from build_distinct_stores_v0 import in_name, score, split_features
from eval_combined_vs_base_v0 import compare, top


def rows(base, new, y):
    base, new, y = map(np.array, (base, new, y))
    k = int((base > 0).sum())
    return pd.DataFrame({"tag": "가짜 태그", "store_id": range(len(y)), "y": y, "base": base, "new": new,
                         "base_yes": base > 0, "new_yes": new > 0, "base_tag": base > 0, "new_tag": top(new, k)})


def test_top_picks_exactly_k():
    assert top([0.1, 0.9, 0.5], 2).tolist() == [False, True, True]
    assert top([0.1, 0.9], 0).sum() == 0


def test_same_model_has_zero_difference():
    s = [2, -1, 1, -2, 3, -3]
    table = compare(rows(s, s, [1, 0, 0, 1, 1, 0]), draws=50)
    assert table[[c for c in table if c.endswith(("차이", "하한", "상한"))]].abs().to_numpy().max() == 0


def test_better_model_wins_with_same_tag_count():
    y = [1, 1, 1, 0, 0, 0]
    table = compare(rows([1, 1, -1, 1, -1, -1], [3, 2, 1, -1, -2, -3], y), draws=50).iloc[0]
    assert table["AUC 결합"] == 1 and table["AUC 차이"] > 0
    assert (table["같은 수 맞음 기존"], table["같은 수 맞음 결합"]) == (2, 3)
    assert table["붙인 수 기존"] == table["붙인 수 결합"] == 3


def test_feature_words():
    stores = pd.DataFrame({"features": ["만두(3), 콩국(2)", np.nan]}, index=pd.Index(["a", "b"], name="store_id"))
    assert split_features(stores).to_dict("list") == {"store_id": ["a", "a"], "word": ["만두", "콩국"], "n": [3, 2]}


@pytest.mark.parametrize("word, expected", [("만두", True), ("가나만두집본점", True), ("콩국", False)])
def test_in_name(word, expected):
    assert in_name(word, ["가나 만두집", np.nan]) is expected


def test_rarer_and_more_frequent_words_score_higher():
    assert score(5, 10, 10, 1000) > score(5, 10, 100, 1000)
    assert score(8, 10, 10, 1000) > score(5, 10, 10, 1000)
