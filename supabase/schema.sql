-- TrialMatch AI 2.0 synthetic evaluation schema; apply using Supabase SQL Editor.
-- Backend connects using SUPABASE_DB_URL (Postgres/session pooler with TLS).
-- This schema does not use Supabase Auth. Backend server sessions enforce RBAC.
-- No frontend API keys or direct browser table access are required.
CREATE SCHEMA IF NOT EXISTS trialmatch_app;
REVOKE ALL ON SCHEMA trialmatch_app FROM PUBLIC, anon, authenticated;
SET search_path TO trialmatch_app;
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,name TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('crc','pi','admin')),active INTEGER NOT NULL CHECK(active IN(0,1)),hash TEXT NOT NULL,last TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),expires DOUBLE PRECISION NOT NULL,csrf TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS patients(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trials(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS screenings(id TEXT PRIMARY KEY,patient TEXT NOT NULL REFERENCES patients(id),trial TEXT NOT NULL REFERENCES trials(id),payload TEXT NOT NULL,UNIQUE(patient,trial));
CREATE TABLE IF NOT EXISTS decisions(id BIGSERIAL PRIMARY KEY,screening TEXT NOT NULL REFERENCES screenings(id),payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id BIGSERIAL PRIMARY KEY,payload TEXT NOT NULL,prev TEXT NOT NULL,hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attempts(key TEXT PRIMARY KEY,count INTEGER NOT NULL,until DOUBLE PRECISION NOT NULL);
CREATE OR REPLACE FUNCTION prevent_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Audit is append only'; END; $$;
DROP TRIGGER IF EXISTS audit_no_mutation ON audit;
CREATE TRIGGER audit_no_mutation BEFORE UPDATE OR DELETE ON audit FOR EACH ROW EXECUTE FUNCTION prevent_audit_mutation();
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE patients ENABLE ROW LEVEL SECURITY;
ALTER TABLE trials ENABLE ROW LEVEL SECURITY;
ALTER TABLE screenings ENABLE ROW LEVEL SECURITY;
ALTER TABLE decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE attempts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON ALL TABLES IN SCHEMA trialmatch_app FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA trialmatch_app FROM PUBLIC, anon, authenticated;
-- For a dedicated backend DB role, grant only required privileges. Keep this
-- schema OUT of Supabase exposed schemas. Never put DB credentials in browser.
-- Migration owner and DB administrator can bypass RLS/triggers: external audit
-- anchoring, least-privilege deployment and independent backups remain necessary.
