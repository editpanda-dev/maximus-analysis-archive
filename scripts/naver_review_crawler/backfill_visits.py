"""
이미 수집한 점포의 리뷰 방문 정보 채우기 (2026-11-23).

방문 정보 = 리뷰마다 붙는 동행·목적·예약·대기 칩(visitCategories)과 방문 시각(representativeVisitDateTime).
11-23 전에는 읽지 않았다. 리뷰 페이지를 한 번씩 열어 수집 때와 같은 방식(read_state_reviews, 필요하면 '더보기' 1번)으로
최대 20건을 읽고 review_visit_info 표에 넣는다. 기존 reviews 행은 건드리지 않는다.
나중에 (store_id, author_name, visit_date)로 기존 리뷰와 맞춘다. 네이버 리뷰 id도 함께 남긴다.

대상: review_status='COMPLETED' 이고 visit_info_at IS NULL. 읽고 나면 visit_info_at을 찍어 다시 읽지 않는다.
  python backfill_visits.py --limit 500       (DB는 CRAWLER_DB 환경변수, 기본 crawler.db)
같은 IP에서 수집기와 동시에 돌리지 않는다. supervisor.sh가 다른 일이 다 끝난 뒤(또는 logs/visits_first가 있으면 먼저) 돌린다.
"""
import argparse
import sqlite3
import time

from run_excel_autonomous import DB_PATH, TRANSIENT_STREAK_LIMIT, ensure_visit_schema
from ultra_fast_crawler import CrawlBlocked, CrawlTransient, UltraFastCrawler

TARGET_SQL = """
    FROM excel_dining_stores
    WHERE review_status = 'COMPLETED' AND naver_place_id IS NOT NULL AND visit_info_at IS NULL"""


def targets(limit):
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(f"SELECT store_id, naver_place_id {TARGET_SQL} ORDER BY rowid LIMIT ?", (limit,)).fetchall()
    conn.close()
    return rows


def count():
    ensure_visit_schema()
    conn = sqlite3.connect(DB_PATH)
    n = conn.execute(f"SELECT count(*) {TARGET_SQL}").fetchone()[0]
    conn.close()
    return n


def save(store_id, place_id, rows):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM review_visit_info WHERE store_id = ?", (store_id,))
    conn.executemany("""
        INSERT INTO review_visit_info (store_id, place_id, naver_review_id, author_name, visit_date, body_head,
                                       rating, visit_categories, visit_datetime)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(store_id, place_id, r["naver_review_id"], r["author_name"], r["visit_date"], r["review_text"][:40],
          r["rating"], r["visit_categories"], r["visit_datetime"]) for r in rows])
    conn.execute("UPDATE excel_dining_stores SET visit_info_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP "
                 "WHERE store_id = ?", (store_id,))
    conn.commit()
    conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--count", action="store_true", help="남은 대상 수만 출력 (supervisor.sh용)")
    args = ap.parse_args()
    if args.count:
        print(count())
        return

    ensure_visit_schema()
    rows = targets(args.limit)
    print(f"대상 {len(rows)}곳 ({DB_PATH.name})")
    if not rows:
        print("🏁 채울 점포 없음")
        return

    crawler = UltraFastCrawler(headless=True)
    crawler.start()
    n_rev = n_vc = 0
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
                got = crawler.read_state_reviews(store_id, place_id, 20)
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
            got = got or []  # None(페이지 데이터 없음)도 빈 결과로 찍고 넘어간다. 같은 점포를 매 배치 다시 열지 않게
            save(store_id, place_id, got)
            k = sum(1 for r in got if r["visit_categories"])
            n_rev += len(got)
            n_vc += k
            print(f"[{i:4d}/{len(rows)}] {store_id} 리뷰 {len(got)}건 · 방문 정보 {k}건")
            crawler.random_sleep(1.8, 3.2)
    finally:
        crawler.stop()
        if stop_reason:
            print(f"🛑 조기 종료: {stop_reason}")
        print(f"🏁 방문 정보 채우기: 리뷰 {n_rev}건 중 {n_vc}건에 방문 정보 / 대상 {len(rows)}곳")


if __name__ == "__main__":
    main()
