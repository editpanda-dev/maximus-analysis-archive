"""실행: ~/.venvs/maximus/bin/python -m pytest -q 분석/test_review_filter.py"""
import pandas as pd
import pytest

from review_filter import route_reviews, summarize_stores


def run(*rows):
    """rows: (store_id, 본문, 방문일)"""
    frame = pd.DataFrame(rows, columns=["store_id", "review_text", "visit_date"])
    return route_reviews(frame.assign(review_id=range(len(frame)), match_status="address"))


@pytest.mark.parametrize("text, route, weight", [
    (None, "EMPTY", 0),
    ("  ", "EMPTY", 0),
    ("맛있어요", "COUNT_ONLY", 0),
    ("불친절해요", "EMBED", 1),
    ("국물이 진하고 고기도 부드러웠어요", "EMBED", 1),
    ("리뷰 이벤트 참여하고 음료 받았어요", "EMBED", 0.5),
    ("리뷰 쓰면 음료 서비스로 주셔서 좋았어요", "EMBED", 0.5),
    ("리뷰이벤트 없었지만 파전이 바삭해서 적습니다", "EMBED", 1),
    ("리뷰 이벤트 아니고 제 돈으로 냉면 먹었어요", "EMBED", 1),
    ("리뷰 이벤트 참여했는데 직원이 불친절했어요", "EMBED", 1),
])
def test_single_review(text, route, weight):
    row = run(("s1", text, "2026-10-01")).iloc[0]
    assert (row.route, row.weight) == (route, weight)


SAME = "국물이 진하고 고기도 부드러웠어요"


@pytest.mark.parametrize("second, route", [
    (("s1", SAME + "!", "2026-10-20"), "DUPLICATE"),
    (("s1", SAME, "2026-12-20"), "EMBED"),
    (("s2", SAME, "2026-10-20"), "EMBED"),
    (("s1", SAME, None), "EMBED"),
    (("s1", "반찬이 다양하고 자리도 넓어서 편했어요", "2026-10-20"), "EMBED"),
])
def test_duplicates(second, route):
    assert run(("s1", SAME, "2026-10-01"), second).route.tolist() == ["EMBED", route]


def test_common_phrase_and_event_multiply():
    text = "리뷰 이벤트 참여했어요 맛있게 잘 먹었습니다"
    assert run(*[(f"s{i}", text, "2026-10-01") for i in range(5)]).weight.tolist() == [0.25] * 5
    assert run(*[(f"s{i}", text, "2026-10-01") for i in range(4)]).weight.tolist() == [0.5] * 4


def test_store_on_hold():
    rows = [("s1", f"{word} 메뉴가 정말 훌륭하고 맛있었어요", "2026-10-01")
            for word in ("김치찌개", "된장국", "비빔냉면", "돈가스", "떡볶이")]
    stores = summarize_stores(run(*rows, ("s2", "맛있어요", "2026-10-01"))).set_index("store_id")
    assert stores.weight_sum.to_dict() == {"s1": 5, "s2": 0}
    assert stores.on_hold.to_dict() == {"s1": False, "s2": True}
