"""로그인(Supabase 토큰)과 목적별 자주 가는 상권 저장.

Supabase에는 실제로 접속하지 않는다. app.auth._fetch_user_id 를 바꿔 끼워 토큰 → 사용자 번호를 흉내 낸다.
"""
import sqlite3
import time

import pytest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app import auth
from app.main import app

USERS = {'good-a': 'user-a', 'good-b': 'user-b'}
A = {'Authorization': 'Bearer good-a'}
B = {'Authorization': 'Bearer good-b'}
EXPOSURE = {
    'participant': 'browser-1',
    'context': {'origin_name': '회기역', 'origin_latitude': 37.5897, 'origin_longitude': 127.0578,
                'purpose': 'cafe', 'max_travel_time_minutes': 30},
    'districts': [{'district_name': '회기동', 'fastest_travel_time_seconds': 1200, 'place_count': 1,
                   'places': [{'place_name': 'test', 'address': 'test', 'destination_latitude': 37.59,
                               'destination_longitude': 127.05, 'expected_travel_time_seconds': 1200,
                               'distance_meters': 1000}]}],
}


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    monkeypatch.delenv('VERCEL', raising=False)
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setenv('FEEDBACK_DB_PATH', str(tmp_path / 'login.db'))
    monkeypatch.setenv('SUPABASE_URL', 'https://example.supabase.co/')
    monkeypatch.setenv('SUPABASE_ANON_KEY', 'anon-key')
    monkeypatch.setattr(auth, '_fetch_user_id', lambda url, key, token: USERS.get(token))
    auth._cache.clear()
    yield tmp_path / 'login.db'
    auth._cache.clear()


def test_request_keeps_anonymous_rows_and_links_logged_in_rows(db_path):
    c = TestClient(app)
    anonymous = c.post('/v1/feedback/requests', json=EXPOSURE)
    logged_in = c.post('/v1/feedback/requests', json=EXPOSURE, headers=A)
    assert anonymous.status_code == 200 and logged_in.status_code == 200
    with sqlite3.connect(db_path) as db:
        rows = dict(db.execute('SELECT id, user_id FROM requests'))
    assert rows == {anonymous.json()['request_id']: None, logged_in.json()['request_id']: 'user-a'}


def test_bad_or_unverifiable_token_is_refused_not_stored_as_anonymous(db_path, monkeypatch):
    c = TestClient(app)
    assert c.post('/v1/feedback/requests', json=EXPOSURE, headers={'Authorization': 'Bearer nope'}).status_code == 401
    assert c.post('/v1/feedback/requests', json=EXPOSURE, headers={'Authorization': 'Basic abc'}).status_code == 401
    monkeypatch.delenv('SUPABASE_URL')
    assert c.post('/v1/feedback/requests', json=EXPOSURE, headers={'Authorization': 'Bearer new-token'}).status_code == 503
    assert not db_path.exists()  # 저장 단계까지 가지 않는다


def test_token_is_checked_once_then_cached(db_path, monkeypatch):
    calls = []
    monkeypatch.setattr(auth, '_fetch_user_id', lambda url, key, token: calls.append(url) or USERS.get(token))
    assert auth.user_id_from_header('Bearer good-a') == 'user-a'
    assert auth.user_id_from_header('bearer good-a') == 'user-a'
    assert calls == ['https://example.supabase.co']


def test_purpose_seeds_store_purpose_order_and_user(db_path):
    c = TestClient(app)
    code = c.get('/v1/areas/search', params={'q': '경희대'}).json()['areas'][0]['area_code']
    entries = [
        {'typed_text': '경희대', 'area_code': code, 'purpose': 'food'},
        {'typed_text': '망원동 골목', 'purpose': 'food'},
        {'typed_text': '회기', 'purpose': 'cafe'},
    ]
    r = c.post('/v1/feedback/seeds', json={'participant': 'browser-1', 'entries': entries}, headers=A)
    assert r.status_code == 200 and r.json() == {'saved': 3, 'matched': 1}
    with sqlite3.connect(db_path) as db:
        rows = db.execute('SELECT purpose, position, typed_text, area_code, user_id, participant FROM seeds ORDER BY purpose, position').fetchall()
    assert rows == [
        ('cafe', 1, '회기', None, 'user-a', 'browser-1'),
        ('food', 1, '경희대', code, 'user-a', 'browser-1'),
        ('food', 2, '망원동 골목', None, 'user-a', 'browser-1'),
    ]


def test_seed_limits_per_purpose_and_unknown_purpose(db_path):
    c = TestClient(app)
    three_cafes = [{'typed_text': f'카페{i}', 'purpose': 'cafe'} for i in range(3)]
    assert c.post('/v1/feedback/seeds', json={'participant': 'p', 'entries': three_cafes}).status_code == 422
    assert c.post('/v1/feedback/seeds', json={'participant': 'p', 'entries': [{'typed_text': 'x', 'purpose': 'date'}]}).status_code == 422
    ten = [{'typed_text': f'{p}{i}', 'purpose': p} for p in ('food', 'cafe', 'study', 'shopping', 'leisure') for i in range(2)]
    assert c.post('/v1/feedback/seeds', json={'participant': 'p', 'entries': ten}).json() == {'saved': 10, 'matched': 0}


def test_my_seeds_returns_only_my_latest_save(db_path):
    c = TestClient(app)
    first = [{'typed_text': '처음', 'purpose': 'food'}]
    second = [{'typed_text': '둘째 카페', 'purpose': 'cafe'}, {'typed_text': '둘째 공부', 'purpose': 'study'}]
    assert c.post('/v1/feedback/seeds', json={'participant': 'phone', 'entries': first}, headers=A).status_code == 200
    time.sleep(0.01)
    assert c.post('/v1/feedback/seeds', json={'participant': 'laptop', 'entries': second}, headers=A).status_code == 200
    assert c.post('/v1/feedback/seeds', json={'participant': 'x', 'entries': [{'typed_text': '남의 것', 'purpose': 'food'}]}, headers=B).status_code == 200
    mine = c.get('/v1/feedback/seeds/me', headers=A)
    assert mine.status_code == 200
    assert [(e['purpose'], e['typed_text']) for e in mine.json()['entries']] == [('cafe', '둘째 카페'), ('study', '둘째 공부')]
    assert [e['typed_text'] for e in c.get('/v1/feedback/seeds/me', headers=B).json()['entries']] == ['남의 것']
    assert c.get('/v1/feedback/seeds/me').status_code == 401
    assert c.get('/v1/feedback/seeds/me', headers={'Authorization': 'Bearer nope'}).status_code == 401


def test_database_from_first_pilot_is_upgraded_in_place(db_path):
    with sqlite3.connect(db_path) as db:
        db.executescript('''
          CREATE TABLE requests(id TEXT PRIMARY KEY, participant TEXT, created_at TEXT, context TEXT, candidates TEXT);
          CREATE TABLE events(id TEXT PRIMARY KEY, request_id TEXT REFERENCES requests(id), created_at TEXT, kind TEXT, district_rank INTEGER, place_rank INTEGER);
          CREATE TABLE seeds(id TEXT PRIMARY KEY, participant TEXT, created_at TEXT, area_code TEXT, area_name TEXT, typed_text TEXT);
          INSERT INTO seeds VALUES('old', 'p0', '2026-11-12T00:00:00+00:00', NULL, NULL, '옛 입력');
        ''')
    c = TestClient(app)
    assert c.post('/v1/feedback/seeds', json={'participant': 'p1', 'entries': [{'typed_text': '새 입력', 'purpose': 'cafe'}]}).status_code == 200
    with sqlite3.connect(db_path) as db:
        rows = db.execute('SELECT typed_text, purpose, position, user_id FROM seeds ORDER BY created_at').fetchall()
    assert rows == [('옛 입력', None, None, None), ('새 입력', 'cafe', 1, None)]


def test_browser_may_send_the_authorization_header():
    cors = next(m for m in app.user_middleware if m.cls is CORSMiddleware)
    origin = cors.kwargs['allow_origins'][0]
    r = TestClient(app).options('/v1/feedback/seeds', headers={
        'Origin': origin,
        'Access-Control-Request-Method': 'POST',
        'Access-Control-Request-Headers': 'authorization,content-type',
    })
    assert r.status_code == 200
    assert 'authorization' in r.headers['access-control-allow-headers'].lower()
