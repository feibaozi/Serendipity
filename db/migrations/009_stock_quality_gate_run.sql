CREATE TABLE IF NOT EXISTS stock_quality_gate_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'success',
    domain_count INT DEFAULT 0,
    repaired_count INT DEFAULT 0,
    skipped_count INT DEFAULT 0,
    error_count INT DEFAULT 0,
    summary_json TEXT,
    error_text TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_stock_quality_gate_run_date
ON stock_quality_gate_run(run_date, status, updated_at);
