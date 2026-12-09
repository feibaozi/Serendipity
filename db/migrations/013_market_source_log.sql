-- Market source refresh and diagnostic history.

CREATE TABLE IF NOT EXISTS market_source_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type VARCHAR(40) NOT NULL,
    status VARCHAR(20) NOT NULL,
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    active_source VARCHAR(80),
    active_source_tier VARCHAR(40),
    active_date DATE,
    active_quality VARCHAR(30),
    summary_json TEXT DEFAULT '{}',
    rows_json TEXT DEFAULT '[]',
    error_text TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_market_source_log_event ON market_source_log(event_type, generated_at);
