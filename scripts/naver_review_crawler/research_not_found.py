"""
못 찾은 점포(NOT_FOUND) 재검색 (research_not_found.py)

첫 검색(run_excel_autonomous.py)과 다른 점
- 검색어: 상권명 대신 [상호 + 구], [지점명 뺀 상호 + 구], [한글·영문 띄운 상호 + 구], [도로명주소]로 찾는다.
  상권명이 "가인초등학교", "쌍문2동우체국"처럼 검색어로 쓰기 나쁜 경우가 많았다.
- 결과 판정: 첫 결과를 그대로 쓰지 않는다. 검색 결과의 플레이스 후보를 모두 모아
  상호 유사도가 기준 이상인 것만 받는다(엉뚱한 가게 연결 방지).
- 플레이스 종류: restaurant/place뿐 아니라 cafe 등 모든 종류의 링크를 본다.

찾으면 naver_place_id를 채우고 review_status를 PENDING으로 되돌린다.
그러면 상시 실행기(supervisor.sh)가 리뷰·메뉴를 기존 방식 그대로 모은다.
모든 시도는 research_log 테이블에 남는다(한 번 재검색한 점포는 다시 하지 않음).

같은 IP라 다른 수집 배치와 동시에 돌리지 않는다(돌고 있으면 시작하지 않음).

실행 (크롤러 venv):
    PY=~/.gemini/antigravity/scratch/playwright-crawler/.venv/bin/python
    $PY research_not_found.py --dry-run --limit 5 --force   # DB에 안 쓰고 결과만 보기
    $PY research_not_found.py --limit 500                   # 실제 재검색
"""
import argparse
import os
import re
import sqlite3
import subprocess
import sys
import urllib.parse
from difflib import SequenceMatcher
from pathlib import Path

from ultra_fast_crawler import CrawlBlocked, CrawlTransient, UltraFastCrawler

DB_PATH = Path(__file__).resolve().parent / os.environ.get("CRAWLER_DB", "crawler.db")  # run_excel_autonomous.py와 같음
NAME_SIM_MIN = 0.6           # 상호 유사도 기준 (정규화한 이름끼리)
TRANSIENT_STREAK_LIMIT = 5   # 일시 오류 연속 → 숨은 차단으로 보고 멈춤
NOT_FOUND_STREAK_LIMIT = 15  # 연속 실패 → 카나리 검색으로 차단 여부 확인
OTHER_RUNNERS = "run_excel_autonomous.py|backfill_place_meta.py|backfill_menus.py|backfill_visits.py"
BRANCH = re.compile(r"\s*[가-힣A-Za-z\d]+(?:점|호점|본점|직영점)$")


def norm(name):
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", name or "")
    s = re.sub(r"(주식회사|\(주\)|㈜)", "", s)
    return re.sub(r"[\s\-·.,&'’]", "", s).lower()


def base_name(name):
    """지점명 뺀 상호. 지우고 나서 너무 짧아지면 원래 이름."""
    clean = re.sub(r"[()]", " ", name).strip()
    b = BRANCH.sub("", clean).strip()
    return b if len(b) >= 2 else clean


def spaced(name):
    """한글과 영문·숫자 사이를 띄운다: 솔솥SFC몰점 → 솔솥 SFC 몰점"""
    s = re.sub(r"(?<=[가-힣])(?=[A-Za-z\d])|(?<=[A-Za-z\d])(?=[가-힣])", " ", name)
    return re.sub(r"\s+", " ", s).strip()


def name_sim(ours, theirs):
    """상호 유사도 0~1. 같으면 1.0, 지점명만 다르면(앞부분이 같으면) 0.9, 이름 안에 들어 있기만 하면 0.7.
    두 글자 이름은 포함 관계를 보지 않는다('오레'가 '아미오레 플라워'에 걸리는 것 방지)."""
    a, b = norm(ours), norm(theirs)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ba = norm(base_name(ours))
    ratio = SequenceMatcher(None, a, b).ratio()
    if len(ba) >= 3 and b.startswith(ba) or len(b) >= 3 and a.startswith(b):
        return max(ratio, 0.9)
    if len(ba) >= 3 and ba in b:
        return max(ratio, 0.7)
    return ratio


# 목록에 적힌 주소가 서울 밖인지: "482km 제주 서귀포시"처럼 지역명 뒤에 시·군·구가 올 때만 (상호 '제주옥'에 걸리지 않게)
OTHER_REGIONS = re.compile(r"(?:^|\s)(?:경기|인천|부산|대구|광주|대전|울산|세종|강원|충북|충남|전북|전남|전남광주|경북|경남|제주)\s+[가-힣]+(?:시|군|구)")


def gu_of(store):
    m = re.search(r"([가-힣]+구)\s", store["address"] or "")
    return m.group(1) if m else ""


def queries(store, with_area=False):
    """상호 뒤에 지역명을 붙이면 네이버가 플레이스 목록을 안 보여주는 경우가 많다(11-17 확인).
    그래서 상호만으로 찾고, 목록에 적힌 지역(구)으로 거른다.
    with_area: 처음 찾는 점포는 예전 방식(상호 + 상권명)을 먼저 시도한다(그 지역 결과가 바로 나와 확인할 후보가 적다)."""
    name = re.sub(r"[()]", " ", store["store_name"]).strip()
    area = (store.get("area_name") or "").split("(")[0].strip()
    qs = []
    for q in [f"{name} {area}" if with_area and area else "", name, base_name(name), spaced(name)]:
        q = re.sub(r"\s+", " ", q).strip()
        if len(q) >= 2 and q not in qs:
            qs.append(q)
    return qs


CAND_JS = """() => { const out = [], seen = new Set();
  for (const a of document.querySelectorAll('a[href*="place.naver.com/"]')) {
    const m = a.href.match(/place\\.naver\\.com\\/[a-z]+\\/(\\d{5,})/); if (!m || seen.has(m[1])) continue;
    const name = (a.innerText || '').trim().split('\\n')[0].trim(); if (!name) continue;
    seen.add(m[1]);
    const item = a.closest('li') || a.parentElement;
    out.push([m[1], name, (item.innerText || '').replace(/\\s+/g, ' ').slice(0, 200)]); }
  return out }"""


def search_candidates(crawler, query):
    """검색 결과의 플레이스 후보 [(place_id, 이름, 목록 글자)]. 차단·로딩 실패는 예외로 올린다."""
    crawler._goto(f"https://m.search.naver.com/search.naver?query={urllib.parse.quote(query)}", timeout=10000)
    crawler.random_sleep(0.8, 1.3)
    return crawler.page.evaluate(CAND_JS)


MAX_PAGE_CHECKS, MAX_CHECKS_PER_QUERY = 5, 2  # 주소를 확인하러 페이지를 여는 후보 수 상한 (점포당, 검색어당)


def road_of(addr):
    """'서울특별시 동대문구 이문로25길 31' → ('동대문구', '이문로25길')"""
    m = re.search(r"([가-힣]+구)\s+([가-힣\d]+(?:로|길))", addr or "")
    return (m.group(1), m.group(2)) if m else ("", "")


NAME_ONLY_SIM = 0.8  # 도로명이 달라도 같은 구이고 이름이 이만큼 같으면 받는다 (분석/judge_naver_match.py의 name 등급과 같은 기준)


def address_ok(crawler, pid, store, sim):
    """후보의 리뷰 페이지를 열어 주소를 확인한다. 맞으면 그 페이지에서 바로 리뷰·메뉴를 읽을 수 있다(추가 이동 없음).
    같은 구·같은 도로이거나, 같은 구이고 이름 유사도가 0.8 이상이면 받는다. (판정, 네이버 이름)"""
    crawler.open_review_page(pid)
    meta = crawler.read_place_meta(pid)
    ours, theirs = road_of(store["address"]), road_of(meta.get("naver_road_address") or "")
    their_gu = theirs[0] or (re.search(r"([가-힣]+구)(?:\s|$)", meta.get("naver_address") or "") or [None, ""])[1]
    ok = bool(ours[0]) and (ours == theirs or (ours[0] == their_gu and sim >= NAME_ONLY_SIM))
    return ok, meta.get("naver_place_name") or ""


def find(crawler, store, with_area=False):
    """(place_id, 이름, 검색어, 유사도) 또는 (None, 최선 후보 설명, 시도한 검색어들, 최선 유사도).
    이름이 비슷한 후보는 목록에 다른 지역이 적혀 있으면 버리고, 나머지는 리뷰 페이지를 열어 주소로 확인한다.
    찾았을 때는 그 가게의 리뷰 페이지가 열린 채로 돌아온다."""
    gu = gu_of(store)
    best = ("", 0.0)
    tried, checked = [], set()
    for k, q in enumerate(queries(store, with_area), start=1):
        tried.append(q)
        opened = 0
        for pid, pname, text in search_candidates(crawler, q):
            s = name_sim(store["store_name"], pname)
            if s > best[1]:
                best = (f"{pname} [{text[-40:]}]", s)
            if s < NAME_SIM_MIN or pid in checked or OTHER_REGIONS.search(text):
                continue
            m = re.search(r"서울\s+([가-힣]+구)", text)
            if gu and m and m.group(1) != gu:
                continue  # 목록에 서울의 다른 구가 적혀 있음
            if len(checked) >= MAX_PAGE_CHECKS or opened >= MAX_CHECKS_PER_QUERY:
                continue
            checked.add(pid)
            opened += 1
            ok, naver_name = address_ok(crawler, pid, store, s)
            if ok:
                return pid, naver_name or pname, f"RE_{k}:{q}", s
    return None, best[0], " | ".join(tried), best[1]


def ensure_log():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS research_log (
        store_id TEXT PRIMARY KEY, result TEXT, place_id TEXT, place_name TEXT,
        query TEXT, name_sim REAL, at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.commit()
    conn.close()


def targets(limit):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("""
        SELECT s.store_id, s.store_name, s.address, s.area_name FROM excel_dining_stores s
        LEFT JOIN research_log r ON r.store_id = s.store_id
        WHERE s.review_status = 'NOT_FOUND' AND r.store_id IS NULL
        ORDER BY s.rowid LIMIT ?""", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def record(store_id, result, pid, pname, query, sim, dry):
    if dry:
        return
    conn = sqlite3.connect(DB_PATH)
    conn.execute("INSERT OR REPLACE INTO research_log (store_id, result, place_id, place_name, query, name_sim) "
                 "VALUES (?, ?, ?, ?, ?, ?)", (store_id, result, pid, pname, query, round(sim, 3)))
    if result == "FOUND":
        # 리뷰·메뉴는 상시 실행기가 기존 방식으로 모으게 PENDING으로 되돌린다
        conn.execute("""UPDATE excel_dining_stores SET search_status = 'MATCHED', naver_place_id = ?,
            naver_place_name = ?, search_query_used = ?, review_status = 'PENDING', menu_count = NULL,
            last_error = NULL, updated_at = CURRENT_TIMESTAMP WHERE store_id = ?""", (pid, pname, query, store_id))
    conn.commit()
    conn.close()


def canary_ok(crawler):
    """이미 찾은 점포 하나가 지금도 검색되는지. 안 되면 차단으로 본다."""
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("""SELECT store_name, address FROM excel_dining_stores
        WHERE search_status = 'MATCHED' AND naver_place_name NOT IN ('', '일시적인 오류가 발생했습니다')
        ORDER BY rowid LIMIT 1""").fetchone()
    conn.close()
    if not row:
        return True
    try:
        pid, *_ = find(crawler, {"store_name": row[0], "address": row[1]})
        return pid is not None
    except (CrawlBlocked, CrawlTransient):
        return False


def others_running():
    return subprocess.run(["pgrep", "-f", OTHER_RUNNERS], capture_output=True).returncode == 0


def main():
    ap = argparse.ArgumentParser(description="NOT_FOUND 점포 재검색")
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 결과만 출력")
    ap.add_argument("--force", action="store_true", help="다른 수집 배치가 돌아도 실행 (소량 시험용)")
    ap.add_argument("--db", help="다른 DB 파일 (시험용 사본)")
    ap.add_argument("--count", action="store_true", help="남은 재검색 대상 수만 출력 (supervisor.sh용)")
    args = ap.parse_args()
    import run_excel_autonomous as R  # 여기서 불러온다 (R이 이 파일의 find를 쓰므로 맨 위에서 부르면 서로 물린다)
    if args.db:
        global DB_PATH
        DB_PATH = R.DB_PATH = Path(args.db).resolve()

    if others_running() and not args.force and not args.count:
        print("다른 수집 배치가 돌고 있어 시작하지 않음 (같은 IP). 끝난 뒤 다시 실행.")
        return 3
    ensure_log()
    if args.count:
        print(len(targets(10 ** 7)))
        return 0
    lock = DB_PATH.parent / "logs" / "research.lock"
    if not args.dry_run:
        R.ensure_menu_schema()
        R.ensure_visit_schema()
        try:
            other = int(lock.read_text())
            os.kill(other, 0)
            print(f"🏁 다른 재검색이 도는 중 (pid {other})")
            return 0
        except (OSError, ValueError):
            pass
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(str(os.getpid()))
    stores = targets(args.limit)
    print(f"재검색 대상 {len(stores)}곳{' (dry-run: DB 안 씀)' if args.dry_run else ''}")
    if not stores:
        if not args.dry_run:
            lock.unlink()
        print("🏁 재검색 대상 없음")
        return 0

    crawler = UltraFastCrawler(headless=True)
    crawler.start()
    found = miss = 0
    transient = 0
    miss_streak = []
    code = 0
    try:
        for i, s in enumerate(stores, start=1):
            try:
                pid, pname, query, sim = find(crawler, s)
                transient = 0
            except CrawlBlocked as e:
                print(f"🚨 차단: {e} → 멈춤 (이 점포는 기록 안 함)")
                code = 2
                break
            except CrawlTransient as e:
                transient += 1
                print(f"[{i}/{len(stores)}] ⚠️ 일시 오류 {transient}회: {str(e)[:80]}")
                if transient >= TRANSIENT_STREAK_LIMIT:
                    print("일시 오류 연속 → 숨은 차단으로 보고 멈춤")
                    code = 2
                    break
                continue
            if pid:
                found += 1
                miss_streak = []
                record(s["store_id"], "FOUND", pid, pname, query, sim, args.dry_run)
                got = ""
                if not args.dry_run:
                    # 리뷰 페이지가 이미 열려 있으니 바로 리뷰·가게 정보·메뉴를 저장한다. 실패하면 PENDING으로 남아 ②가 다시 모은다.
                    try:
                        status, n = R.process_store(crawler, dict(s, naver_place_id=pid), R.MAX_REVIEWS_PER_STORE, already_open=True)
                        got = f" · 리뷰 {n}건" if status == "COMPLETED" else f" · {status}"
                    except CrawlBlocked as e:
                        print(f"🚨 차단: {e} → 멈춤")
                        code = 2
                        break
                    except Exception as e:
                        got = f" · 수집은 나중에({type(e).__name__})"
                print(f"[{i}/{len(stores)}] ✅ {s['store_name']} → {pname} ({pid}) sim {sim:.2f} · {query}{got}")
            else:
                miss += 1
                miss_streak.append(s["store_id"])
                record(s["store_id"], "NOT_FOUND", None, pname, query, sim, args.dry_run)
                print(f"[{i}/{len(stores)}] ❌ {s['store_name']} (최선 후보: {pname or '-'} {sim:.2f})")
                if len(miss_streak) >= NOT_FOUND_STREAK_LIMIT:
                    if not canary_ok(crawler):
                        if not args.dry_run:  # 차단 중 실패는 무효 → 다시 시도할 수 있게 기록 삭제
                            conn = sqlite3.connect(DB_PATH)
                            conn.executemany("DELETE FROM research_log WHERE store_id = ?", [(x,) for x in miss_streak])
                            conn.commit()
                            conn.close()
                        print("연속 실패 + 카나리 실패 → 차단으로 보고 멈춤")
                        code = 2
                        break
                    miss_streak = []
            crawler.random_sleep(1.5, 2.5)
            if i % 30 == 0:
                crawler._new_context()
    finally:
        crawler.stop()
        if not args.dry_run:
            lock.unlink()
    if code == 2:
        print("🛑 조기 종료: 차단 의심")
    print(f"🏁 재검색 끝: 찾음 {found} · 못 찾음 {miss}")
    return code


if __name__ == "__main__":
    sys.exit(main())
