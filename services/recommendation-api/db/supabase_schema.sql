-- 어디가지 파일럿 피드백 로그 스키마 (Supabase Postgres)
-- API가 첫 요청 때 같은 DDL을 자동 실행하므로 수동 실행은 선택 사항입니다.
-- feedback 스키마는 Supabase Data API(PostgREST)에 노출되지 않으며,
-- RLS를 켜고 정책을 두지 않아 anon/authenticated 키로는 읽거나 쓸 수 없습니다.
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
-- 2026-11-19: 로그인(user_id = Supabase Auth 사용자 번호)과 목적별 자주 가는 상권(purpose, position)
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
