"""카페 태그 직접 라벨용 빈 시트. 규칙 태그, 모델 점수, 임시 라벨은 넣지 않는다.

실행: ~/.venvs/maximus/bin/python 분석/build_cafe_label_sheet.py
출력: 데이터/검토/cafe_tags_v1/label_sheet_cafe100.xlsx (이미 있으면 멈춘다)
"""
import re

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from eval_cafe_tags_review_text_v0 import OUT, SOURCES, TAGS, load

PATH = OUT / "label_sheet_cafe100.xlsx"
RULES = [("카공·작업", "공부, 노트북 작업, 책 읽기처럼 혼자 오래 집중하기 좋다"), ("대화·모임", "이야기하기 좋거나 여럿이 앉기 좋다"),
         ("감성·사진", "인테리어나 공간이 예뻐서 찾아갈 만하다"), ("조용·차분", "조용하거나 아늑하고 차분하다"),
         ("뷰·야외", "창밖 전망, 테라스, 루프탑이 장점이다"), ("디저트·베이커리", "디저트나 빵이 맛있어서 갈 만하다"),
         ("커피·차 맛집", "커피나 차가 맛있어서 갈 만하다"), ("가성비", "가격이 싸거나 값에 비해 만족스럽다"),
         ("반려동물 동반", "내 반려동물을 데려갈 수 있다 (가게에 동물이 사는 것만으로는 아님)"), ("아이 동반", "아이를 데려가기 좋다")]


def main():
    assert not PATH.exists(), PATH
    key = pd.read_csv(OUT / "eval_sample_key.csv")
    _, _, texts = load()
    info = pd.read_csv(SOURCES["cafe"], usecols=["store_id", "store_name", "area_name", "place_id"]).drop_duplicates("store_id").set_index("store_id")
    book = Workbook()
    sheet = book.active
    sheet.title = "라벨"
    sheet.append(["item_id", "가게", "상권", "네이버", *TAGS, "메모", "리뷰(참고)"])
    for r in key.itertuples():
        i = info.loc[r.store_id]
        body = "\n".join("- " + re.sub(r"\s+", " ", t).strip()[:200] for t in texts[r.store_id])
        body = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", body)
        sheet.append([r.item_id, i.store_name, i.area_name, "열기", *[None] * len(TAGS), None, body])
        cell = sheet.cell(sheet.max_row, 4)
        cell.hyperlink, cell.font = f"https://map.naver.com/p/entry/place/{i.place_id}", Font(color="0563C1", underline="single")
    choice = DataValidation(type="list", formula1='"해당,아님,판단 불가"', allow_blank=True, showErrorMessage=True)
    sheet.add_data_validation(choice)
    choice.add(f"E2:N{sheet.max_row}")
    for cell in sheet[1]:
        cell.font, cell.fill = Font(bold=True), PatternFill("solid", fgColor="E7E6E6")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for column, width in zip("ABCDEFGHIJKLMNOP", [8, 22, 14, 8] + [11] * 10 + [20, 90]):
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows(min_row=2):
        sheet.row_dimensions[row[0].row].height = 120
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    sheet.freeze_panes = "E2"
    guide = book.create_sheet("기준")
    for row in [("태그", "이럴 때 '해당'"), *RULES, (), ("고르는 법", "가게를 아는 대로, 모르면 네이버 페이지와 리뷰를 보고 고른다."),
                ("", "근거가 없거나 반대면 '아님', 근거가 엇갈리거나 부족하면 '판단 불가'."), ("", "한 가게가 여러 태그에 해당해도 된다.")]:
        guide.append(row)
    guide.column_dimensions["A"].width, guide.column_dimensions["B"].width = 18, 80
    book.save(PATH)
    print(PATH, len(key))


if __name__ == "__main__":
    main()
