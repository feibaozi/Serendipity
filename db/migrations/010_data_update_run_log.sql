CREATE TABLE IF NOT EXISTS data_update_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id VARCHAR(40) UNIQUE NOT NULL,
    run_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    failed_count INT DEFAULT 0,
    summary_json TEXT DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_data_update_run_date ON data_update_run(run_date, started_at);
CREATE INDEX IF NOT EXISTS idx_data_update_run_status ON data_update_run(status, updated_at);

CREATE TABLE IF NOT EXISTS data_update_step (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id VARCHAR(40) NOT NULL,
    step_name VARCHAR(80) NOT NULL,
    status VARCHAR(20) NOT NULL,
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    latest_date DATE,
    rows_written INT,
    source VARCHAR(80),
    quality_status VARCHAR(30),
    error_text TEXT DEFAULT '',
    result_json TEXT DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(run_id, step_name)
);
CREATE INDEX IF NOT EXISTS idx_data_update_step_run ON data_update_step(run_id, status);
