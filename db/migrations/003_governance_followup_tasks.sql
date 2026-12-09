CREATE TABLE IF NOT EXISTS governance_followup_task (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_id VARCHAR(30) NOT NULL,
    entity_type VARCHAR(30) NOT NULL,
    entity_key VARCHAR(160) NOT NULL,
    task_type VARCHAR(50) NOT NULL,
    title VARCHAR(160) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    details_json TEXT,
    note TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(domain_id, entity_type, entity_key, task_type)
);
CREATE INDEX IF NOT EXISTS idx_followup_task_domain_status
ON governance_followup_task(domain_id, status, task_type, updated_at);
