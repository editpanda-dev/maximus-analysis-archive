"""SQLite의 대기 점포를 한 배치씩 매칭하고 방문자 리뷰를 저장한다."""
import argparse
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

import research_not_found as research
from place_details import collect_details
from ultra_fast_crawler import REVIEW_LIST_TIMEOUT, CrawlBlocked, CrawlTransient, UltraFastCrawler

# CRAWLER_DB로 카페 등 별도 수집 DB를 지정한다.
DB_PATH = Path(__file__).resolve().parent / os.environ.get("CRAWLER_DB", "crawler.db")
DEFAULT_BATCH_SIZE = 500
MAX_REVIEWS_PER_STORE = 20
# 연속 NOT_FOUND가 이만큼 쌓이면 이미 찾은 점포로 검색이 되는지(카나리) 확인한다.
# 카나리도 실패하면 차단으로 보고 그 연속 구간을 PENDING으로 되돌린 뒤 멈춘다.
NOT_FOUND_STREAK_LIMIT = 10
# 일시 오류가 이만큼 연속되면 숨은 차단으로 보고 멈춘다.
TRANSIENT_STREAK_LIMIT = 5


def update_store(store_id: str, **fields):
    conn = sqlite3.connect(DB_PATH)
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(
        f"UPDATE excel_dining_stores SET {sets}, updated_at = CURRENT_TIMESTAMP WHERE store_id = ?",
        (*fields.values(), store_id),
    )
    conn.commit()
    conn.close()


def ensure_menu_schema():
    """메뉴판 저장 테이블과 점포별 메뉴 읽음 표시(menu_count: NULL=아직 안 읽음, 0=메뉴 없음)."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS place_menus (
            store_id TEXT NOT NULL, place_id TEXT NOT NULL, menu_order INTEGER,
            name TEXT, price_text TEXT, price_won INTEGER, price_type TEXT,
            is_repr INTEGER, is_set INTEGER, description TEXT,
            collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_place_menus_store ON place_menus(store_id)")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(excel_dining_stores)")}
    if "menu_count" not in cols:
        conn.execute("ALTER TABLE excel_dining_stores ADD COLUMN menu_count INTEGER")
    if "menu_status" not in cols:
        conn.execute("ALTER TABLE excel_dining_stores ADD COLUMN menu_status TEXT")
        conn.execute("""UPDATE excel_dining_stores SET menu_status=CASE WHEN menu_count>0
                     THEN 'FOUND' ELSE 'LEGACY_EMPTY' END WHERE menu_count IS NOT NULL""")
    conn.execute("""UPDATE excel_dining_stores SET review_status='REVIEW_TIMEOUT'
                    WHERE review_status='NO_REVIEWS' AND last_error=?""", (REVIEW_LIST_TIMEOUT,))
    conn.commit()
    conn.close()


VISIT_COLS = ("naver_review_id", "visit_categories", "visit_datetime")


def ensure_visit_schema():
    """방문 정보(11-23). reviews에 열 3개, 점포에 visit_info_at(NULL = 방문 정보 아직 안 읽음).
    11-23 전에 모은 리뷰는 backfill_visits.py가 review_visit_info 표에 따로 채운다(리뷰 행은 안 건드림)."""
    conn = sqlite3.connect(DB_PATH)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(reviews)")}
    for col in VISIT_COLS:
        if col not in cols:
            conn.execute(f"ALTER TABLE reviews ADD COLUMN {col} TEXT")
    if "visit_info_at" not in {r[1] for r in conn.execute("PRAGMA table_info(excel_dining_stores)")}:
        conn.execute("ALTER TABLE excel_dining_stores ADD COLUMN visit_info_at TIMESTAMP")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS review_visit_info (
            store_id TEXT NOT NULL, place_id TEXT, naver_review_id TEXT, author_name TEXT, visit_date TEXT,
            body_head TEXT, rating TEXT, visit_categories TEXT, visit_datetime TEXT,
            collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rvi_store ON review_visit_info(store_id)")
    conn.commit()
    conn.close()


def save_menus(store_id: str, place_id: str, menus):
    """점포 메뉴판을 통째로 바꿔 넣고 menu_count를 기록한다."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM place_menus WHERE store_id = ?", (store_id,))
    conn.executemany("""
        INSERT INTO place_menus (store_id, place_id, menu_order, name, price_text, price_won,
                                 price_type, is_repr, is_set, description)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(store_id, place_id, m["menu_order"], m["name"], m["price_text"], m["price_won"],
          m["price_type"], m["is_repr"], m["is_set"], m["description"]) for m in menus])
    # updated_at도 바꾼다: 메뉴 채우기만 도는 동안 상태 화면이 "진행 없음"으로 잘못 보지 않게 (11-17)
    conn.execute("UPDATE excel_dining_stores SET menu_count = ?, menu_status = ?, updated_at = CURRENT_TIMESTAMP WHERE store_id = ?",
                 (len(menus), "FOUND" if menus else "EMPTY", store_id))
    conn.commit()
    conn.close()


def get_canary_store():
    """이미 정상 매칭된 점포 하나 (STEP_1 검색어로 찾았고 이름이 정상인 것)."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("""
        SELECT store_name, area_name FROM excel_dining_stores
        WHERE search_status = 'MATCHED' AND search_query_used LIKE 'STEP_1:%'
          AND naver_place_name NOT IN ('', '일시적인 오류가 발생했습니다')
        ORDER BY rowid LIMIT 1
    """).fetchone()
    conn.close()
    return dict(row) if row else None


def canary_ok(crawler) -> bool:
    store = get_canary_store()
    if store is None:
        return True  # 비교 기준이 없으면 판단 보류
    name = re.sub(r"[()]", " ", store["store_name"]).strip()
    area = (store["area_name"] or "").split("(")[0].strip()
    try:
        return crawler.find_place_id({"name": name, "area_name": area}) is not None
    except (CrawlBlocked, CrawlTransient):
        return False


def get_pending_stores(limit: int = 1000):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("""
        SELECT * FROM excel_dining_stores
        WHERE review_status = 'PENDING'
        ORDER BY rowid ASC
        LIMIT ?
    """, (limit,))
    stores = [dict(r) for r in c.fetchall()]
    conn.close()
    return stores


def main():
    parser = argparse.ArgumentParser(description="야간 자율 식사 점포 크롤러")
    parser.add_argument("--limit", type=int, default=DEFAULT_BATCH_SIZE, help="처리할 점포 수")
    parser.add_argument("--max-reviews", type=int, default=MAX_REVIEWS_PER_STORE, help="점포당 수집 리뷰 수")
    args = parser.parse_args()

    ensure_menu_schema()
    ensure_visit_schema()
    stores = get_pending_stores(args.limit)
    total = len(stores)
    print("=" * 75)
    print(f"🌙 [야간 무인 자율 모드 가동] 총 {total}개 식사 점포 크롤링 시작")
    print("   점포 사이 요청 지연 · 주소 기반 매칭 · 점포별 저장")
    print("=" * 75)

    if total == 0:
        print("🎉 모든 점포 수집이 완료되었습니다!")
        return

    crawler = UltraFastCrawler(headless=True)
    crawler.start()

    success_count = 0
    not_found_count = 0
    no_reviews_count = 0
    check_count = 0
    retry_count = 0
    total_reviews = 0
    not_found_streak = []  # 연속 NOT_FOUND 점포 ID
    transient_streak = 0
    stop_reason = ""
    start_time = time.time()

    try:
        for idx, s in enumerate(stores, start=1):
            s_id = s["store_id"]
            name = s["store_name"]
            area = s["area_name"]
            item_start = time.time()

            # 30개 점포마다 세션 클린업
            if idx > 1 and idx % 30 == 0:
                print("\n🔄 [자율 관리] 브라우저 세션 클린업 및 메모리 정리...")
                crawler._new_context()
                crawler.random_sleep(3.0, 5.0)

            # 100개 점포마다 25초 휴식 (차단 방지 쿨다운)
            if idx > 1 and idx % 100 == 0:
                print("☕ [자율 쿨다운] 차단 방지를 위해 25초간 휴식합니다...")
                time.sleep(25.0)

            try:
                result = process_store(crawler, s, args.max_reviews)
            except CrawlBlocked as e:
                stop_reason = f"네이버 차단 감지: {e}"
                update_store(s_id, last_error=f"blocked: {e}"[:300])
                break
            except CrawlTransient as e:
                msg = str(e)
                if msg == REVIEW_LIST_TIMEOUT and s.get("last_error") == REVIEW_LIST_TIMEOUT:
                    # 두 번째 시간 초과는 실제 리뷰 없음과 분리
                    update_store(s_id, review_status="REVIEW_TIMEOUT", last_error=msg)
                    check_count += 1
                    transient_streak = 0
                    print(f"[{idx:4d}/{total}] 🏬 {name[:16]:16s} | {area[:10]:10s} ➔ ℹ️ [재검토(2회 시간초과)]")
                else:
                    update_store(s_id, last_error=msg[:300])  # 상태는 PENDING 유지 → 다음 실행에서 재시도
                    retry_count += 1
                    transient_streak += 1
                    print(f"[{idx:4d}/{total}] 🏬 {name[:16]:16s} | {area[:10]:10s} ➔ ⏳ [일시 오류, 재시도 대기] {msg[:60]}")
                    if transient_streak >= TRANSIENT_STREAK_LIMIT:
                        stop_reason = f"일시 오류 {transient_streak}회 연속 (숨은 차단 의심)"
                        break
                crawler.random_sleep(1.8, 3.2)
                continue
            except Exception as e:
                # 파싱 버그 등 예상 못 한 오류: 같은 점포에서 매번 멈추지 않도록 ERROR로 빼고 진행
                update_store(s_id, review_status="ERROR", last_error=f"unexpected: {type(e).__name__}: {e}"[:300])
                print(f"[{idx:4d}/{total}] 🏬 {name[:16]:16s} | {area[:10]:10s} ➔ ⚠️ [예상 못 한 오류, 건너뜀] {type(e).__name__}")
                crawler.random_sleep(1.8, 3.2)
                continue

            transient_streak = 0
            status, n_reviews = result
            if status == "NOT_FOUND":
                not_found_count += 1
                not_found_streak.append(s_id)
                if len(not_found_streak) >= NOT_FOUND_STREAK_LIMIT:
                    if canary_ok(crawler):
                        not_found_streak = []
                    else:
                        for sid in not_found_streak:
                            update_store(sid, search_status="PENDING", review_status="PENDING",
                                         last_error="reverted: not_found_streak_canary_failed")
                        not_found_count -= len(not_found_streak)
                        stop_reason = f"NOT_FOUND {len(not_found_streak)}회 연속 + 카나리 검색 실패 → 차단으로 판단, 해당 점포 PENDING 복구"
                        break
            else:
                not_found_streak = []
                if status == "COMPLETED":
                    success_count += 1
                    total_reviews += n_reviews
                elif status == "DUPLICATE_CHECK":
                    check_count += 1
                else:
                    no_reviews_count += 1

            elapsed_item = time.time() - item_start
            status_txt = {"DUPLICATE_CHECK": "플레이스 중복 검토", "NOT_FOUND": "❌ [미매칭]", "NO_REVIEWS": "ℹ️ [리뷰 없음]"}.get(status, f"✨ [수집 {n_reviews:2d}건]")
            print(f"[{idx:4d}/{total}] 🏬 {name[:16]:16s} | {area[:10]:10s} ➔ {status_txt} ({elapsed_item:.1f}s)")

            # 점포 사이 요청 간격 유지
            crawler.random_sleep(1.8, 3.2)

    except KeyboardInterrupt:
        print("\n🛑 중단되었습니다. (현재까지 수집 데이터 100% 안전 보존)")
    except Exception as e:
        print(f"\n🚨 에러 발생: {e}")
    finally:
        crawler.stop()
        total_time = time.time() - start_time
        processed = success_count + not_found_count + no_reviews_count + check_count
        print(f"재검토 {check_count}곳")
        print("\n" + "=" * 75)
        print("🏁 [자율 실행 보고]")
        if stop_reason:
            print(f"🛑 조기 종료: {stop_reason}")
        print(f"⏱️ 총 소요 시간: {total_time:.1f}초 ({total_time/60:.1f}분)")
        print(f"🏬 처리 점포: {processed} / {total}곳 (재시도 대기 {retry_count}곳)")
        print(f"✅ 리뷰 수집 성공: {success_count}곳")
        print(f"💬 총 수집 리뷰: {total_reviews:,}건")
        print("=" * 75)
    return 2 if stop_reason else 0


def shared_place(store_id, place_id):
    paths = [DB_PATH]
    if DB_PATH.parent == Path(__file__).resolve().parent and DB_PATH.name in ("crawler.db", "crawler_other.db"):
        other = "crawler_other.db" if DB_PATH.name == "crawler.db" else "crawler.db"
        if DB_PATH.with_name(other).is_file():
            paths.append(DB_PATH.with_name(other))
    for path in paths:
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as check:
            found = check.execute("""SELECT store_id FROM excel_dining_stores
                WHERE naver_place_id=? AND store_id<>? AND review_status='COMPLETED'
                LIMIT 1""", (place_id, store_id)).fetchone()
            if found:
                return found[0]


def process_store(crawler, s, max_reviews, already_open=False):
    """점포 1곳 처리. ('COMPLETED'|'NO_REVIEWS'|'NOT_FOUND', 리뷰 수) 반환.
    CrawlBlocked/CrawlTransient는 점포 상태를 바꾸지 않고 호출자로 올린다."""
    s_id = s["store_id"]

    # 1단계: Place ID 탐색 (이전 실행에서 찾아둔 ID가 있으면 재사용)
    place_id = s.get("naver_place_id")
    if not place_id:
        # 11-17: 첫 결과를 그대로 받지 않고, 이름이 비슷한 후보의 주소를 확인한 뒤에만 받는다 (research_not_found.find).
        # 예전 방식은 엉뚱한 가게 연결이 9.9%였고 그 리뷰 수집이 헛수고였다. 찾으면 그 가게 리뷰 페이지가 열린 채로 온다.
        place_id, place_name, used_query, sim = research.find(crawler, s, with_area=True)
        if not place_id:
            update_store(s_id, search_status="NOT_FOUND", review_status="NOT_FOUND", last_error=None)
            research.ensure_log()
            research.record(s_id, "NOT_FOUND", None, place_name, used_query, sim, False)  # 같은 방식이라 재검색 대상에서 뺀다
            return "NOT_FOUND", 0
        update_store(s_id, search_status="MATCHED", naver_place_id=place_id,
                     naver_place_name=place_name, search_query_used=used_query)
        already_open = True

    shared = shared_place(s_id, place_id)
    if shared:
        update_store(s_id, review_status="DUPLICATE_CHECK", last_error=f"shared_place:{shared}")
        return "DUPLICATE_CHECK", 0

    # 2단계: 리뷰 본문 수집
    reviews = crawler.scrape_reviews(s_id, place_id, max_reviews=max_reviews, already_open=already_open)
    try:
        meta = crawler.read_place_meta(place_id)
    except Exception:
        meta = {}  # 가게 정보는 검증용 부가 정보라 실패해도 리뷰 저장은 진행
    if meta.get("naver_place_name"):
        update_store(s_id, **meta)
    try:
        menus = crawler.read_place_menus(place_id)
    except CrawlBlocked:
        raise
    except Exception as exc:
        update_store(s_id, menu_status="RETRY")
        print(f"메뉴 재시도 예정 {s_id} {type(exc).__name__}")
    else:
        save_menus(s_id, place_id, menus)
    if s.get("purpose") in (None, "food", "cafe", "카페"):
        try:
            collect_details(crawler, place_id, DB_PATH)
        except CrawlTransient as exc:
            print(f"점포 상세 확인 필요 {s_id} {exc}")
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    for r in reviews:
        c.execute("""
            INSERT INTO reviews (
                store_id, place_id, author_name, rating,
                review_text, visit_date, visit_count, keywords,
                naver_review_id, visit_categories, visit_datetime
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            r["store_id"], r["place_id"], r.get("author_name"),
            r.get("rating"), r.get("review_text"), r.get("visit_date"),
            r.get("visit_count"), r.get("keywords"),
            r.get("naver_review_id"), r.get("visit_categories"), r.get("visit_datetime")
        ))
    status = "COMPLETED" if reviews else "NO_REVIEWS"
    c.execute("""
        UPDATE excel_dining_stores
        SET review_status = ?, review_count_collected = ?, last_error = NULL, updated_at = CURRENT_TIMESTAMP,
            visit_info_at = CASE WHEN ? THEN CURRENT_TIMESTAMP END
        WHERE store_id = ?
    """, (status, len(reviews), any(r.get("naver_review_id") for r in reviews), s_id))
    conn.commit()
    conn.close()
    return status, len(reviews)


if __name__ == "__main__":
    sys.exit(main())
