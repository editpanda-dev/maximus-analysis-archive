"""태그 v6.1 (2026-12-11): v6에 데이트·기념일 후보 게이트 완화만 더한다.

감사 v6(150곳)에서 데이트 비노출층 yes 4/10 중 2곳이 p ≥ 0.9인데 v2 규칙 후보 밖이라 카드에 못 올라왔다.
v2 후보 밖이고 제외되지 않은 점포 중 p_데이트·기념일 ≥ 0.9인 곳을 tags·card_tags에 넣는다(사용자 결정 12-11).
애매(review) 층은 원래 카드에 쓰이지 않으므로 바꾸지 않는다. 다른 태그는 v6 그대로다.
출력: 데이터/가공/store_level/store_tags_v6_1.csv
실행: ~/.venvs/maximus/bin/python 분석/build_tags_v6_1.py
카드에 쓰려면: pick_stores_by_purpose.py --tags 데이터/가공/store_level/store_tags_v6_1.csv
"""

import pandas as pd

from build_tags_v5_1 import split
from build_tags_v6 import TAG_SNAPSHOT

DATE = "데이트·기념일"
THRESHOLD = 0.9
V2 = TAG_SNAPSHOT.with_name("store_tags_v2.csv")
OUT = TAG_SNAPSHOT.with_name("store_tags_v6_1.csv")


def main():
    tags = pd.read_csv(TAG_SNAPSHOT, index_col=0, keep_default_na=False, encoding="utf-8-sig")
    v2 = pd.read_csv(V2, index_col="store_id", keep_default_na=False).tags.reindex(tags.index).fillna("")
    outside = ~v2.map(lambda value: DATE in split(value))
    excluded = tags.excluded.astype(str).eq("True")
    promote = outside & ~excluded & tags[f"p_{DATE}"].astype(float).ge(THRESHOLD)
    if tags.loc[promote, "card_tags"].map(lambda value: DATE in split(value)).any():
        raise ValueError("v2 후보 밖인데 이미 데이트 카드 태그가 있는 점포가 있습니다.")
    out = tags.copy()
    for column in ("tags", "card_tags"):
        out.loc[promote, column] = out.loc[promote, column].map(lambda value: "|".join(split(value) + [DATE]))
    out.loc[promote, "dropped"] = out.loc[promote, "dropped"].map(lambda value: "|".join(t for t in split(value) if t != DATE))
    out.to_csv(OUT, encoding="utf-8-sig")
    before = tags.card_tags.map(lambda value: DATE in split(value)).sum()
    after = out.card_tags.map(lambda value: DATE in split(value)).sum()
    print(f"데이트 카드 태그 {before:,} → {after:,} (+{promote.sum():,}) · {OUT}")
    print(tags.loc[promote, "category_used"].value_counts().head(12).to_string())
    print(f"프랜차이즈 비중 {tags.loc[promote, 'franchise'].astype(str).eq('True').mean():.2f}")


if __name__ == "__main__":
    main()
