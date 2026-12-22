"""Playwright로 네이버 플레이스 공개 방문자 리뷰와 점포 메타데이터를 읽는다."""
import json
import re
import time
import random
from pathlib import Path
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple
from playwright.sync_api import BrowserContext, Page, sync_playwright
from playwright.sync_api import Error as PlaywrightError


class CrawlBlocked(Exception):
    """네이버 차단(보안 확인 화면, 403/429). 점포 상태를 바꾸지 말고 실행을 멈춰야 한다."""


class CrawlTransient(Exception):
    """타임아웃·로딩 실패 등 일시 오류. 점포를 PENDING으로 두고 다음 실행에서 재시도한다."""


REVIEW_LIST_TIMEOUT = "review_list_timeout"

# 받지 않는 요청 (11-17): 이미지·영상·폰트는 종류로 막는다(확장자로 막으면 '?type=' 붙은 사진이 샌다).
# 통계·광고 신호(ping)와 그 서버도 막는다. 스크립트·CSS는 그대로 둔다(페이지 동작이 달라지지 않게).
BLOCK_TYPES = {"image", "media", "font", "ping"}
BLOCK_HOSTS = re.compile(r"//(?:lcs\.naver\.com|nlog\.naver\.com|[a-z.-]*veta\.naver\.com|siape\.veta|ssl\.pstatic\.net/adimg|"
                         r"[a-z.-]*doubleclick\.net|www\.google-analytics\.com|www\.googletagmanager\.com|nelo\d*\.|[a-z.-]*gfp\.)")

# 대기 자동 조절 (11-17): 문제 없이 지나가면 대기를 조금씩 줄이고, 오류·차단이 보이면 바로 늘린다.
# 배치마다 새 프로세스라 값은 파일에 둔다. 1.0 = 원래 대기.
PACE_FILE = Path(__file__).resolve().parent / "logs" / "pace.json"
PACE_MIN, PACE_MAX = 0.6, 2.0
PACE_OK_EVERY, PACE_DOWN = 200, 0.97          # 정상 이동 200번마다 3% 줄임
PACE_UP_TRANSIENT, PACE_UP_BLOCKED = 1.15, 1.5


def skip_nonessential_resources(context: BrowserContext):
    """수집에 필요한 문서와 데이터만 내려받는다."""
    def filter_request(route):
        request = route.request
        if request.resource_type in BLOCK_TYPES or BLOCK_HOSTS.search(request.url):
            return route.abort()
        return route.continue_()

    context.route("**/*", filter_request)


class UltraFastCrawler:
    """초고속 네이버 플레이스 리뷰 크롤러"""

    def __init__(self, headless: bool = True):
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.pace = self._load_pace()
        self._ok = 0

    def _load_pace(self) -> float:
        try:
            return min(PACE_MAX, max(PACE_MIN, float(json.loads(PACE_FILE.read_text())["pace"])))
        except Exception:
            return 1.0

    def _set_pace(self, value: float):
        value = round(min(PACE_MAX, max(PACE_MIN, value)), 3)
        if value != self.pace:
            self.pace = value
            try:
                PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
                PACE_FILE.write_text(json.dumps({"pace": value, "at": time.strftime("%F %T")}))
            except Exception:
                pass

    def _note(self, kind: str):
        """이동 결과를 대기 조절에 반영: ok / transient / blocked"""
        if kind == "ok":
            self._ok += 1
            if self._ok % PACE_OK_EVERY == 0:
                self._set_pace(self.pace * PACE_DOWN)
        else:
            self._ok = 0
            self._set_pace(self.pace * (PACE_UP_BLOCKED if kind == "blocked" else PACE_UP_TRANSIENT))

    def start(self):
        """브라우저 실행 및 리소스 차단 컨텍스트 초기화"""
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=self.headless)
        self._new_context()

    def _new_context(self):
        """컨텍스트 재생성 (메모리 정리 및 리소스 필터 적용)"""
        if self.context:
            try:
                self.context.close()
            except Exception:
                pass

        self.context = self.browser.new_context(
            user_agent=(
                "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) "
                "Version/16.6 Mobile/15E148 Safari/604.1"
            ),
            viewport={"width": 390, "height": 844},
            locale="ko-KR",
            timezone_id="Asia/Seoul",
        )
        skip_nonessential_resources(self.context)
        self.page = self.context.new_page()

    def stop(self):
        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()

    def random_sleep(self, min_s: float = 0.8, max_s: float = 1.6):
        time.sleep(random.uniform(min_s, max_s) * self.pace)

    def check_anti_bot(self) -> bool:
        if not self.page:
            return False
        try:
            title = self.page.title()
            if any(k in title for k in ["봇 확인", "자동입력", "보안 확인", "서비스 이용 제한"]):
                print(f"🚨 [경고] 네이버 차단 화면 감지! (타이틀: {title})")
                return True
            if "captcha" in self.page.url.lower():
                return True
        except Exception:
            pass
        return False

    def _goto(self, url: str, timeout: int):
        """페이지 이동. 차단이면 CrawlBlocked, 로딩 실패면 CrawlTransient."""
        try:
            resp = self.page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        except PlaywrightError as e:
            self._note("transient")
            raise CrawlTransient(f"goto_failed: {str(e)[:120]}")
        if resp is not None and resp.status in (403, 429):
            self._note("blocked")
            raise CrawlBlocked(f"http_{resp.status}: {url}")
        if resp is not None and resp.status >= 500:
            self._note("transient")
            raise CrawlTransient(f"http_{resp.status}: {url}")
        if self.check_anti_bot():
            self._note("blocked")
            raise CrawlBlocked(f"anti_bot_page: {url}")
        self._note("ok")
        return resp

    def generate_candidates(self, store: Dict[str, Any]) -> List[str]:
        raw_name = store.get("rt_name") or store.get("name") or ""
        clean_name = re.sub(r"[()]", " ", raw_name).strip()
        base_name = re.sub(r"\s*[가-힣\d]+(?:점|호점|본점|직영점)\b", "", clean_name).strip()
        # 띄어쓰기 없는 상호는 지점 토큰과 함께 상호까지 지워진다
        # ("갓텐갓텐스시롯데월드몰점 코리아" → "코리아"). 원래 이름의 앞부분이 아니면 쓰지 않는다.
        if len(base_name) < 2 or not clean_name.startswith(base_name):
            base_name = clean_name

        area_name = store.get("area_name", "").split("(")[0].strip()
        district = store.get("area_district", "")
        admin = store.get("area_admin", "")

        candidates = []
        # 1. [상호] [상권명]
        if area_name and area_name not in clean_name:
            candidates.append(f"{clean_name} {area_name}".strip())
        else:
            candidates.append(clean_name)

        # 2. [상호] [자치구] [행정동]
        if district and admin:
            q2 = f"{clean_name} {district} {admin}".strip()
            if q2 not in candidates:
                candidates.append(q2)

        # 3. [순수 브랜드] [상권명]
        if base_name != clean_name and area_name:
            q3 = f"{base_name} {area_name}".strip()
            if q3 not in candidates:
                candidates.append(q3)

        return candidates

    def find_place_id(self, store: Dict[str, Any]) -> Optional[Tuple[str, str, str]]:
        """None은 '모든 검색어가 정상 로딩됐는데 결과 없음'일 때만 반환한다.
        차단이면 CrawlBlocked, 한 검색어라도 로딩 실패면 CrawlTransient."""
        candidates = self.generate_candidates(store)
        load_errors = []

        for attempt, query in enumerate(candidates, start=1):
            url = f"https://m.search.naver.com/search.naver?query={urllib.parse.quote(query)}"
            try:
                self._goto(url, timeout=10000)
                self.random_sleep(0.5, 0.9)

                content = self.page.content()
                # 식사 외 점포(11-19)용으로 미용·네일·병원·숙소 링크도 받는다. 리뷰 주소는 /restaurant/로 열어도 된다
                matches = re.findall(
                    r'place\.naver\.com/(?:restaurant|place|hairshop|nailshop|hospital|accommodation)/(\d+)', content)
                if matches:
                    place_id = matches[0]
                    place_link = self.page.query_selector(f'a[href*="{place_id}"]')
                    place_name = place_link.inner_text().strip().split("\n")[0] if place_link else ""
                    return place_id, place_name, f"STEP_{attempt}:{query}"

            except CrawlTransient as e:
                load_errors.append(str(e))
            except PlaywrightError as e:
                load_errors.append(f"page_error: {str(e)[:120]}")

        if load_errors:
            raise CrawlTransient("; ".join(load_errors)[:300])
        return None

    def review_url(self, place_id: str) -> str:
        return f"https://m.place.naver.com/restaurant/{place_id}/review/visitor"

    def open_review_page(self, place_id: str):
        """리뷰 페이지를 열고 페이지 데이터(__APOLLO_STATE__)가 실릴 때까지 기다린다."""
        self._goto(self.review_url(place_id), timeout=12000)
        self.random_sleep(0.8, 1.2)
        try:
            self.page.wait_for_function("() => !!window.__APOLLO_STATE__", timeout=5000)
        except PlaywrightError:
            pass  # 없으면 호출한 쪽이 화면 파싱으로 넘어가거나 일시 오류로 올린다

    @staticmethod
    def _review_row(store_id: str, place_id: str, r: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "store_id": store_id, "place_id": place_id, "author_name": r.get("author") or "",
            "rating": "" if r.get("rating") is None else str(r["rating"]),
            "review_text": (r.get("body") or "").strip(), "visit_date": r.get("visited") or "",
            "visit_count": f"{r['visitCount']}번째 방문" if r.get("visitCount") else "",
            "keywords": ", ".join(r.get("keywords") or []),
            # 11-23 추가: 네이버 리뷰 id, 방문 정보 칩("코드:이름"을 |로), 방문 시각(UTC ISO)
            "naver_review_id": r.get("id") or "", "visit_categories": "|".join(r.get("vc") or []),
            "visit_datetime": r.get("vdt") or "",
        }

    def _more_reviews(self) -> List[Dict[str, Any]]:
        """'더보기'를 한 번 눌러 페이지가 스스로 받아 오는 다음 10건을 응답에서 읽는다. 실패하면 빈 목록."""
        btn = self.page.query_selector("a.fvwqf, a:has-text('펼쳐서 더보기')")
        if not btn or not btn.is_visible():
            return []
        try:
            with self.page.expect_response(
                lambda r: "graphql" in r.url and "getVisitorReviews" in (r.request.post_data or ""), timeout=6000
            ) as info:
                btn.click()
            response = info.value
            if response.status in (403, 429) or self.check_anti_bot():
                raise CrawlBlocked(f"review_pagination_http_{response.status}")
            data = response.json()
        except CrawlBlocked:
            raise
        except (PlaywrightError, ValueError):
            return []
        finally:
            self.random_sleep(0.8, 1.2)
        out = []
        for d in data if isinstance(data, list) else [data]:
            for v in (((d or {}).get("data") or {}).get("visitorReviews") or {}).get("items") or []:
                out.append({"id": v.get("id"), "author": (v.get("author") or {}).get("nickname") or v.get("nickname"),
                            "rating": v.get("rating"), "body": v.get("body"), "visited": v.get("visited"),
                            "visitCount": v.get("visitCount"),
                            "keywords": [k.get("name") for k in v.get("votedKeywords") or [] if k.get("name")],
                            "vc": [f"{c.get('code')}:{k.get('name')}" for c in v.get("visitCategories") or []
                                   for k in c.get("keywords") or []],
                            "vdt": v.get("representativeVisitDateTime") or ""})
        return out

    def read_state_reviews(self, store_id: str, place_id: str, max_reviews: int) -> Optional[List[Dict[str, Any]]]:
        """페이지 데이터에 실려 온 방문자 리뷰를 읽는다 (본문 전체·별점·고른 키워드 포함, 화면 파싱·펼쳐보기 클릭 없음).
        실려 오는 것: 글 있는 리뷰 10건 + 키워드만 고른 리뷰 10건. 글 있는 리뷰가 더 있으면 '더보기' 한 번으로 10건 더.
        모자라면 키워드만 고른 리뷰로 채운다(가게당 최대 max_reviews건은 그대로).
        None = 페이지 데이터로는 판단 못 함(화면 파싱으로 넘어감). [] = 리뷰가 없는 가게."""
        got = self.page.evaluate(
            """(pid) => {
                const s = window.__APOLLO_STATE__;
                if (!s) return null;
                const base = s['PlaceDetailBase:' + pid];
                if (!base) return null;
                const pick = v => ({
                    id: v.id, rating: v.rating, body: v.body || '', visited: v.visited || '', visitCount: v.visitCount,
                    author: (v.author && v.author.__ref && s[v.author.__ref] && s[v.author.__ref].nickname) || v.nickname || '',
                    keywords: (v.votedKeywords || []).map(k => k.name).filter(Boolean),
                    // 방문 정보(11-23): 동행·목적·예약·대기 칩("코드:이름")과 방문 시각(UTC)
                    vc: (v.visitCategories || []).flatMap(c => (c.keywords || []).map(k => c.code + ':' + k.name)),
                    vdt: v.representativeVisitDateTime || '',
                });
                const lists = {text: {items: [], total: 0}, chips: {items: [], total: 0}};
                for (const [k, v] of Object.entries(s.ROOT_QUERY || {})) {
                    if (!k.startsWith('visitorReviews(') || !v || !Array.isArray(v.items)) continue;
                    const kind = k.includes('"includeContent":false') ? 'chips' : 'text';
                    if (v.items.length >= lists[kind].items.length)
                        lists[kind] = {items: v.items.map(x => s[x.__ref]).filter(Boolean).map(pick), total: v.total || 0};
                }
                return {total: base.visitorReviewsTotal, text: lists.text, chips: lists.chips};
            }""",
            place_id,
        )
        if got is None:
            return None
        text, chips = got["text"], got["chips"]
        if not text["items"] and not chips["items"]:
            return [] if got.get("total") == 0 else None
        items = list(text["items"])
        if len(items) < max_reviews and text["total"] > len(items):
            seen = {r["id"] for r in items}
            items += [r for r in self._more_reviews() if r["id"] not in seen]
        if len(items) < max_reviews:
            items += chips["items"]
        unique = []
        ids = set()
        for row in items:
            if row.get("id"):
                if row["id"] in ids:
                    continue
                ids.add(row["id"])
            unique.append(row)
        return [self._review_row(store_id, place_id, r) for r in unique[:max_reviews]]

    def scrape_reviews(self, store_id: str, place_id: str, max_reviews: int = 20,
                       already_open: bool = False) -> List[Dict[str, Any]]:
        """방문자 리뷰 수집. 페이지 데이터에서 먼저 읽고(11-17), 안 되면 화면 파싱(예전 방식)으로 넘어간다.
        already_open: 주소 확인하느라 이미 이 가게의 리뷰 페이지를 열어 둔 경우."""
        review_url = self.review_url(place_id)
        try:
            if not already_open:
                self.open_review_page(place_id)
            got = self.read_state_reviews(store_id, place_id, max_reviews)
            if got is not None:
                return got
            return self._scrape_reviews_dom(store_id, place_id, max_reviews, review_url)
        except (CrawlBlocked, CrawlTransient):
            raise
        except PlaywrightError as e:
            raise CrawlTransient(f"scrape_error: {str(e)[:120]}")

    def _scrape_reviews_dom(self, store_id: str, place_id: str, max_reviews: int, review_url: str) -> List[Dict[str, Any]]:
        """화면 파싱 방식 (더보기·펼쳐보기 클릭 후 카드 글자를 읽음). 페이지가 이미 열려 있어야 한다."""
        reviews: List[Dict[str, Any]] = []

        try:
            # 리뷰 카드 대기 (최대 5초). 안 뜨면 차단인지 다시 보고, 리뷰 없음과 구분할 수 없으므로 일시 오류로 올린다.
            # 실행기는 같은 점포에서 이 오류가 두 번 연속 나면 재검토 대상으로 분리한다.
            try:
                self.page.wait_for_selector("li.place_apply_pui, li.EjjAW", timeout=5000)
            except PlaywrightError:
                if self.check_anti_bot():
                    raise CrawlBlocked(f"anti_bot_page: {review_url}")
                raise CrawlTransient(REVIEW_LIST_TIMEOUT)

            # 1. 안전한 리뷰 더보기 버튼 클릭 (사진 링크 절대 제외!)
            # '펼쳐서 더보기' 또는 'a.fvwqf' 만 클릭
            clicks_needed = (max_reviews // 10)
            for _ in range(clicks_needed):
                cards = self.page.query_selector_all("li.place_apply_pui, li.EjjAW")
                if len(cards) >= max_reviews:
                    break

                # 정확한 리뷰 더보기 버튼
                more_btn = self.page.query_selector("a.fvwqf, a:has-text('펼쳐서 더보기')")
                if more_btn and more_btn.is_visible():
                    try:
                        more_btn.click()
                        self.random_sleep(0.8, 1.2)
                        # 혹시라도 URL이 변경되었으면 뒤로가기
                        if "/photo" in self.page.url:
                            self.page.go_back(wait_until="domcontentloaded")
                            break
                    except Exception:
                        break
                else:
                    break

            # 2. 접힌 본문('펼쳐보기' / 본문 내 더보기) 클릭
            expand_btns = self.page.query_selector_all("li.place_apply_pui a.pui__wF7ZqM, li.place_apply_pui a:has-text('펼쳐보기')")
            for btn in expand_btns:
                try:
                    if btn.is_visible():
                        btn.click()
                        time.sleep(0.03)
                except Exception:
                    pass

            # 3. 리뷰 카드 파싱
            cards = self.page.query_selector_all("li.place_apply_pui, li.EjjAW")
            for card in cards:
                if len(reviews) >= max_reviews:
                    break

                card_text = card.inner_text().strip()
                if not card_text or len(card_text) < 5:
                    continue

                lines = [l.strip() for l in card_text.split("\n") if l.strip()]
                author_name = lines[0] if lines else ""

                # 별점
                rating = ""
                rm = re.search(r"별점\s*\n*\s*(\d+(?:\.\d+)?)", card_text)
                if rm:
                    rating = rm.group(1)

                # 방문일
                visit_date = ""
                dm = re.search(r"방문일\s*\n*([^\n]+)", card_text)
                if dm:
                    visit_date = dm.group(1).strip()

                # 방문 횟수
                visit_count = ""
                cm = re.search(r"(\d+번째\s*방문)", card_text)
                if cm:
                    visit_count = cm.group(1).strip()

                # 본문 추출: DOM 요소 우선 시도, 실패 시 텍스트 파싱
                body_el = card.query_selector(".pui__vn15t2, a.pui__GStJHb:not(.pui__hvyFHZ)")
                if body_el and len(body_el.inner_text().strip()) > 0:
                    body = body_el.inner_text().strip()
                    # 키워드 태그들
                    k_els = card.query_selector_all(".pui__jhpEyP, .pui__eug4Uq, .tag")
                    keywords = [k.inner_text().strip() for k in k_els if k.inner_text().strip()]
                else:
                    # 텍스트 라인 파싱 폴백
                    skip_words = ["팔로우", "별점", "반응 남기기", "방문일", "인증 수단", "영수증", "결제내역", "더보기", "접기", "사진"]
                    known_tags = ["맛있어요", "친절해요", "좋아요", "넓어요", "신선해요", "깔끔해요", "가성비", "분위기", "아늑해요", "청결해요"]
                    body_lines = []
                    keywords = []
                    in_header = True

                    for line in lines[1:]:
                        if any(k in line for k in ["팔로우", "별점", "점", "리뷰 "]) and in_header:
                            continue
                        if any(k in line for k in ["방문예약", "대기 시간", "입장", "에 방문"]) and in_header:
                            in_header = False
                            continue
                        if any(k in line for k in ["반응 남기기", "방문일", "인증 수단", "번째 방문"]):
                            break
                        if any(t in line for t in known_tags) and len(line) <= 20:
                            keywords.append(line)
                        else:
                            if not any(k in line for k in skip_words) and line != rating:
                                body_lines.append(line)

                    body = " ".join(body_lines)

                reviews.append({
                    "store_id": store_id,
                    "place_id": place_id,
                    "author_name": author_name,
                    "rating": rating,
                    "review_text": body,
                    "visit_date": visit_date,
                    "visit_count": visit_count,
                    "keywords": ", ".join(keywords),
                })

            if not reviews:
                raise CrawlTransient(REVIEW_LIST_TIMEOUT)
            return reviews

        except (CrawlBlocked, CrawlTransient):
            raise
        except PlaywrightError as e:
            # 중간 실패 시 일부만 저장하면 '리뷰 n건' 점포로 굳어지므로 전체를 재시도한다.
            raise CrawlTransient(f"scrape_error: {str(e)[:120]}")

    def read_place_meta(self, place_id: str) -> Dict[str, Any]:
        """지금 열린 플레이스 페이지의 네이버 측 가게 정보 (추가 요청 없음).
        검색 결과 링크 글자는 이미지 차단 때문에 '일시적인 오류…'가 되므로 페이지 데이터에서 읽는다."""
        base = self.page.evaluate(
            """(pid) => {
                const s = window.__APOLLO_STATE__ || {};
                return s['PlaceDetailBase:' + pid] || null;
            }""",
            place_id,
        )
        if not base:
            return {}
        return {
            "naver_place_name": base.get("name"),
            "naver_category": base.get("category"),
            "naver_road_address": base.get("roadAddress") or "",  # 도로명 없는 곳도 "확인함" 표시 (NULL이면 채우기가 무한 반복)
            "naver_address": base.get("address"),
            "naver_review_total": base.get("visitorReviewsTotal"),
            "naver_review_score": base.get("visitorReviewsScore"),
        }

    def read_place_menus(self, place_id) -> List[Dict[str, Any]]:
        """지금 열린 플레이스 페이지에 들어 있는 메뉴판 (추가 요청 없음).
        가게 주인이 등록한 메뉴만 있다. 명시적인 빈 목록 외에는 미확인으로 구분한다."""
        items = self.page.evaluate(
            """pid => {
                const s = window.__APOLLO_STATE__;
                if (!s || !s['PlaceDetailBase:' + pid]) return null;
                const items = Object.entries(s).filter(([k]) => k.startsWith('PlaceMenuItem:')).map(([k, v]) => ({
                    name: v.name || '', price_text: (v.price && v.price.displayText) || '',
                    price_type: (v.price && v.price.priceType) || '',
                    is_repr: (v.badges || []).includes('repr') ? 1 : 0, is_set: v.isSetMenu ? 1 : 0,
                    description: (v.description || '').slice(0, 200),
                }));
                if (items.length) return items;
                const base = s['PlaceDetailBase:' + pid];
                if (base.menuCount === 0 || (Array.isArray(base.menus) && !base.menus.length)) return [];
                return null;
            }""", str(place_id)
        )
        if items is None:
            raise CrawlTransient("menu_unverified")
        for i, m in enumerate(items):
            m["menu_order"] = i
            nums = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", m["price_text"])]
            m["price_won"] = nums[0] if nums and m["price_type"] != "dynamic" else None  # 범위면 최저가
        return items
