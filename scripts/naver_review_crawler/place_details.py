"""공개 플레이스 상세 정보. 제공 여부를 모르는 항목은 비워 둔다."""
import json
import sqlite3

from playwright.sync_api import Error as PlaywrightError

from ultra_fast_crawler import CrawlBlocked, CrawlTransient

# 리뷰 작성자·개인 사진은 제외하고 점포 자체의 필드만 보존한다.
FIELDS = {
    "hours": ("newBusinessHours", "businessHours", "openingHours", "openingHoursSpecification"),
    "holiday": ("holiday", "holidays", "dayOff"),
    "break_time": ("breakTime", "breakTimes"),
    "last_order": ("lastOrder", "lastOrderTime"),
    "facilities": ("facilities", "conveniences", "convenience", "amenityFeature"),
    "seats": ("seatCount", "seats", "seatingCapacity", "roomInfo"),
    "booking": ("bookingUrl", "bookingBusinessId", "acceptsReservations", "reservation"),
    "description": ("description", "introduction", "businessDescription"),
    "languages": ("availableLanguage", "languages", "foreignLanguage"),
    "photo": ("image", "imageUrl", "representativeImage"),
    "menu_photos": ("menuImages", "menuImageUrls", "menuPhotos"),
}


def ensure_schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS place_details (
        place_id TEXT PRIMARY KEY, source TEXT NOT NULL, fields_json TEXT NOT NULL,
        collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")


def read_details(page, pid):
    # 현재 점포와 연결된 객체만 따라간다. 다른 추천 점포의 정보는 제외한다.
    data = page.evaluate("""([pid,fields]) => {
        const s=window.__APOLLO_STATE__ || {};
        const base=s['PlaceDetailBase:'+pid];
        if (!base) return null;
        function resolve(v, depth) {
            if (depth<=0) return null;
            if (v && v.__ref) return resolve(s[v.__ref],depth-1);
            if (Array.isArray(v)) return v.map(x=>resolve(x,depth-1));
            if (v && typeof v==='object') return Object.fromEntries(Object.entries(v)
                .filter(([k])=>!['__typename','author','reviews','owner'].includes(k))
                .map(([k,x])=>[k.split('(')[0],resolve(x,depth-1)]));
            return v;
        }
        const details=[base];
        for (const [key,entry] of Object.entries(s.ROOT_QUERY || {})) {
            if (!key.startsWith('placeDetail') || entry?.base?.__ref !== 'PlaceDetailBase:'+pid) continue;
            const d=Object.fromEntries(Object.entries(entry).map(([k,v])=>[k.split('(')[0],v]));
            const booking=d.naverBooking || {};
            const info=d.informationTab || {};
            const photos=Object.entries(s).filter(([k,v])=>
                k.startsWith('PlaceDetailTopPhotoItem:'+pid+'_business') && v?.originalUrl &&
                !v.visitorReview && !v.originalUrl.includes('pup-review-phinf.'))
                .map(([,v])=>v.originalUrl);
            details.push(d, {
                bookingUrl: booking.naverBookingUrl || booking.naverBookingHubUrl,
                bookingBusinessId: booking.bookingBusinessId,
                facilities: info.facilities, imageUrl: photos[0],
                roomInfo: d.restaurantInfoTabDetails?.seats || d.restaurantInfoTabDetails?.seatInfo,
            });
        }
        for(const [k,v] of Object.entries(s)) {
            if (/^PlaceDetail[^:]*:/.test(k) && k.endsWith(':'+pid) && v!==base) details.push(v);
        }
        for(const tag of document.querySelectorAll('script[type="application/ld+json"]')) {
            try {
                const v=JSON.parse(tag.textContent);
                if (v.name && v.name===base.name) details.push(v);
            } catch {}
        }
        return details.map(d=>Object.fromEntries(Object.entries(d)
            .filter(([k])=>fields.includes(k.split('(')[0]))
            .map(([k,v])=>[k.split('(')[0],resolve(v,7)])));
    }""", [str(pid), [name for names in FIELDS.values() for name in names]])
    if not data:
        return None
    result = {}
    for key, names in FIELDS.items():
        values = [obj[name] for obj in data for name in names
                  if obj.get(name) not in (None, "", [], {})]
        if values:
            result[key] = values
    for groups in result.get("hours", []):
        if not isinstance(groups, list):
            continue
        for group in groups:
            if not isinstance(group, dict):
                continue
            days = group.get("businessHours")
            if not isinstance(days, list):
                continue
            for day in days:
                if not isinstance(day, dict):
                    continue
                for field, key in (("breakHours", "break_time"), ("lastOrderTimes", "last_order")):
                    if day.get(field):
                        result.setdefault(key, []).append({"day": day.get("day"), "value": day[field]})
                if "휴무" in (day.get("description") or ""):
                    result.setdefault("holiday", []).append({"day": day.get("day"), "text": day["description"]})
    if "photo" in result:
        result["photo"] = [url for url in result["photo"]
                           if isinstance(url, str) and url.startswith("https://")
                           and "pup-review-phinf." not in url]
        if not result["photo"]:
            del result["photo"]
    return result


def read_home(crawler, pid):
    url = f"https://m.place.naver.com/restaurant/{pid}/home"
    response = crawler._goto(url, timeout=18000)
    if response is None or response.status != 200:
        raise CrawlTransient(f"home_http_{response.status if response else 'missing'}")
    try:
        crawler.page.wait_for_timeout(1500)
        if crawler.check_anti_bot():
            raise CrawlBlocked("home_security_check")
        return read_details(crawler.page, pid)
    except PlaywrightError as exc:
        raise CrawlTransient("home_parse_error") from exc


def collect_details(crawler, pid, db):
    try:
        data = read_details(crawler.page, pid) or {}
        if not data.get("hours") or not data.get("description"):
            crawler.random_sleep(1.8, 3.2)
            home = read_home(crawler, pid)
            if home:
                data.update(home)
    except (PlaywrightError, TypeError, ValueError) as exc:
        raise CrawlTransient("place_detail_parse") from exc
    if not data:
        return False
    with sqlite3.connect(db) as con:
        ensure_schema(con)
        previous = con.execute("SELECT fields_json FROM place_details WHERE place_id=?", (pid,)).fetchone()
        if previous:
            data = {**json.loads(previous[0]), **data}
        con.execute("""INSERT OR REPLACE INTO place_details(place_id,source,fields_json)
                       VALUES(?,?,?)""", (pid, crawler.page.url, json.dumps(data, ensure_ascii=False)))
    return True
