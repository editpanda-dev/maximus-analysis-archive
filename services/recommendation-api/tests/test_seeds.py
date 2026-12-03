"""초기 선호 상권 입력: 자동완성 검색과 시드 저장."""
import sqlite3

from fastapi.testclient import TestClient

from app.main import app


def client(tmp_path, monkeypatch):
    monkeypatch.delenv('VERCEL', raising=False); monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setenv('FEEDBACK_DB_PATH', str(tmp_path / 'seed.db'))
    return TestClient(app)


def test_area_search_returns_name_matches_first(tmp_path, monkeypatch):
    r = client(tmp_path, monkeypatch).get('/v1/areas/search', params={'q': '회기'})
    assert r.status_code == 200
    areas = r.json()['areas']
    assert 0 < len(areas) <= 8
    assert all('회기' in a['area_name'].replace(' ', '') or '회기' in a['district_name'] for a in areas)
    assert '회기' in areas[0]['area_name']


def test_seeds_store_matched_code_and_free_text(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    code = c.get('/v1/areas/search', params={'q': '경희대'}).json()['areas'][0]['area_code']
    body = {'participant': 'p1', 'entries': [{'typed_text': '경희대', 'area_code': code}, {'typed_text': '망원동 골목'}]}
    r = c.post('/v1/feedback/seeds', json=body)
    assert r.status_code == 200 and r.json() == {'saved': 2, 'matched': 1}
    with sqlite3.connect(tmp_path / 'seed.db') as db:
        rows = db.execute('SELECT participant, area_code, area_name, typed_text FROM seeds ORDER BY typed_text').fetchall()
    assert rows[0][0] == 'p1' and rows[0][1] == code and rows[0][2]
    assert rows[1][1] is None and rows[1][3] == '망원동 골목'


def test_seeds_reject_unknown_code_and_too_many(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    assert c.post('/v1/feedback/seeds', json={'participant': 'p', 'entries': [{'typed_text': 'x', 'area_code': 'NOPE'}]}).status_code == 422
    four = [{'typed_text': f'곳{i}'} for i in range(4)]
    assert c.post('/v1/feedback/seeds', json={'participant': 'p', 'entries': four}).status_code == 422


def test_area_search_explains_similar_names(tmp_path, monkeypatch):
    """외대앞역 1번/2번처럼 이름이 비슷한 상권은 도로 이름과 예시 가게로 구분할 수 있어야 한다."""
    c = client(tmp_path, monkeypatch)
    areas = {a['area_name']: a for a in c.get('/v1/areas/search', params={'q': '외대앞역', 'purpose': 'cafe'}).json()['areas']}
    one, two = areas['외대앞역 1번'], areas['외대앞역 2번']
    for area in (one, two):
        assert area['roads'] and area['store_count'] > 0 and 0 < len(area['examples']) <= 3
    assert (one['roads'], one['examples']) != (two['roads'], two['examples'])
    plain = c.get('/v1/areas/search', params={'q': '외대앞역'}).json()['areas'][0]
    assert set(plain) >= {'area_code', 'area_name', 'district_name', 'roads', 'store_count', 'examples'}
    assert c.get('/v1/areas/search', params={'q': '외대앞역', 'purpose': 'date'}).status_code == 422


def test_area_search_matches_initial_consonants_and_composing_syllable(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    names = lambda q: [a['area_name'] for a in c.get('/v1/areas/search', params={'q': q}).json()['areas']]
    assert '경희대학교(경희대)' in names('ㄱㅎㄷ')          # 초성만 입력
    assert '경희대학교(경희대)' in names('경희ㄷ')          # 마지막 글자를 조합하는 중
    assert names('경희대')[0].startswith('경희대')          # 이름 앞부분 일치가 가장 먼저


def test_resolve_maps_a_picked_place_to_the_nearest_area(tmp_path, monkeypatch):
    from app.commercial_areas import load_commercial_areas
    c = client(tmp_path, monkeypatch)
    index = load_commercial_areas()
    code = c.get('/v1/areas/search', params={'q': '경희대'}).json()['areas'][0]['area_code']
    w, s, e, n = index.bounds(code)
    inside = c.get('/v1/areas/resolve', params={'latitude': (s + n) / 2, 'longitude': (w + e) / 2}).json()
    assert inside['status'] in ('inside', 'near') and inside['area']['area_code']
    far = c.get('/v1/areas/resolve', params={'latitude': 37.4, 'longitude': 126.6}).json()  # 서해 쪽, 상권 없음
    assert far == {'status': 'out_of_range', 'max_meters': 300}
    assert c.get('/v1/areas/resolve', params={'latitude': 10, 'longitude': 127}).status_code == 422


def test_seeds_keep_rounded_coordinates_for_places_outside_the_service(tmp_path, monkeypatch):
    import sqlite3
    c = client(tmp_path, monkeypatch)
    entry = {'typed_text': '강남역 카페거리', 'purpose': 'cafe', 'latitude': 37.497952, 'longitude': 127.027619}
    assert c.post('/v1/feedback/seeds', json={'participant': 'p', 'entries': [entry]}).json() == {'saved': 1, 'matched': 0}
    with sqlite3.connect(tmp_path / 'seed.db') as db:
        assert db.execute('SELECT area_code, latitude, longitude FROM seeds').fetchone() == (None, 37.498, 127.028)
