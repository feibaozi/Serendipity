CREATE TABLE IF NOT EXISTS governance_refresh_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date DATE NOT NULL,
    domain_id VARCHAR(30) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'success',
    runtime_theme_count INT DEFAULT 0,
    theme_inserts INT DEFAULT 0,
    theme_updates INT DEFAULT 0,
    official_theme_count INT DEFAULT 0,
    candidate_theme_count INT DEFAULT 0,
    chain_candidate_inserts INT DEFAULT 0,
    stock_candidate_inserts INT DEFAULT 0,
    pending_chain_nodes INT DEFAULT 0,
    pending_stock_candidates INT DEFAULT 0,
    pending_followups INT DEFAULT 0,
    report_status VARCHAR(20) DEFAULT '',
    error_text TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(run_date, domain_id)
);
CREATE INDEX IF NOT EXISTS idx_governance_refresh_run_date ON governance_refresh_run(run_date, domain_id, status);

