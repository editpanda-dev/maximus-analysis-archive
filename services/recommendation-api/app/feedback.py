"""Pilot event store.

Backends, chosen per request:
- DATABASE_URL set  -> external Postgres (Supabase). Required on Vercel.
- VERCEL=1 without DATABASE_URL -> 503, because the serverless disk is ephemeral.
- otherwise -> local SQLite at FEEDBACK_DB_PATH (default data/feedback.sqlite3).

Login is optional. When the web app sends a Supabase access token, the verified
user id is stored next to the anonymous browser id (requests.user_id,
seeds.user_id). Rows written without a token keep user_id NULL.

Exports are read from the database directly, never through a public endpoint.
"""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, model_validator

from .auth import require_user_id, user_id_from_header

from .live_models import AreaRecommendation, DistrictRecommendation, LiveRecommendationRequest, SelectedPurpose
from .local_planning import BrowsePlace, PlannedArea

router = APIRouter(prefix='/v1/feedback')

SQLITE_SCHEMA = '''
  CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, participant TEXT, created_at TEXT, context TEXT, candidates TEXT);
  CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, request_id TEXT REFERENCES requests(id), created_at TEXT, kind TEXT, district_rank INTEGER, place_rank INTEGER);
  CREATE TABLE IF NOT EXISTS seeds(id TEXT PRIMARY KEY, participant TEXT, created_at TEXT, area_code TEXT, area_name TEXT, typed_text TEXT);
'''

# Columns added on 2026-11-19 (login + purpose-specific seeds). CREATE TABLE above
# keeps the first pilot's shape so existing local files are upgraded in place.
SQLITE_ADDED_COLUMNS = (
    ('requests', 'user_id', 'TEXT'),
    ('seeds', 'user_id', 'TEXT'),
    ('seeds', 'purpose', 'TEXT'),
    ('seeds', 'position', 'INTEGER'),
    ('seeds', 'latitude', 'REAL'),   # 2026-12-03: 목록에 없어 장소 검색으로 고른 입력의 좌표(소수 셋째 자리)
    ('seeds', 'longitude', 'REAL'),
)

# Kept identical to db/supabase_schema.sql. The tables live in a dedicated
# schema that Supabase's public Data API does not expose, and RLS is enabled
# with no policies so anon/authenticated keys can never read pilot logs.
POSTGRES_SCHEMA = '''
  CREATE SCHEMA IF NOT EXISTS feedback;
  CREATE TABLE IF NOT EXISTS feedback.requests(
    id TEXT PRIMARY KEY,
    participant TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    context JSONB NOT NULL,
    candidates JSONB NOT NULL
  );
  CREATE TABLE IF NOT EXISTS feedback.events(
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES feedback.requests(id),
    created_at TIMESTAMPTZ NOT NULL,
    kind TEXT NOT NULL,
    district_rank INTEGER NOT NULL,
    place_rank INTEGER
  );
  CREATE INDEX IF NOT EXISTS events_request_id_idx ON feedback.events(request_id);
  CREATE TABLE IF NOT EXISTS feedback.seeds(
    id TEXT PRIMARY KEY,
    participant TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    area_code TEXT,
    area_name TEXT,
    typed_text TEXT NOT NULL
  );
  CREATE INDEX IF NOT EXISTS seeds_participant_idx ON feedback.seeds(participant);
  ALTER TABLE feedback.requests ADD COLUMN IF NOT EXISTS user_id TEXT;
  ALTER TABLE feedback.seeds ADD COLUMN IF NOT EXISTS user_id TEXT;
  ALTER TABLE feedback.seeds ADD COLUMN IF NOT EXISTS purpose TEXT;
  ALTER TABLE feedback.seeds ADD COLUMN IF NOT EXISTS position INTEGER;
  ALTER TABLE feedback.seeds ADD COLUMN IF NOT EXISTS latitude DOUBLE PRECISION;
  ALTER TABLE feedback.seeds ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION;
  CREATE INDEX IF NOT EXISTS requests_user_id_idx ON feedback.requests(user_id);
  CREATE INDEX IF NOT EXISTS seeds_user_id_idx ON feedback.seeds(user_id);
  ALTER TABLE feedback.requests ENABLE ROW LEVEL SECURITY;
  ALTER TABLE feedback.events ENABLE ROW LEVEL SECURITY;
  ALTER TABLE feedback.seeds ENABLE ROW LEVEL SECURITY;
'''

_postgres_schema_ready: set[str] = set()


def _database_url() -> str:
    return os.environ.get('DATABASE_URL', '').strip()


@contextmanager
def _sqlite():
    path = Path(os.environ.get('FEEDBACK_DB_PATH', str(Path(__file__).resolve().parents[1] / 'data' / 'feedback.sqlite3')))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        db.executescript(SQLITE_SCHEMA)
        for table, column, kind in SQLITE_ADDED_COLUMNS:
            if column not in {row[1] for row in db.execute(f'PRAGMA table_info({table})')}:
                db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {kind}')
        with db:
            yield db
    finally:
        db.close()


@contextmanager
def _postgres(url: str):
    try:
        import psycopg
    except ImportError as error:  # pragma: no cover - deployment misconfiguration
        raise HTTPException(503, 'Feedback database driver is not installed.') from error
    try:
        # prepare_threshold=None: Supabase's transaction pooler (port 6543)
        # does not support server-side prepared statements.
        with psycopg.connect(url, prepare_threshold=None, connect_timeout=5) as db:
            if url not in _postgres_schema_ready:
                db.execute(POSTGRES_SCHEMA)
                db.commit()
                _postgres_schema_ready.add(url)
            yield db
    except psycopg.Error as error:
        raise HTTPException(503, 'Feedback database is temporarily unavailable.') from error


@contextmanager
def connect():
    """Yield (connection, placeholder_style)."""
    url = _database_url()
    if url:
        with _postgres(url) as db:
            yield db, 'postgres'
        return
    if os.environ.get('VERCEL') == '1':
        # Never acknowledge a durable training record on an ephemeral disk.
        raise HTTPException(503, 'Feedback requires a persistent database on this deployment.')
    with _sqlite() as db:
        yield db, 'sqlite'


class Exposure(BaseModel):
    participant: str = Field(min_length=1, max_length=100)
    context: LiveRecommendationRequest
    districts: list[PlannedArea | AreaRecommendation | DistrictRecommendation] = Field(max_length=100)


class Event(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    request_id: str = Field(min_length=1, max_length=100)
    kind: Literal['district_impression', 'district_click', 'place_impression', 'place_click', 'map_open']
    district_rank: int = Field(ge=1)
    place_rank: int | None = Field(default=None, ge=1)


@router.post('/requests')
def register(payload: Exposure, authorization: str | None = Header(default=None)):
    user_id = user_id_from_header(authorization)
    request_id = str(uuid4())
    # Training context stores rounded origin; exact GPS/name are not retained.
    context = payload.context.model_dump()
    context['origin_name'] = 'withheld'
    for key in ('origin_latitude', 'origin_longitude'):
        context[key] = round(context[key], 3)
    # Display reasons and route geometry can reveal the exact origin.
    # Omit them only from training storage, not from live API responses.
    candidates = [
        district.model_dump(exclude={
            'recommendation_reason': True,
            'places': {
                '__all__': {
                    'route_steps': {'__all__': {'path_coordinates'}}
                }
            },
        })
        for district in payload.districts
    ]
    row = (
        request_id,
        payload.participant,
        datetime.now(timezone.utc).isoformat(),
        json.dumps(context, ensure_ascii=False),
        json.dumps(candidates, ensure_ascii=False),
        user_id,
    )
    with connect() as (db, style):
        if style == 'postgres':
            db.execute(
                'INSERT INTO feedback.requests(id,participant,created_at,context,candidates,user_id) '
                'VALUES(%s,%s,%s,%s::jsonb,%s::jsonb,%s)', row)
            db.commit()
        else:
            db.execute('INSERT INTO requests(id,participant,created_at,context,candidates,user_id) VALUES(?,?,?,?,?,?)', row)
    return {'request_id': request_id}


@router.post('/events')
def record(payload: Event):
    with connect() as (db, style):
        if style == 'postgres':
            found = db.execute('SELECT candidates FROM feedback.requests WHERE id=%s', (payload.request_id,)).fetchone()
        else:
            found = db.execute('SELECT candidates FROM requests WHERE id=?', (payload.request_id,)).fetchone()
        if not found:
            raise HTTPException(404, 'Unknown recommendation request')
        candidates = found[0] if isinstance(found[0], list) else json.loads(found[0])
        if payload.district_rank > len(candidates):
            raise HTTPException(422, 'Unknown district rank')
        if payload.kind.startswith('place_') or payload.kind == 'map_open':
            if payload.place_rank is None or payload.place_rank > len(candidates[payload.district_rank-1]['places']):
                raise HTTPException(422, 'Unknown place rank')
        row = (payload.id, payload.request_id, datetime.now(timezone.utc).isoformat(), payload.kind, payload.district_rank, payload.place_rank)
        if style == 'postgres':
            db.execute(
                'INSERT INTO feedback.events(id,request_id,created_at,kind,district_rank,place_rank) '
                'VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING', row)
            db.commit()
        else:
            db.execute('INSERT OR IGNORE INTO events(id,request_id,created_at,kind,district_rank,place_rank) VALUES(?,?,?,?,?,?)', row)
    return {'saved': True}


class AreaPlaces(BaseModel):
    district_rank: int = Field(ge=1)
    area_code: str = Field(min_length=1, max_length=20)
    places: list[BrowsePlace] = Field(max_length=2000)


@router.post('/requests/{request_id}/places')
def attach_places(request_id: str, payload: AreaPlaces):
    """카드를 눌러 불러온 점포 목록을 같은 요청에 붙인다.
    예전에는 웹이 점포 목록이 붙은 화면을 새 요청으로 다시 등록해, 추천 한 번에 요청 행이 여러 개 생기고
    클릭이 행마다 흩어졌다. 이제 요청은 추천 한 번에 한 행이고, 점포 목록만 그 행에 채운다.
    이미 점포가 붙은 상권은 바꾸지 않는다(처음 본 목록이 기록된 목록)."""
    with connect() as (db, style):
        sql = 'SELECT candidates FROM feedback.requests WHERE id=%s' if style == 'postgres' else 'SELECT candidates FROM requests WHERE id=?'
        found = db.execute(sql, (request_id,)).fetchone()
        if not found:
            raise HTTPException(404, 'Unknown recommendation request')
        candidates = found[0] if isinstance(found[0], list) else json.loads(found[0])
        if payload.district_rank > len(candidates) or candidates[payload.district_rank-1].get('area_code') != payload.area_code:
            raise HTTPException(422, 'Unknown district rank')
        target = candidates[payload.district_rank-1]
        if target.get('places'):
            return {'saved': False, 'place_count': len(target['places'])}
        target['places'] = [place.model_dump() for place in payload.places]
        target['place_count'] = len(payload.places); target['places_loaded'] = True
        text = json.dumps(candidates, ensure_ascii=False)
        if style == 'postgres':
            db.execute('UPDATE feedback.requests SET candidates=%s::jsonb WHERE id=%s', (text, request_id))
            db.commit()
        else:
            db.execute('UPDATE requests SET candidates=? WHERE id=?', (text, request_id))
    return {'saved': True, 'place_count': len(payload.places)}


# ---------- 자주 가는 상권(시드) ----------
# 사용자가 상권을 직접 입력한다. 자동완성으로 고른 경우 area_code가 있고,
# 목록에 없는 곳을 그대로 입력한 경우 area_code 없이 입력 문자열만 남긴다(최대 40자).
# 클릭 0회 사용자의 개인화 출발점으로 쓴다.
#  - purpose 없음: 첫 파일럿 방식("좋았던 상권" 최대 3곳). 이전 웹 버전과의 호환용.
#  - purpose 있음: 목적마다 최대 2곳 (2026-11-19 추가).
# 저장은 덧붙이기만 한다. 같은 사람이 다시 저장하면 created_at이 가장 늦은 묶음이 현재 값이다.
SEEDS_WITHOUT_PURPOSE_MAX = 3
SEEDS_PER_PURPOSE_MAX = 2


class SeedEntry(BaseModel):
    typed_text: str = Field(min_length=1, max_length=40)
    area_code: str | None = Field(default=None, max_length=20)
    purpose: SelectedPurpose | None = None
    # 목록에 없어 장소 검색으로 고른 경우의 좌표. 추천 범위(786곳) 밖이라 area_code가 없어도 취향 정보로 남긴다.
    # 저장할 때 소수 셋째 자리(약 100m)로 반올림한다.
    latitude: float | None = Field(default=None, ge=33, le=39)
    longitude: float | None = Field(default=None, ge=124, le=132)


class SeedPayload(BaseModel):
    participant: str = Field(min_length=1, max_length=100)
    entries: list[SeedEntry] = Field(min_length=1, max_length=SEEDS_WITHOUT_PURPOSE_MAX + SEEDS_PER_PURPOSE_MAX * 5)

    @model_validator(mode='after')
    def limit_entries_per_purpose(self):
        counts: dict[str | None, int] = {}
        for entry in self.entries:
            counts[entry.purpose] = counts.get(entry.purpose, 0) + 1
        if counts.get(None, 0) > SEEDS_WITHOUT_PURPOSE_MAX:
            raise ValueError('Too many areas without a purpose')
        if any(count > SEEDS_PER_PURPOSE_MAX for purpose, count in counts.items() if purpose is not None):
            raise ValueError('Too many areas for one purpose')
        return self


SEED_COLUMNS = 'id,participant,created_at,area_code,area_name,typed_text,user_id,purpose,position,latitude,longitude'


@router.post('/seeds')
def record_seeds(payload: SeedPayload, authorization: str | None = Header(default=None)):
    from .local_planning import load_planner
    user_id = user_id_from_header(authorization)
    areas = load_planner().areas
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    positions: dict[str | None, int] = {}
    for entry in payload.entries:
        area = areas.get(entry.area_code) if entry.area_code else None
        if entry.area_code and area is None:
            raise HTTPException(422, 'Unknown commercial area')
        positions[entry.purpose] = positions.get(entry.purpose, 0) + 1
        rows.append((str(uuid4()), payload.participant, now, entry.area_code, area['area_name'] if area else None,
                     entry.typed_text.strip(), user_id, entry.purpose, positions[entry.purpose],
                     None if entry.latitude is None else round(entry.latitude, 3), None if entry.longitude is None else round(entry.longitude, 3)))
    with connect() as (db, style):
        for row in rows:
            if style == 'postgres':
                db.execute(f'INSERT INTO feedback.seeds({SEED_COLUMNS}) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)', row)
            else:
                db.execute(f'INSERT INTO seeds({SEED_COLUMNS}) VALUES(?,?,?,?,?,?,?,?,?,?,?)', row)
        if style == 'postgres':
            db.commit()
    return {'saved': len(rows), 'matched': sum(1 for r in rows if r[3])}


@router.get('/seeds/me')
def my_seeds(authorization: str | None = Header(default=None)):
    """로그인한 사용자가 가장 최근에 저장한 묶음. 다른 기기에서 이어서 고칠 때 쓴다. 본인 것만 돌려준다."""
    user_id = require_user_id(authorization)
    select = 'SELECT purpose, area_code, area_name, typed_text FROM {table} WHERE user_id={p} AND created_at=(SELECT max(created_at) FROM {table} WHERE user_id={p}) ORDER BY purpose, position'
    with connect() as (db, style):
        if style == 'postgres':
            found = db.execute(select.format(table='feedback.seeds', p='%s'), (user_id, user_id)).fetchall()
        else:
            found = db.execute(select.format(table='seeds', p='?'), (user_id, user_id)).fetchall()
    return {'entries': [
        {'purpose': purpose, 'area_code': area_code, 'area_name': area_name, 'typed_text': typed_text}
        for purpose, area_code, area_name, typed_text in found
    ]}
