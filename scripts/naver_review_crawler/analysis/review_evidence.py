"""점포·목적마다 그 목적을 가장 잘 설명하는 리뷰 한 건을 찾는다."""

from pathlib import Path
import re

from kiwipiepy import Kiwi
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REVIEWS = ROOT / "데이터/가공/naver_reviews/dining_reviews_clean.csv"
SOURCE_COLUMNS = ["store_id", "review_id", "review_text", "place_id", "visit_date"]
EVIDENCE_COLUMNS = [
    "review_evidence_status", "review_id", "review_visit_date", "review_signals",
    "review_excerpt", "naver_review_list_url",
]

AMBIENCE = "분위기·공간"
FACETS = {
    "혼밥": r"혼밥|혼자(?:서)?\s*(?:와서|왔|먹|방문|식사|가기|가도|갔|앉|오[기면]|들어|한\s*끼)|1인\s*(?:메뉴|식사|석)",
    "가격·양": r"가성비(?:가|도|는)?\s*(?:좋|괜찮|최고|짱|훌륭)|저렴|합리적(?:인)?\s*가격|가격.{0,8}(?:착하|착해|괜찮|좋|합리|부담\s*없)|(?<![가-힣])양.{0,8}(?:많|푸짐|넉넉)",
    "단체·회식": r"회식|단체\s*(?:모임|방문|예약|식사|손님)|(?:[89]|[1-9]\d)\s*명(?:이|에서|\s*이상)?\s*(?:앉|방문|예약|식사|먹|이서)",
    "단체 공간": r"단체\s*(?:석|테이블|좌석)|(?:개별|독립|프라이빗|별도)\s*룸|(?<![가-힣])룸(?![가-힣])|룸[이은도을에]\s|(?:매장|자리|좌석|테이블).{0,8}(?:넓|넉넉|여유)",
    "8명 이상 언급": r"(?<!\d)(?:[89]|[1-9]\d)\s*(?:명|인(?:석|\s*룸)?)(?:이서|이|\s*이상)?\s*(?:앉|방문|모임|예약|수용|식사|먹|왔|갔|가능|룸|자리|좌석)|(?:최대|정원|수용인원)\s*(?:[89]|[1-9]\d)\s*(?:명|인)",
    "데이트·기념일": r"데이트|기념일|생일\s*(?:파티|식사|기념|이라|이어서|이여서|이여|축하)|(?:상견례|결혼기념)|커플\s*(?:좌석|로|이서|끼리|방문)",
    "소규모 모임": r"친구(?:들)?(?:와|과|랑)|친구(?:들)?\s*모임|소규모\s*모임|수다|대화.{0,5}(?:편|좋|하기)",
    AMBIENCE: r"(?:인테리어|분위기|조명|음악|뷰|경치|야경|공간).{0,14}(?:좋|예쁘|예뻐|이쁘|이뻐|아늑|아름|멋|감성|이국적|고급|독특|은은|편안|깔끔|포근|차분)|(?:감성적|아늑한|예쁜|이국적인)\s*(?:분위기|공간|인테리어|조명)",
}
PURPOSE_FACETS = {
    "가성비 혼밥": ("혼밥", "가격·양"),
    "단체 회식": ("단체·회식", "단체 공간", "8명 이상 언급"),
    "데이트·기념일": ("데이트·기념일", AMBIENCE),
    "감성 모임": ("소규모 모임", AMBIENCE),
    "느좋": (AMBIENCE,),
}
PATTERNS = {facet: re.compile(phrase) for facet, phrase in FACETS.items()}
NEGATION = re.compile(
    r"비추천|최악|별로|부적합|불가능|어렵|힘들|아쉽|좁[아은았고]|시끄럽|"
    r"비싸|비쌌|안\s*(?:좋|예쁘|넓|됐|되|된|됨|돼|맞|어울)|(?:좋|넓|예쁘|가능|적합|맞|어울리)\s*지\s*않"
)
PRIVATE = re.compile(r"https?://\S+|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?<!\d)0\d{1,2}[- .]?\d{3,4}[- .]?\d{4}(?!\d)")


def excerpt(sentence, start, end):
    if len(sentence) <= 116:
        return sentence
    left, right = max(start - 45, 0), min(end + 45, len(sentence))
    return ("…" if left else "") + sentence[left:right] + (
        "…" if right < len(sentence) else ""
    )


def match_review(text, purpose, kiwi):
    facets = PURPOSE_FACETS[purpose]
    text = PRIVATE.sub("[가림]", text)
    if not any(PATTERNS[facet].search(text) for facet in facets):
        return None
    found, context = set(), {}
    for sent in kiwi.split_into_sents(text):
        sentence = sent.text.strip()
        if NEGATION.search(sentence):
            continue
        for facet in facets:
            match = PATTERNS[facet].search(sentence)
            if match and facet not in found:
                found.add(facet)
                previous = context.get(sent.start, (sentence, match.start(), match.end()))
                context[sent.start] = (sentence, min(match.start(), previous[1]), max(match.end(), previous[2]))
    if not found:
        return None
    snippets = [excerpt(*context[pos]) for pos in sorted(context)]
    status = "matched" if len(found) == len(facets) else "partial"
    return status, "|".join(facet for facet in facets if facet in found), " … ".join(snippets)


def select_reviews(keys, source=REVIEWS):
    """같은 점포 안에서 목적 단서가 많은 리뷰를 우선하고 동점은 최근 리뷰를 쓴다."""
    keys = keys[["store_id", "purpose"]].drop_duplicates()
    if unknown := set(keys.purpose) - PURPOSE_FACETS.keys():
        raise ValueError(f"리뷰 근거를 지원하지 않는 목적 {sorted(unknown)}")
    if keys.empty:
        return pd.DataFrame(columns=[*keys.columns, *EVIDENCE_COLUMNS])

    purposes = keys.groupby("store_id").purpose.agg(list).to_dict()
    results = {}
    kiwi = Kiwi()
    for chunk in pd.read_csv(source, usecols=SOURCE_COLUMNS, chunksize=100_000, dtype=str, keep_default_na=False):
        selected = chunk[chunk.store_id.isin(purposes) & chunk.review_id.ne("") & chunk.review_text.str.strip().ne("")]
        for row in selected.itertuples(index=False):
            text = re.sub(r"[\u200b\ufeff]", "", row.review_text)
            for purpose in purposes[row.store_id]:
                match = match_review(text, purpose, kiwi)
                if match is None:
                    continue
                status, signals, snippet = match
                key = row.store_id, purpose
                priority = (signals.count("|"), row.visit_date, row.review_id)
                if key in results and results[key][0] >= priority:
                    continue
                link = f"https://m.place.naver.com/restaurant/{row.place_id}/review/visitor" if row.place_id.isdigit() else ""
                results[key] = priority, [status, row.review_id, row.visit_date, signals, snippet, link]

    rows = [
        [sid, pur, *results.get((sid, pur), (None, ["none", "", "", "", "", ""]))[1]]
        for sid, pur in keys.itertuples(index=False, name=None)
    ]
    return pd.DataFrame(rows, columns=[*keys.columns, *EVIDENCE_COLUMNS])


def attach_reviews(cards, source=REVIEWS):
    return cards.merge(select_reviews(cards, source), how="left", on=["store_id", "purpose"], validate="many_to_one")
