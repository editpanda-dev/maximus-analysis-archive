"""
이미 수집한 점포의 네이버 메뉴판(메뉴명·가격·대표 표시) 채우기.
2026-11-13 전에 수집한 점포는 메뉴를 안 읽었다(menu_count IS NULL). 플레이스 페이지를 한 번씩 열어
read_place_menus로 읽는다. 리뷰는 건드리지 않는다. 새로 수집하는 점포는 수집 때 같이 읽는다.

  python backfill_menus.py --limit 500
같은 IP에서 수집기와 동시에 돌리면 요청이 두 배가 되니, supervisor.sh가 리뷰 수집이 끝난 뒤에 돌린다.
"""
import argparse
import sqlite3
import time

from run_excel_autonomous import DB_PATH, TRANSIENT_STREAK_LIMIT, ensure_menu_schema, save_menus, update_store
from ultra_fast_crawler import PlaywrightError, CrawlBlocked, CrawlTransient, UltraFastCrawler

TARGET_SQL = """
    FROM excel_dining_stores
    WHERE search_status = 'MATCHED' AND naver_place_id IS NOT NULL
      AND menu_count IS NULL AND coalesce(menu_status,'')!='UNVERIFIED' AND review_status IN ('COMPLETED', 'NO_REVIEWS')"""


def targets(limit):
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(f"SELECT store_id, naver_place_id {TARGET_SQL} ORDER BY rowid LIMIT ?", (limit,)).fetchall()
    conn.close()
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=500)
    args = ap.parse_args()

    ensure_menu_schema()
    rows = targets(args.limit)
    print(f"대상 {len(rows)}곳")
    if not rows:
        print("🎉 채울 점포 없음")
        return

    crawler = UltraFastCrawler(headless=True)
    crawler.start()
    with_menu = without = 0
    streak = 0
    stop_reason = ""
    try:
        for i, (store_id, place_id) in enumerate(rows, start=1):
            if i > 1 and i % 30 == 0:
                crawler._new_context()
                crawler.random_sleep(3.0, 5.0)
            if i > 1 and i % 100 == 0:
                time.sleep(25.0)
            try:
                crawler.open_review_page(place_id)
                try:
                    menus = crawler.read_place_menus(place_id)
                except (CrawlTransient, PlaywrightError, ValueError, TypeError) as exc:
                    update_store(store_id, menu_status="UNVERIFIED")
                    print(f"메뉴 미확인 {store_id} {type(exc).__name__}")
                    crawler.random_sleep(1.8, 3.2)
                    continue
            except CrawlBlocked as e:
                stop_reason = f"네이버 차단 감지: {e}"
                break
            except CrawlTransient as e:
                streak += 1
                if streak >= TRANSIENT_STREAK_LIMIT:
                    stop_reason = f"일시 오류 {streak}회 연속: {e}"
                    break
                crawler.random_sleep(1.8, 3.2)
                continue
            streak = 0
            save_menus(store_id, place_id, menus)  # 메뉴 없으면 menu_count=0으로 남아 다시 읽지 않는다
            if menus:
                with_menu += 1
            else:
                without += 1
            print(f"[{i:4d}/{len(rows)}] {store_id} 메뉴 {len(menus)}개")
            crawler.random_sleep(1.8, 3.2)
    finally:
        crawler.stop()
        if stop_reason:
            print(f"🛑 조기 종료: {stop_reason}")
        print(f"🏁 메뉴 있음 {with_menu}곳 · 없음 {without}곳 / 대상 {len(rows)}곳")


if __name__ == "__main__":
    main()
