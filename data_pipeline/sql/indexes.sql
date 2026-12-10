-- Built after bulk load. Each index serves a named access path (see docs/DATABASE.md).
SET search_path TO trialmatch_project;
CREATE INDEX IF NOT EXISTS idx_encounter_patient_date ON encounter(patient_id, encounter_date);
CREATE INDEX IF NOT EXISTS idx_event_patient_date ON clinical_event(patient_id, event_date);
CREATE INDEX IF NOT EXISTS idx_event_type_date ON clinical_event(event_type, event_date);
-- Partial: only ~8% of events carry a diagnosis code (NULL otherwise), so index just those rows.
CREATE INDEX IF NOT EXISTS idx_event_diagnosis ON clinical_event(diagnosis_code) WHERE diagnosis_code IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_note_patient_date ON clinical_note(patient_id, note_date);
CREATE INDEX IF NOT EXISTS idx_genomic_patient_gene ON genomic_result(patient_id, gene);
CREATE INDEX IF NOT EXISTS idx_genomic_gene_result ON genomic_result(gene, result);
CREATE INDEX IF NOT EXISTS idx_criterion_trial_type ON eligibility_criterion(trial_id, criterion_type);
CREATE INDEX IF NOT EXISTS idx_screening_trial_status ON screening_result(trial_id, screening_status);
CREATE INDEX IF NOT EXISTS idx_screening_patient ON screening_result(patient_id);
CREATE INDEX IF NOT EXISTS idx_evidence_screening ON screening_evidence(screening_id);
CREATE INDEX IF NOT EXISTS idx_patient_mrn ON patient(mrn text_pattern_ops);
CREATE INDEX IF NOT EXISTS idx_patient_dx ON patient(primary_diagnosis);
ANALYZE;
