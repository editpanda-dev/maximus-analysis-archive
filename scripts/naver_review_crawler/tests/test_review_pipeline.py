import csv
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from unittest.mock import Mock
import zipfile

import pandas as pd
import pytest


CRAWLER = Path(__file__).resolve().parents[1]


def run(script, *args):
    subprocess.run([sys.executable, str(script), *map(str, args)], check=True)


def test_dining_review_pipeline(tmp_path, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    monkeypatch.syspath_prepend(str(CRAWLER))
    import run_excel_autonomous as runner

    database = tmp_path / "수집/naver-review-crawler/crawler.db"
    mapping = tmp_path / "데이터/원천/area_store_20260630.zip"
    scripts = tmp_path / "분석"
    for folder in (database.parent, mapping.parent, scripts):
        folder.mkdir(parents=True)
    monkeypatch.setattr(runner, "DB_PATH", database)
    monkeypatch.setattr(runner, "collect_details", Mock())

    data = [
        ["place_id", "place_name", "area_code", "area_name", "address", "category_name",
         "longitude", "latitude", "purposes", "subcategory"],
        ["semas:a", "시험 식당", "1", "첫 상권", "서울 동대문구 시험로 1", "음식>한식", 127, 37, '["food"]', "한식"],
        ["semas:a", "시험 식당", "2", "둘째 상권", "서울 동대문구 시험로 1", "음식>한식", 127, 37, '["food"]', "한식"],
        ["semas:b", "다른 식당", "1", "첫 상권", "서울 동대문구 시험로 2", "음식>한식", 127, 37, '["food"]', "한식"],
    ]
    source = tmp_path / "mapping.csv"
    with source.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerows(data)
    with zipfile.ZipFile(mapping, "w") as archive:
        archive.write(source, "mapping.csv")
    importer = CRAWLER / "import_stores.py"
    run(importer, "--source", mapping, "--db", database, "--purposes", "food")
    runner.ensure_menu_schema()
    runner.ensure_visit_schema()
    pending = runner.get_pending_stores()
    assert len(pending) == 2

    for index, store in enumerate(pending, start=1):
        store_id = store["store_id"]
        place_id = str(index)
        store["naver_place_id"] = place_id
        runner.update_store(store_id, naver_place_id=place_id, search_status="MATCHED")
        browser = Mock()
        browser.scrape_reviews.return_value = [{
            "store_id": store_id,
            "place_id": place_id,
            "author_name": "테스트",
            "review_text": "혼자 식사하기 편해요.",
            "visit_date": "12.11.금",
            "visit_count": "2번째 방문",
            "rating": "4.5",
            "keywords": "음식이 맛있어요",
            "naver_review_id": f"r{index}",
            "visit_categories": "v_solo:혼자",
        }]
        browser.read_place_meta.return_value = {
            "naver_place_name": store["store_name"],
            "naver_road_address": "서울 강남구 시험로 2" if store_id == "semas:b" else store["address"],
            "naver_review_total": 45,
        }
        browser.read_place_menus.return_value = []
        assert runner.process_store(browser, store, 20) == ("COMPLETED", 1)

    run(importer, "--source", mapping, "--db", database, "--purposes", "food")
    assert runner.get_pending_stores() == []
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT count(*) FROM reviews").fetchone() == (2,)

    for script in (CRAWLER / "analysis").glob("*.py"):
        shutil.copyfile(script, scripts / script.name)
    run(scripts / "build_naver_reviews.py")

    output = tmp_path / "데이터/가공/naver_reviews"
    clean = pd.read_csv(output / "dining_reviews_clean.csv")
    assert clean.store_id.tolist() == ["semas:a"]
    assert clean.visit_date.tolist() == ["2026-12-11"]
    excluded = pd.read_csv(output / "dining_reviews_excluded.csv")
    assert excluded.exclude_reason.tolist() == ["match_mismatch"]
    areas = pd.read_csv(output / "dining_store_by_area.csv", dtype={"area_code": str})
    assert set(areas.loc[areas.store_id == "semas:a", "area_code"]) == {"1", "2"}
    shared = pd.read_csv(output / "막시무스_리뷰_모음.csv")
    assert "author_name" not in shared


def test_review_sample_keeps_text_first_without_duplicate_ids(monkeypatch):
    pytest.importorskip("playwright.sync_api")
    monkeypatch.syspath_prepend(str(CRAWLER))
    from ultra_fast_crawler import UltraFastCrawler

    browser = UltraFastCrawler()
    browser.page = Mock()
    browser.page.evaluate.return_value = {
        "text": {"items": [{"id": "first", "body": "본문 1"}], "total": 2},
        "chips": {"items": [{"id": "first"}, {"id": "chip", "keywords": ["음식이 맛있어요"]}], "total": 2},
    }
    browser._more_reviews = Mock(return_value=[{"id": "first"}, {"id": "next", "body": "본문 2"}])
    reviews = browser.read_state_reviews("semas:a", "1", max_reviews=3)
    assert [review["naver_review_id"] for review in reviews] == ["first", "next", "chip"]


@pytest.mark.parametrize("status", [403, 429])
def test_browser_stops_on_access_denial(monkeypatch, status):
    pytest.importorskip("playwright.sync_api")
    monkeypatch.syspath_prepend(str(CRAWLER))
    from ultra_fast_crawler import CrawlBlocked, UltraFastCrawler

    browser = UltraFastCrawler()
    browser.page = Mock()
    browser.page.goto.return_value.status = status
    browser._note = Mock()
    with pytest.raises(CrawlBlocked, match=f"http_{status}"):
        browser._goto("https://example.invalid", timeout=1000)
