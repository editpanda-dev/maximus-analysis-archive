"""Postgres (Supabase) feedback backend.

The integration test runs only when TEST_DATABASE_URL points at a disposable
Postgres database, e.g.
  TEST_DATABASE_URL=postgresql://postgres@localhost:5432/postgres pytest tests/test_feedback_postgres.py
Never point it at the production Supabase project.
"""
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import feedback
from app.main import app

PAYLOAD = {
    'participant': 'pg-test',
    'context': {'origin_name': '회기역', 'origin_latitude': 37.5897, 'origin_longitude': 127.0578,
                'purpose': 'cafe', 'max_travel_time_minutes': 30},
    'districts': [{'district_name': '회기동', 'fastest_travel_time_seconds': 1200, 'place_count': 1,
                   'places': [{'place_name': 'test', 'address': 'test', 'destination_latitude': 37.59,
                               'destination_longitude': 127.05, 'expected_travel_time_seconds': 1200,
                               'distance_meters': 1000}]}],
}


def test_database_url_takes_priority_over_vercel_guard(monkeypatch):
    used = []

    class FakeConnection:
        def execute(self, sql, params=()):
            used.append(sql)
            return self
        def commit(self):
            pass

    from contextlib import contextmanager

    @contextmanager
    def fake_postgres(url):
        assert url == 'postgresql://example/db'
        yield FakeConnection()

    monkeypatch.setenv('VERCEL', '1')
    monkeypatch.setenv('DATABASE_URL', 'postgresql://example/db')
    monkeypatch.setattr(feedback, '_postgres', fake_postgres)
    response = TestClient(app).post('/v1/feedback/requests', json=PAYLOAD)
    assert response.status_code == 200
    assert any('feedback.requests' in sql for sql in used)


def test_vercel_without_database_url_still_refuses(monkeypatch):
    monkeypatch.setenv('VERCEL', '1')
    monkeypatch.delenv('DATABASE_URL', raising=False)
    response = TestClient(app).post('/v1/feedback/requests', json=PAYLOAD)
    assert response.status_code == 503


@pytest.mark.skipif(not os.environ.get('TEST_DATABASE_URL'), reason='TEST_DATABASE_URL not set')
def test_postgres_round_trip_dedup_and_validation(monkeypatch):
    psycopg = pytest.importorskip('psycopg')
    url = os.environ['TEST_DATABASE_URL']
    monkeypatch.setenv('DATABASE_URL', url)
    monkeypatch.delenv('VERCEL', raising=False)
    client = TestClient(app)

    response = client.post('/v1/feedback/requests', json=PAYLOAD)
    assert response.status_code == 200
    request_id = response.json()['request_id']
    event = {'id': f'evt-{uuid4()}', 'request_id': request_id, 'kind': 'district_click', 'district_rank': 1}
    assert client.post('/v1/feedback/events', json=event).status_code == 200
    assert client.post('/v1/feedback/events', json=event).status_code == 200  # duplicate ignored
    place = {**event, 'id': f'evt-{uuid4()}', 'kind': 'place_click', 'place_rank': 1}
    assert client.post('/v1/feedback/events', json=place).status_code == 200
    assert client.post('/v1/feedback/events', json={**place, 'id': 'x', 'place_rank': 2}).status_code == 422
    assert client.post('/v1/feedback/events', json={**event, 'district_rank': 2}).status_code == 422
    assert client.post('/v1/feedback/events', json={**event, 'request_id': 'missing'}).status_code == 404

    with psycopg.connect(url) as db:
        context = db.execute('SELECT context FROM feedback.requests WHERE id=%s', (request_id,)).fetchone()[0]
        count = db.execute('SELECT count(*) FROM feedback.events WHERE request_id=%s', (request_id,)).fetchone()[0]
    assert context['origin_name'] == 'withheld'
    assert context['origin_latitude'] == 37.590
    assert count == 2
