"""store_profile_v0.csv의 특징 단어로 '특징이 뚜렷한 가게'를 추리고 순위를 매긴다. 새 학습은 없다.

실행: ~/.venvs/maximus/bin/python 분석/build_distinct_stores_v0.py <새 출력.csv> [--public]
출력에 리뷰 본문과 닉네임은 없다. 이미 있는 파일은 덮어쓰지 않는다.
--public: 공개용. 반복 불만 열을 빼고, 직접 읽어 제외한 가게와 사람 이름 단어를 뺀다.

단어 점수 = (단어가 나온 리뷰 수 / 분석 리뷰 수) x ln(전체 가게 수 / 단어가 본문에 나온 가게 수)
가게 순위는 가장 높은 단어 점수로 매긴다. 비슷한 단어가 여럿일 때 점수가 부풀지 않게 합치지 않는다.
영업 여부는 확인하지 않는다. 인허가 자료에서 폐업으로 나온 곳만 뺀다.
"""
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from review_filter import OUT as ROUTES, ROOT, SOURCES

STORE = ROOT / "데이터/가공/store_level"
SBIZ = ROOT / "데이터/원천/서울캠/상가정보/sbiz_store_info_seoul_202606.csv"
CHECKS = ROOT / "데이터/검토/store_features"
MIN_REVIEWS, MIN_REPORTS, MIN_SHARE = 10, 3, 0.2
MAX_CATEGORY_SHARE, MAX_STORE_SHARE = 0.03, 0.02
COMPLAINT = set("알바 알바생 태도 불만 환불 사과 항의 위생 벌레 머리카락 냄새 웨이팅 대기 예약 주차 주차장 직원 종업원 사장 응대 서빙 손님 주문 실수 짜증 기분".split())
PEOPLE = set("최현석 여경옥 신계숙 이문세".split())  # 공개용에서 빼는 유명인 이름
NOT_FOOD = set("장소대여 꽃집,꽃배달 키즈카페,실내놀이터 운세,사주 찜질방 스크린골프장 슈퍼,마트 호텔 도서,음반,문구 영화관 식료품제조 요리교육 가방,핸드백 "
               "국가유산청 갤러리,화랑 룸카페 편의점 박물관 반려동물미용 서점 단란주점 성형외과 예식장 반려동물호텔 도장 푸드코트 건축자재,용품 자전거 스포츠시설 가공식품".split())
MORE_CHAINS = "파이브가이즈|허머스키친|파인에프엔비"
CAFE = re.compile("카페,디저트|^카페$|베이커리|차$|케이크|아이스크림|한방카페|다방|애견카페|테마카페|갤러리카페|초콜릿|도넛|호두과자|빙수")
BRANCH = r"\S\s*(?:\S{2,}점|\d호점)$"
NOT_BRANCH = r"(?:본점|전문점|음식점|제과점|양과점|반점|주점|상점|백화점|커피점|서점|제빵점|다방점)$"


def load_reviews():
    columns = ["review_id", "store_id", "naver_place_name", "naver_category", "area_name", "place_id", "review_text", "visit_date", "collected_at"]
    parts = [pd.read_csv(p, usecols=columns, low_memory=False).assign(source_db=n) for n, p in SOURCES.items()]
    routes = pd.read_csv(ROUTES / "review_routes.csv", usecols=["source_db", "review_id", "route"])
    return pd.concat(parts, ignore_index=True).merge(routes.loc[routes.route.eq("EMBED")], on=["source_db", "review_id"], validate="1:1")


def load_stores(reviews):
    stores = pd.read_csv(ROUTES / "store_profile_v0.csv").set_index("store_id")
    stores = stores.join(reviews.drop_duplicates("store_id").set_index("store_id")[["source_db", "naver_place_name", "naver_category", "area_name", "place_id"]])
    stores["key"] = stores.index.str.replace("semas:", "")
    columns = ["지점명", "시군구명", "행정동명", "법정동명", "도로명"]
    stores = stores.join(pd.read_csv(SBIZ, usecols=["상가업소번호", *columns], dtype=str).drop_duplicates("상가업소번호").set_index("상가업소번호"), on="key")
    franchise = pd.read_csv(STORE / "store_franchise_v1.csv", low_memory=False).drop_duplicates("store_id").set_index("store_id").franchise
    chain = pd.read_csv(STORE / "cafe_tags_v0.csv").set_index("store_id").chain
    known = [stores.index.map(franchise), stores.key.map(franchise), stores.index.map(chain)]
    name = stores.naver_place_name.str.replace(r"\s+\S*점$", "", regex=True).str.replace(r"\s", "", regex=True)
    stores["chain"] = (np.any([pd.Series(np.asarray(k), index=stores.index).eq(True) for k in known], axis=0)
                       | (stores.naver_place_name.str.contains(BRANCH) & ~stores.naver_place_name.str.contains(NOT_BRANCH))
                       | name.map(name.value_counts()).ge(3))
    license_ = pd.read_csv(STORE / "store_localdata_match.csv", low_memory=False).drop_duplicates("store_id").set_index("store_id").lic_state
    stores["license"] = stores.key.map(license_).fillna("확인 못 함")
    return stores


def split_features(stores):
    table = stores.features.dropna().str.split(", ").explode()
    table = table.str.extract(r"^(?P<word>.*)\((?P<n>\d+)\)$").reset_index()
    return table.assign(n=table.n.astype(int))


def count_stores(reviews, category, vocabulary):
    """단어가 본문 어절 안에 한 번이라도 나온 가게 수(전체, 업종별)."""
    cache, everywhere, by_category = {}, Counter(), Counter()

    def inside(token):
        if token not in cache:
            cache[token] = {token[i:j] for i in range(len(token)) for j in range(i + 2, min(len(token), i + 9) + 1)} & vocabulary
        return cache[token]

    text = reviews.review_text.str.replace(r"[^가-힣A-Za-z0-9 ]", " ", regex=True)
    for store, group in text.groupby(reviews.store_id):
        found = set().union(*(inside(t) for body in group for t in body.split()))
        everywhere.update(found)
        by_category.update((category[store], w) for w in found)
    return everywhere, by_category


def place_words(stores):
    found = set()
    for column in ["시군구명", "행정동명", "법정동명", "area_name", "도로명"]:
        for value in stores[column].dropna().unique():
            for t in re.findall("[가-힣]{2,}", re.sub(r"\d.*$", "", value)):
                found |= {t, re.sub("(동|구|가|로|길|역|시장|골목|거리)$", "", t)}
    return {w for w in found if len(w) >= 2}


def in_name(word, names):
    """단어가 가게 이름의 일부이거나 가게 이름을 품고 있으면 True."""
    names = [re.sub(r"\s", "", n) for n in names if isinstance(n, str)]
    return any(word in n or (n and n in word) for n in names)


def score(n, reviews, stores_with_word, stores):
    return n / reviews * np.log(stores / np.maximum(stores_with_word, 1))


def main():
    path, public = Path(sys.argv[1]), "--public" in sys.argv
    if path.exists():
        raise SystemExit(f"이미 있음: {path}")
    reviews = load_reviews()
    stores = load_stores(reviews)
    words = split_features(stores)
    everywhere, by_category = count_stores(reviews, stores.category, set(words.word))
    words = words.join(stores, on="store_id")
    stop = set(Path(__file__).with_name("distinct_stores_stopwords.txt").read_text().split()) | COMPLAINT
    private = CHECKS / "stop_people_private.txt"  # 리뷰에 나온 사람 이름이라 공개하지 않는다
    stop |= set(private.read_text().split()) if private.exists() else set()
    stop |= PEOPLE if public else set()
    words["share"] = words.n / words.reviews
    words["score"] = score(words.n, words.reviews, words.word.map(everywhere), len(stores))
    category_share = pd.Series([by_category[k] for k in zip(words.category, words.word)], index=words.index) / words.category.map(stores.category.value_counts())

    keep = pd.Series(True, index=words.index)
    print(f"전체 {len(stores):,}")
    for name, rule in [
        (f"리뷰 {MIN_REVIEWS}건 이상", words.reviews.ge(MIN_REVIEWS)),
        ("체인·지점·같은 상호 제외", ~words.chain),
        ("같은 네이버 장소 중복 제외", ~words.store_id.map(stores.duplicated("place_id"))),
        ("가게 이름 단어 제외", ~pd.Series([in_name(w, n) for w, *n in zip(words.word, words.store_name, words.naver_place_name, words.지점명)], index=words.index)),
        ("동네·길 이름 제외", ~words.word.isin(place_words(stores))),
        ("뜻 없는 말·불만 단어 제외", ~words.word.isin(stop)),
        (f"리뷰 {MIN_REPORTS}건·{MIN_SHARE:.0%} 이상", words.n.ge(MIN_REPORTS) & words.share.ge(MIN_SHARE)),
        (f"같은 업종의 {MAX_CATEGORY_SHARE:.0%} 이하", category_share.le(MAX_CATEGORY_SHARE)),
        (f"전체의 {MAX_STORE_SHARE:.0%} 이하", (words.word.map(everywhere) / len(stores)).le(MAX_STORE_SHARE)),
        ("음식점 아닌 업종 제외", ~words.naver_category.isin(NOT_FOOD)),
        ("남은 체인 제외", ~words.store_name.str.contains(MORE_CHAINS)),
        ("인허가 폐업 제외", ~words.license.str.contains("폐업")),
    ]:
        keep &= rule
        print(f"{name} {words.store_id[keep].nunique():,}")

    kept = words.loc[keep].sort_values("score", ascending=False, kind="stable")
    groups = kept.groupby("store_id", sort=False)
    best = groups.first()
    seen = reviews.groupby("store_id").agg(last=("visit_date", "max"), collected=("collected_at", "min")).reindex(best.index)
    checks = pd.read_csv(CHECKS / "manual_check_20261223.csv").set_index("상가업소_id")["직접_확인"].reindex(best.index).fillna("")
    out = pd.DataFrame({
        "가게명": best.naver_place_name, "상가정보_상호": best.store_name,
        "구분": np.where(best.source_db.eq("cafe") | best.naver_category.fillna("").str.contains(CAFE), "카페", "식사"),
        "업종": best.category, "네이버_업종": best.naver_category, "자치구": best.시군구명, "행정동": best.행정동명, "분석_리뷰_수": best.reviews,
        "특징_단어와_리뷰_수": groups[["word", "n"]].apply(lambda g: ", ".join(f"{w}({n})" for w, n in g.itertuples(index=False))),
        "으뜸_특징_단어": best.word, "으뜸_단어_리뷰_수": best.n, "으뜸_단어_비율": best.share.round(2), "반복_불만": best.complaints.fillna(""),
        "점수": best.score.round(3), "인허가_상태_20261113": best.license, "최근_리뷰일": seen["last"], "수집일": seen.collected.str[:10], "직접_확인": checks})
    if public:
        out = out.loc[~out.직접_확인.str.contains("제외")].drop(columns="반복_불만")
        out["직접_확인"] = np.where(out.직접_확인.ne(""), "맞음", "")
        print(f"직접 읽어 제외한 곳을 뺀 공개용 {len(out):,}")
    out = out.rename_axis("상가업소_id").reset_index()
    out.insert(0, "순위", range(1, len(out) + 1))
    out.to_csv(path, index=False, encoding="utf-8-sig")
    print(path, out.구분.value_counts().to_dict())


if __name__ == "__main__":
    main()
