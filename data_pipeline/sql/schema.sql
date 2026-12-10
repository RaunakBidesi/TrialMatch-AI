-- Academic-scale dataset schema for TrialMatch AI (see docs/DATABASE.md and docs/DATA-SPEC.md).
-- Kept separate from trialmatch_app so it never changes the web application's own tables.
-- Version 2: adds patient names/primary diagnosis, trial protocol codes, criterion freshness windows
-- and engine provenance on screenings. Apply to an existing v1 schema with
--   python data_pipeline/load_postgres.py --reset-schema trialmatch_project
CREATE SCHEMA IF NOT EXISTS trialmatch_project;
SET search_path TO trialmatch_project;

CREATE TABLE IF NOT EXISTS facility (
  facility_id BIGINT PRIMARY KEY, name VARCHAR(150), facility_type VARCHAR(50),
  city VARCHAR(100), state VARCHAR(2), zip_code VARCHAR(10), created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS provider (
  provider_id BIGINT PRIMARY KEY, facility_id BIGINT REFERENCES facility(facility_id),
  name VARCHAR(150), specialty VARCHAR(100), npi VARCHAR(20), created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS patient (
  patient_id BIGINT PRIMARY KEY, mrn VARCHAR(30), display_name VARCHAR(80), date_of_birth DATE,
  sex VARCHAR(20), race VARCHAR(50), ethnicity VARCHAR(50), zip_code VARCHAR(10),
  deceased_flag BOOLEAN, primary_diagnosis VARCHAR(50), created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS encounter (
  encounter_id BIGINT PRIMARY KEY, patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
  encounter_date TIMESTAMP, encounter_type VARCHAR(50), admission_source VARCHAR(50),
  discharge_status VARCHAR(50), facility_id BIGINT REFERENCES facility(facility_id),
  provider_id BIGINT REFERENCES provider(provider_id), created_at TIMESTAMP
);
-- Narrow primary table. Units are implied by the code (see app/evidence.py LAB_UNITS).
-- event_type: LAB, VITAL, ASSESSMENT (ECOG), DIAGNOSIS, MEDICATION, PROCEDURE.
CREATE TABLE IF NOT EXISTS clinical_event (
  event_id BIGINT PRIMARY KEY, patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
  event_date TIMESTAMP, event_type VARCHAR(50), diagnosis_code VARCHAR(30),
  lab_code VARCHAR(30), lab_value DECIMAL(12,4), medication_code VARCHAR(50),
  procedure_code VARCHAR(50), provider_id BIGINT REFERENCES provider(provider_id),
  encounter_id BIGINT REFERENCES encounter(encounter_id)
);
CREATE TABLE IF NOT EXISTS clinical_note (
  note_id BIGINT PRIMARY KEY, patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
  note_date TIMESTAMP, note_type VARCHAR(50), note_text TEXT, created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS genomic_result (
  genomic_id BIGINT PRIMARY KEY, patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
  test_date TIMESTAMP, gene VARCHAR(50), variant VARCHAR(100), result VARCHAR(100),
  test_type VARCHAR(100), lab_name VARCHAR(150), created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS trial (
  trial_id BIGINT PRIMARY KEY, nct_id VARCHAR(30), protocol_code VARCHAR(30), title TEXT, phase VARCHAR(30),
  condition VARCHAR(150), sponsor VARCHAR(150), start_date DATE, end_date DATE,
  status VARCHAR(50), created_at TIMESTAMP
);
-- structured_field/operator/value always encode the condition required to PASS
-- (an EXCLUSION "no prior transplant" is stored as prior_allogeneic_transplant eq false).
CREATE TABLE IF NOT EXISTS eligibility_criterion (
  criterion_id BIGINT PRIMARY KEY, trial_id BIGINT NOT NULL REFERENCES trial(trial_id),
  criterion_type VARCHAR(30), criterion_text TEXT, structured_field VARCHAR(100),
  operator VARCHAR(20), value VARCHAR(100), unit VARCHAR(30), max_age_days INTEGER, created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS screening_result (
  screening_id BIGINT PRIMARY KEY, patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
  trial_id BIGINT NOT NULL REFERENCES trial(trial_id), match_score DECIMAL(5,2),
  screening_status VARCHAR(30), screened_at TIMESTAMP, created_at TIMESTAMP,
  engine_version VARCHAR(30), as_of DATE,
  UNIQUE(patient_id, trial_id)
);
CREATE TABLE IF NOT EXISTS screening_evidence (
  evidence_id BIGINT PRIMARY KEY, screening_id BIGINT NOT NULL REFERENCES screening_result(screening_id),
  criterion_id BIGINT NOT NULL REFERENCES eligibility_criterion(criterion_id),
  result VARCHAR(20), evidence_text TEXT, source_type VARCHAR(50),
  source_id BIGINT, created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS app_user (
  user_id BIGINT PRIMARY KEY, facility_id BIGINT REFERENCES facility(facility_id),
  name VARCHAR(150), email VARCHAR(150), password_hash VARCHAR(255),
  role VARCHAR(30), created_at TIMESTAMP
);
