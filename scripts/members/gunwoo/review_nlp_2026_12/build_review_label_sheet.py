"""리뷰 감성 라벨링용 300문장을 뽑는다. 먼저 분석/review_filter.py를 실행해야 한다.

실행: ~/.venvs/maximus/bin/python 분석/build_review_label_sheet.py
출력 (데이터/검토/review_sentiment/, 본문이 있으므로 공개 저장소에 올리지 않는다):
    label_sheet_300.xlsx  라벨러용. 별점과 표본 구분은 숨긴다
    sample_key_300.csv    점수 보정용. 표본 구분과 가중치

낮은 별점(2.5 이하) 리뷰에서 150문장, 나머지에서 150문장. 한 점포에서 한 문장만 뽑는다.
"""
import re

import pandas as pd
from kiwipiepy import Kiwi
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from review_filter import OUT as ROUTES, ROOT, SOURCES

OUT = ROOT / "데이터/검토/review_sentiment"
ASPECTS = ["맛", "가격", "서비스", "분위기", "청결", "대기"]
VALUES = "긍정,부정,중립,판단 불가"
PER_GROUP = 150
SEED = 20261222


def load_embed_reviews():
    columns = ["review_id", "store_id", "rating", "review_text"]
    reviews = pd.concat(
        [pd.read_csv(path, usecols=columns).assign(source_db=name) for name, path in SOURCES.items()],
        ignore_index=True,
    )
    routes = pd.read_csv(ROUTES / "review_routes.csv", usecols=["source_db", "review_id", "route"])
    reviews = reviews.merge(routes.loc[routes.route.eq("EMBED")], on=["source_db", "review_id"], validate="1:1")
    reviews["low"] = reviews.rating.le(2.5)
    return reviews


def split_sentences(reviews):
    parts = Kiwi().split_into_sents(reviews.review_text.tolist())
    rows = reviews.assign(sentence=[[s.text.strip() for s in p] for p in parts]).explode("sentence")
    return rows.loc[rows.sentence.fillna("").map(lambda s: len(re.findall("[가-힣]", s)) >= 4)]


def main():
    target = OUT / "label_sheet_300.xlsx"
    if target.exists():
        raise SystemExit(f"이미 있음(라벨 보호): {target}")
    reviews = load_embed_reviews()
    samples, used = [], set()
    for low, group in sorted(reviews.groupby("low"), reverse=True):
        # 문장 단위 무작위에 가깝게: 리뷰 3,000건을 문장으로 나눈 뒤 문장을 뽑는다.
        sentences = split_sentences(group.sample(3000, random_state=SEED))
        population = len(group) * len(sentences) / 3000
        picked = (
            sentences.loc[~sentences.store_id.isin(used)].sample(frac=1, random_state=SEED)
            .drop_duplicates("store_id").head(PER_GROUP)
        )
        used |= set(picked.store_id)
        samples.append(picked.assign(sample_weight=population / PER_GROUP))
    sample = pd.concat(samples).sample(frac=1, random_state=SEED).reset_index(drop=True)
    sample.insert(0, "item_id", [f"s{i:03d}" for i in range(1, len(sample) + 1)])

    OUT.mkdir(parents=True, exist_ok=True)
    sample[["item_id", "source_db", "review_id", "store_id", "low", "sample_weight", "sentence"]].to_csv(
        OUT / "sample_key_300.csv", index=False)
    sheet = sample[["item_id", "sentence"]].rename(columns={"sentence": "문장"})
    for column in ["문장 전체", *ASPECTS, "메모"]:
        sheet[column] = ""
    sheet["리뷰 전문(참고)"] = sample.review_text
    with pd.ExcelWriter(target, engine="openpyxl") as writer:
        sheet.to_excel(writer, sheet_name="라벨", index=False)
        ws = writer.sheets["라벨"]
        choice = DataValidation(type="list", formula1=f'"{VALUES}"', allow_blank=True)
        ws.add_data_validation(choice)
        choice.add(f"C2:I{len(sheet) + 1}")
        ws.freeze_panes = "C2"
        for i, width in enumerate([8, 60, 11, *[9] * 6, 20, 80], 1):
            ws.column_dimensions[get_column_letter(i)].width = width
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if cell.column in (2, 11):
                    cell.data_type = "s"  # '='로 시작하는 본문이 수식이 되지 않게
        pd.DataFrame({"기준": [
            "언급하지 않은 속성은 빈칸으로 둔다.",
            "'문장 전체'는 속성과 상관없이 가게에 대한 평가다. 모든 행에 적는다.",
            "평가 없이 사실만 말하면 중립. 긍정과 부정이 비슷하게 섞이면 '문장 전체'는 중립, 속성은 각각 적는다.",
            "다른 가게 이야기, 가정, 전해 들은 말은 판단 불가.",
            "글자가 아니라 뜻으로 판단한다. '비싸다고 할 수 없어요'는 부정이 아니다.",
        ]}).to_excel(writer, sheet_name="기준", index=False)
    print(sample.groupby("low").sample_weight.agg(["size", "first", "sum"]))


if __name__ == "__main__":
    main()
