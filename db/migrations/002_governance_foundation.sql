CREATE TABLE IF NOT EXISTS theme_registry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_id VARCHAR(30) NOT NULL,
    theme_name VARCHAR(80) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'candidate',
    source VARCHAR(30) DEFAULT 'manual',
    first_seen_date DATE,
    last_seen_date DATE,
    linked_subchain_id VARCHAR(120),
    confidence REAL DEFAULT 0,
    approval_note TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(domain_id, theme_name)
);
CREATE INDEX IF NOT EXISTS idx_theme_registry_domain_status ON theme_registry(domain_id, status);

CREATE TABLE IF NOT EXISTS chain_candidate_node (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_id VARCHAR(30) NOT NULL,
    candidate_id VARCHAR(36) NOT NULL,
    target_scope VARCHAR(20) NOT NULL DEFAULT 'global',
    target_subchain_id VARCHAR(120),
    node_name VARCHAR(120) NOT NULL,
    parent_hint VARCHAR(120),
    reason TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    confidence REAL DEFAULT 0,
    source_payload TEXT,
    approval_note TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(candidate_id)
);
CREATE INDEX IF NOT EXISTS idx_chain_candidate_domain_status ON chain_candidate_node(domain_id, status);

CREATE TABLE IF NOT EXISTS stock_candidate_pool (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_id VARCHAR(30) NOT NULL,
    theme_name VARCHAR(80),
    stock_code VARCHAR(20),
    stock_name VARCHAR(50),
    chain_node_id VARCHAR(120),
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    reason TEXT,
    confidence REAL DEFAULT 0,
    source VARCHAR(30) DEFAULT 'manual',
    approval_note TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_stock_candidate_domain_status ON stock_candidate_pool(domain_id, status);

CREATE TABLE IF NOT EXISTS domain_change_report (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_id VARCHAR(30) NOT NULL,
    report_date DATE NOT NULL,
    report_type VARCHAR(20) NOT NULL DEFAULT 'mixed',
    summary_json TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(domain_id, report_date, report_type)
);
CREATE INDEX IF NOT EXISTS idx_domain_change_report_status ON domain_change_report(domain_id, status, report_date);

CREATE TABLE IF NOT EXISTS llm_task_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_type VARCHAR(50) NOT NULL,
    domain_id VARCHAR(30),
    payload_hash VARCHAR(80),
    model VARCHAR(80),
    key_slot VARCHAR(80),
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    latency_ms INT DEFAULT 0,
    error_text TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_llm_task_run_status ON llm_task_run(task_type, status, created_at);
CREATE INDEX IF NOT EXISTS idx_llm_task_run_payload_hash ON llm_task_run(payload_hash, status, created_at);

CREATE TABLE IF NOT EXISTS llm_runtime_state (
    scope VARCHAR(80) PRIMARY KEY,
    signature VARCHAR(120) NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS governance_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type VARCHAR(30) NOT NULL,
    entity_key VARCHAR(160) NOT NULL,
    domain_id VARCHAR(30),
    action VARCHAR(30) NOT NULL,
    before_json TEXT,
    after_json TEXT,
    note TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_governance_audit_domain ON governance_audit_log(domain_id, entity_type, created_at);
