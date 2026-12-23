"""기존 식사 카드의 부정 리뷰 벌점·제외 시나리오를 오프라인에서 비교한다."""

import argparse
import json
import re
from pathlib import Path

import pandas as pd

from pick_stores_by_purpose import OUT, PURPOSES, ROOT, assign, candidates, purpose_evidence
from review_evidence import REVIEWS

WINDOW_DAYS = 180
MIN_AUTHORS = 5
MIN_REPORTS = 2
MIN_SHARE = 0.15
PENALTY = 0.15

SANITATION = {"이물질", "벌레", "식기 오염"}
GLOBAL = SANITATION | {"응대"}
PURPOSE_ISSUE = dict(zip(PURPOSES, ("1인 주문 제한", "단체 수용 제한", "대화 곤란")))
PATTERNS = {
    "이물질": r"(?:음식|밥|국물|요리|고기|반찬|메뉴|먹다가|먹는데|접시).{0,26}(?:머리카락|이물질|비닐조각|철수세미).{0,14}(?:나왔|나와|들어\s*있|있었|씹혔|발견|섞여)",
    "벌레": r"(?:음식|밥|국물|요리|고기|반찬|메뉴|먹다가|먹는데|식탁|접시|매장\s*안).{0,24}(?:바퀴벌레|벌레|날파리).{0,14}(?:나왔|나와|들어\s*있|있었|기어|발견|떠\s*있)",
    "식기 오염": r"(?:수저|숟가락|젓가락|식기|그릇|물컵|접시).{0,12}(?:때가\s*끼|음식물.{0,6}묻|기름때|안\s*씻은|씻지\s*않은|더러웠|더럽)",
    "응대": r"(?:직원|사장(?:님)?|알바|응대|서비스).{0,16}(?:불친절|무례)",
    "1인 주문 제한": r"(?:혼밥|혼자|1\s*인|일인).{0,20}(?:식사|주문|입장|메뉴|손님).{0,14}(?:불가|거절|안\s*(?:된|돼|받)|못\s*(?:했|해|받))",
    "단체 수용 제한": r"(?:단체|회식|(?:[89]|[1-9]\d)\s*명).{0,20}(?:석|자리|예약|수용|한\s*테이블).{0,14}(?:없|불가|안\s*(?:된|돼)|어렵)",
    "대화 곤란": r"(?:시끄러워|소음이\s*심해|너무\s*시끄럽).{0,22}(?:대화|말).{0,10}(?:힘들|안\s*들|못|어려) | (?:대화).{0,12}(?:못\s*할|하기\s*힘든|하기\s*어려울).{0,12}(?:시끄|소음)",
}
ISSUE_RE = {name: re.compile(pattern, re.VERBOSE) for name, pattern in PATTERNS.items()}
SEARCH = re.compile("|".join(f"(?:{pattern.pattern})" for pattern in ISSUE_RE.values()), re.VERBOSE)
UNCERTAIN = re.compile(
    r"다른\s*(?:가게|매장|지점|식당)|옆\s*(?:가게|매장)|전\s*지점|왜\s*불친절|"
    r"(?:불친절|무례)하(?:지\s*않|다기\s*보다|면|실?\s*수도|다고\s*(?:해서|들었)|다는\s*(?:말|후기|리뷰))|"
    r"이럴\s*거면|안\s*받아야겠다고|"
    r"(?:이물질|벌레|머리카락).{0,13}(?:나올까|나오면|안\s*나왔|없었|나오지\s*않)|"
    r"(?:나왔|더러웠)을?\s*것\s*같|"
    r"(?:외국인|중국인|조선족|남자|여자).{0,14}(?:고용하지\s*말|쓰지\s*말|다\s*똑같)"
)
SENTENCES = re.compile(r"[.!?。！？\n]+|(?<=[요다])\s*[ㅋㅎ]{2,}\s*")


def review_issues(text):
    for sentence in SENTENCES.split(text):
        if SEARCH.search(sentence) and not UNCERTAIN.search(sentence):
            for issue, pattern in ISSUE_RE.items():
                if pattern.search(sentence):
                    yield issue, sentence.strip()


def load_signals(store_ids, as_of):
    columns = ["store_id", "visit_date", "review_text", "author_name", "match_status"]
    reviews = pd.read_csv(REVIEWS, usecols=columns, dtype=str, keep_default_na=False)
    lower = as_of - pd.Timedelta(days=WINDOW_DAYS - 1)
    dates = pd.to_datetime(reviews.visit_date, format="%Y-%m-%d", errors="coerce")
    reviews = reviews.loc[
        reviews.store_id.isin(store_ids) & reviews.match_status.eq("address")
        & dates.between(lower, as_of)
    ].copy()
    reviews["text"] = reviews.review_text.str.replace(r"[^\S\n]+", " ", regex=True).str.strip()
    reviews["dedup_text"] = reviews.text.str.replace(r"\s+", " ", regex=True)
    reviews["author"] = reviews.author_name.str.strip().str.casefold()
    reviews = (
        reviews.loc[reviews.text.ne("") & reviews.author.ne("")]
        .sort_values("visit_date", ascending=False, kind="stable")
        .drop_duplicates(["store_id", "dedup_text"])
    )
    coverage = reviews.groupby("store_id").author.nunique().to_dict()
    matches = [
        (row.store_id, row.author, issue)
        for row in reviews.loc[reviews.text.str.contains(SEARCH), ["store_id", "author", "text"]].itertuples(index=False)
        for issue, _ in review_issues(row.text)
    ]
    counts = (
        pd.DataFrame(matches, columns=["store_id", "author", "issue"]).drop_duplicates()
        .groupby(["store_id", "issue"]).size().rename("reports").reset_index()
    )
    counts["author_count"] = counts.store_id.map(coverage)
    return coverage, counts, len(reviews)


def select_flags(counts, minimum_authors, minimum_reports, minimum_share):
    return counts.loc[
        counts.author_count.ge(minimum_authors) & counts.reports.ge(minimum_reports)
        & counts.reports.div(counts.author_count).ge(minimum_share)
    ].groupby("store_id").issue.agg(set).to_dict()


def run_cards(stores, evidence, flagged, method):
    if method == "penalty":
        stores = stores.copy()
        for purpose in PURPOSES:
            affected = stores.store_id.map(
                lambda sid: bool(flagged.get(sid, set()) & (GLOBAL | {PURPOSE_ISSUE[purpose]}))
            )
            stores.loc[affected, f"p_{purpose}"] -= PENALTY
    elif method == "exclude":
        stores = stores.loc[~stores.store_id.map(lambda sid: bool(flagged.get(sid, set()) & SANITATION))]
    rows = [
        (area_code, purpose, row.store_id)
        for area_code, area in stores.sort_values("store_id").groupby("area_code")
        for purpose, row, _ in assign(area, evidence)
    ]
    cards = {(area, purpose): sid for area, purpose, sid in rows}
    assert len(cards) == len(rows)
    assert len({(area, sid) for area, _, sid in rows}) == len(rows)
    return cards


def saved_cards(path):
    rows = pd.read_csv(path, dtype={"area_code": str})
    return {(row.area_code, row.purpose): row.store_id for row in rows.itertuples()}


def compare(base, cards, coverage, flagged, single, method, active_flags, score_by_store):
    def relevant(slot, sid, signals):
        issues = SANITATION if method == "exclude" else GLOBAL | {PURPOSE_ISSUE[slot[1]]}
        return bool(signals.get(sid, set()) & issues)

    paired = base.keys() & cards.keys()
    changed = {slot for slot in paired if base[slot] != cards[slot]}
    deltas = [
        score_by_store.at[cards[slot], f"p_{slot[1]}"] - score_by_store.at[base[slot], f"p_{slot[1]}"]
        for slot in changed
    ]
    return {
        "cards": len(cards),
        "areas": len({area for area, _ in cards}),
        "repeated_issue_cards": sum(
            bool(flagged.get(sid, set()) & (GLOBAL | {PURPOSE_ISSUE[slot[1]]}))
            for slot, sid in cards.items()
        ),
        "sanitation_signal_cards": sum(bool(flagged.get(sid, set()) & SANITATION) for sid in cards.values()),
        "any_sanitation_mention_cards": sum(bool(single.get(sid, set()) & SANITATION) for sid in cards.values()),
        "thin_evidence_cards": sum(coverage.get(sid, 0) < MIN_AUTHORS for sid in cards.values()),
        "swaps": len(changed),
        "lost_slots": len(base.keys() - cards.keys()),
        "new_slots": len(cards.keys() - base.keys()),
        "cards_displaced_without_policy_signal": sum(
            not relevant(slot, base[slot], active_flags) for slot in changed | (base.keys() - cards.keys())
        ),
        "mean_original_score_change_in_swaps": round(sum(deltas) / len(deltas), 5) if deltas else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True)
    args = parser.parse_args()
    as_of = pd.Timestamp(args.as_of).normalize()
    stores = candidates(False, None)
    hidden = candidates(True, None)
    eligible = stores.loc[stores.tags.str.split("|").map(lambda tags: bool(set(tags) & set(PURPOSES)))]
    eligible_ids = set(eligible.store_id)
    coverage, counts, review_rows = load_signals(eligible_ids, as_of)
    flagged = select_flags(counts, MIN_AUTHORS, MIN_REPORTS, MIN_SHARE)
    looser = select_flags(counts, 3, MIN_REPORTS, 0.10)
    single = select_flags(counts, 1, 1, 0)
    evidence = purpose_evidence(stores)
    score_by_store = stores.drop_duplicates("store_id").set_index("store_id")
    result = {
        "eligible_stores": len(eligible_ids),
        "review_rows": review_rows,
        "stores_with_recent_text": len(coverage),
        "stores_with_minimum_coverage": sum(count >= MIN_AUTHORS for count in coverage.values()),
        "matched_store_issue_pairs": len(counts),
        "flagged_stores": len(flagged),
        "flags_by_issue": {
            issue: sum(issue in issues for issues in flagged.values()) for issue in ISSUE_RE
        },
        "looser_flagged_stores": len(looser),
        "single_review_sanitation_stores": sum(bool(issues & SANITATION) for issues in single.values()),
    }
    for name, pool, path in (
        ("regular", stores, OUT),
        ("hidden", hidden, OUT.with_stem(OUT.stem + "_hidden")),
    ):
        base = run_cards(pool, evidence, flagged, "baseline")
        assert saved_cards(path) == base, f"{name} 기준선이 카드 v2 스냅샷과 다름"
        result[name] = {}
        for scenario, method, active_flags in (
            ("baseline", "baseline", flagged),
            ("penalty", "penalty", flagged),
            ("exclude", "exclude", flagged),
            ("looser_penalty", "penalty", looser),
            ("single_review_exclude", "exclude", single),
        ):
            cards = base if method == "baseline" else run_cards(pool, evidence, active_flags, method)
            result[name][scenario] = compare(base, cards, coverage, flagged, single, method, active_flags, score_by_store)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
