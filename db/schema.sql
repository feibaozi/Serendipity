-- ============================================================
-- db/schema.sql  鈥?Serendipity 鏁版嵁搴撳叏閲忓畾涔?v2.0
-- 缁存姢: 涓?learning/05-涓汉鎶曠爺骞冲彴璁捐鏂规.md 搂9.1 鍚屾
-- ============================================================

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- ============================================================
-- L1: 鍩虹琛屾儏鏁版嵁
-- ============================================================

CREATE TABLE IF NOT EXISTS stock_daily (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL,
    stock_code VARCHAR(20) NOT NULL,
    stock_name VARCHAR(50),
    open REAL, high REAL, low REAL, close REAL, pre_close REAL,
    volume REAL, amount REAL, turnover_rate REAL, pct_change REAL,
    is_st BOOLEAN DEFAULT 0, is_suspended BOOLEAN DEFAULT 0,
    source VARCHAR(30),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, stock_code)
);
CREATE INDEX IF NOT EXISTS idx_stock_daily_date ON stock_daily(date);
CREATE INDEX IF NOT EXISTS idx_stock_daily_code ON stock_daily(stock_code);

CREATE TABLE IF NOT EXISTS stock_basic (
    stock_code VARCHAR(20) PRIMARY KEY,
    stock_name VARCHAR(80) NOT NULL,
    ts_code VARCHAR(20),
    exchange VARCHAR(20),
    list_status VARCHAR(10) DEFAULT 'L',
    source VARCHAR(50),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_stock_basic_name ON stock_basic(stock_name);
CREATE INDEX IF NOT EXISTS idx_stock_basic_ts_code ON stock_basic(ts_code);

CREATE TABLE IF NOT EXISTS market_snapshot (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE UNIQUE NOT NULL,
    total_volume REAL, total_volume_unit VARCHAR(40), total_limit_up INT, total_limit_down INT,
    limit_up_broken_rate REAL, north_net_flow REAL,
    shibor_overnight REAL, vix_level REAL,
    source VARCHAR(50), source_tier VARCHAR(40), quality_status VARCHAR(20), quality_flags TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS commodity_price (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL,
    commodity_name VARCHAR(50) NOT NULL,
    price REAL NOT NULL, unit VARCHAR(20), change_pct REAL,
    source VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, commodity_name)
);
CREATE INDEX IF NOT EXISTS idx_commodity_date ON commodity_price(date);

CREATE TABLE IF NOT EXISTS sector_daily (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL,
    sector_code VARCHAR(20) NOT NULL, sector_name VARCHAR(50) NOT NULL,
    sector_type VARCHAR(20), pct_change REAL, volume REAL, volume_ratio REAL,
    limit_up_count INT, leading_stock VARCHAR(20), leading_pct REAL,
    capital_net_flow REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, sector_code, sector_type)
);
CREATE INDEX IF NOT EXISTS idx_sector_date ON sector_daily(date);

CREATE TABLE IF NOT EXISTS financial_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_code VARCHAR(20) NOT NULL,
    stock_name VARCHAR(50),
    report_period VARCHAR(20) NOT NULL,
    publish_date DATE NOT NULL,
    revenue REAL DEFAULT 0,
    revenue_yoy REAL DEFAULT 0,
    net_profit REAL DEFAULT 0,
    net_profit_yoy REAL DEFAULT 0,
    gross_margin REAL DEFAULT 0,
    net_margin REAL DEFAULT 0,
    roe REAL DEFAULT 0,
    debt_ratio REAL DEFAULT 0,
    operating_cf REAL DEFAULT 0,
    goodwill_ratio REAL DEFAULT 0,
    pledge_ratio REAL DEFAULT 0,
    total_assets REAL DEFAULT 0,
    total_equity REAL DEFAULT 0,
    eps REAL DEFAULT 0,
    bps REAL DEFAULT 0,
    source VARCHAR(30),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(stock_code, report_period)
);
CREATE INDEX IF NOT EXISTS idx_financial_stock ON financial_data(stock_code);
CREATE INDEX IF NOT EXISTS idx_financial_publish ON financial_data(publish_date);

-- ============================================================
-- L2: 浜嬩欢涓庝俊鍙锋暟鎹?
-- ============================================================

CREATE TABLE IF NOT EXISTS anomaly_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TIMESTAMP NOT NULL,
    date DATE NOT NULL,
    event_type VARCHAR(30) NOT NULL,
    severity VARCHAR(10) DEFAULT 'P2',
    domain_id VARCHAR(30), theme_name VARCHAR(80), stock_code VARCHAR(20),
    description TEXT, raw_data JSON,
    is_reviewed BOOLEAN DEFAULT 0, is_merged BOOLEAN DEFAULT 0,
    merged_theme_id INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_anomaly_date ON anomaly_events(date);

CREATE TABLE IF NOT EXISTS lhb_detail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, stock_code VARCHAR(20) NOT NULL, stock_name VARCHAR(50),
    reason VARCHAR(100), buy_amount REAL, sell_amount REAL, net_amount REAL,
    buyer_structure VARCHAR(20),
    top_buyer_seats TEXT, top_seller_seats TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, stock_code)
);
CREATE INDEX IF NOT EXISTS idx_lhb_date ON lhb_detail(date);

CREATE TABLE IF NOT EXISTS institution_visit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, stock_code VARCHAR(20) NOT NULL, stock_name VARCHAR(50),
    visit_type VARCHAR(30), institution_count INT,
    top_institutions TEXT, key_questions TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, stock_code, visit_type)
);

CREATE TABLE IF NOT EXISTS research_report_alert (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, stock_code VARCHAR(20) NOT NULL, stock_name VARCHAR(50),
    report_title VARCHAR(200), organization VARCHAR(100),
    rating VARCHAR(20), rating_change VARCHAR(20), target_price REAL,
    key_logic_summary TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS news_flash (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    news_id VARCHAR(100) UNIQUE NOT NULL,
    title TEXT NOT NULL,
    content TEXT,
    ctime VARCHAR(30),
    date DATE NOT NULL,
    source VARCHAR(50),
    url TEXT,
    importance VARCHAR(20) DEFAULT 'normal',
    keywords_matched TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_news_flash_date ON news_flash(date);
CREATE INDEX IF NOT EXISTS idx_news_flash_importance ON news_flash(importance);

CREATE TABLE IF NOT EXISTS block_trade (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL,
    stock_code VARCHAR(20),
    stock_name VARCHAR(50),
    price REAL DEFAULT 0,
    volume REAL DEFAULT 0,
    premium_pct REAL DEFAULT 0,
    buyer_seat TEXT,
    seller_seat TEXT,
    source VARCHAR(30),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, stock_code, price, volume, buyer_seat, seller_seat)
);
CREATE INDEX IF NOT EXISTS idx_block_trade_date ON block_trade(date);
CREATE INDEX IF NOT EXISTS idx_block_trade_stock ON block_trade(stock_code);

-- ============================================================
-- L3: 璇勫垎涓庢帓鍚嶏紙鏍稿績浜у嚭锛屾案涔呬繚鐣欙級
-- ============================================================

CREATE TABLE IF NOT EXISTS theme_hot_score (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL,
    domain_id VARCHAR(30) NOT NULL,
    theme_name VARCHAR(80) NOT NULL,
    total_score REAL,
    score_limit_up REAL, score_capital REAL,
    score_catalyst REAL, score_continuity REAL,
    lifecycle_stage VARCHAR(20), consecutive_days INT,
    source_quality VARCHAR(80),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, theme_name, domain_id)
);
CREATE INDEX IF NOT EXISTS idx_theme_score_date ON theme_hot_score(date);

CREATE TABLE IF NOT EXISTS theme_pool_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TIMESTAMP NOT NULL, date DATE NOT NULL,
    theme_name VARCHAR(80) NOT NULL,
    action_type VARCHAR(30) NOT NULL,
    hot_score_at_action REAL, lifecycle_at_action VARCHAR(20), user_note TEXT,
    theme_return_30d REAL, theme_return_60d REAL, theme_return_90d REAL,
    decision_correct BOOLEAN,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS bottleneck_ranking (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, domain_id VARCHAR(30) NOT NULL,
    theme_name VARCHAR(80) NOT NULL,
    node_id VARCHAR(50) NOT NULL, node_name VARCHAR(100),
    total_score REAL, rank_position INT,
    score_breakdown TEXT NOT NULL,
    supply_gap_pct REAL, price_change_6m REAL, expansion_cycle_months INT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, node_id, domain_id)
);

CREATE TABLE IF NOT EXISTS stock_five_dim_score (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, domain_id VARCHAR(30) NOT NULL,
    stock_code VARCHAR(20) NOT NULL, stock_name VARCHAR(50),
    theme_name VARCHAR(80), chain_node_id VARCHAR(50),
    total_score REAL,
    score_purity REAL, score_financial REAL, score_capital REAL,
    score_technical REAL, score_risk REAL,
    purity_grade VARCHAR(5), publish_date_used DATE,
    market_data_status VARCHAR(20) DEFAULT 'unknown',
    market_data_date DATE,
    financial_data_status VARCHAR(20) DEFAULT 'unknown',
    financial_data_date DATE,
    score_quality_flags TEXT DEFAULT '[]',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, stock_code, domain_id)
);

CREATE TABLE IF NOT EXISTS stock_valuation (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, stock_code VARCHAR(20) NOT NULL,
    valuation_method VARCHAR(30),
    current_price REAL, fair_low REAL, fair_high REAL,
    current_zone VARCHAR(20),
    pe_ttm REAL, pe_percentile_5y REAL, peer_median_pe REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, stock_code, valuation_method)
);

-- ============================================================
-- L3b: 浜т笟閾惧厓鏁版嵁
-- ============================================================

CREATE TABLE IF NOT EXISTS industry_chains (
    chain_id VARCHAR(20) PRIMARY KEY,
    chain_name VARCHAR(100) NOT NULL, root_product VARCHAR(100),
    definition_json TEXT,
    updated_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chain_node_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, node_id VARCHAR(50) NOT NULL,
    metric_name VARCHAR(30), metric_value REAL, unit VARCHAR(20),
    source VARCHAR(50),
    UNIQUE(date, node_id, metric_name)
);

-- ============================================================
-- L4: 鍥介檯鏁版嵁
-- ============================================================

CREATE TABLE IF NOT EXISTS international_signal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TIMESTAMP NOT NULL, date DATE NOT NULL,
    signal_type VARCHAR(30), source_ticker VARCHAR(20), change_pct REAL,
    mapped_domains TEXT, mapped_themes TEXT,
    confidence REAL, severity VARCHAR(10), narrative TEXT,
    is_reviewed BOOLEAN DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS global_etf_flow (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, etf_ticker VARCHAR(20) NOT NULL,
    daily_net_flow REAL, weekly_net_flow REAL,
    price_change_pct REAL, sentiment_signal VARCHAR(20),
    UNIQUE(date, etf_ticker)
);

CREATE TABLE IF NOT EXISTS csp_capex_tracker (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, company VARCHAR(20) NOT NULL,
    metric_type VARCHAR(30), value_usd_billion REAL, yoy_change_pct REAL,
    source_url TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, company, metric_type)
);

CREATE TABLE IF NOT EXISTS global_peer_valuation (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL, a_stock_code VARCHAR(20) NOT NULL,
    peer_ticker VARCHAR(20) NOT NULL, peer_country VARCHAR(10),
    peer_pe REAL, peer_pb REAL, peer_peg REAL,
    peer_ev_ebitda REAL, peer_revenue_growth REAL,
    a_vs_peer_premium_pct REAL,
    UNIQUE(date, a_stock_code, peer_ticker)
);

CREATE TABLE IF NOT EXISTS global_ai_sentiment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL,
    google_trends_score REAL, news_sentiment_score REAL,
    vix_level REAL, composite_sentiment REAL,
    signal VARCHAR(20)
);

-- ============================================================
-- L5: 鐢ㄦ埛鏁版嵁涓庨厤缃?
-- ============================================================

CREATE TABLE IF NOT EXISTS user_watchlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_code VARCHAR(20) NOT NULL, stock_name VARCHAR(50),
    domain_id VARCHAR(30), theme_name VARCHAR(80), chain_node_id VARCHAR(50),
    purity_grade VARCHAR(5),
    added_date DATE, entry_price REAL,
    stop_loss_price REAL, target_price REAL, position_pct REAL,
    status VARCHAR(20) DEFAULT 'watching'
);

CREATE TABLE IF NOT EXISTS research_projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_date DATE NOT NULL,
    domain_id VARCHAR(30) NOT NULL, theme_name VARCHAR(80) NOT NULL,
    source VARCHAR(30), source_pool_conversation TEXT,
    status VARCHAR(20) DEFAULT 'active',
    bottleneck_count INT DEFAULT 0, stock_count INT DEFAULT 0,
    s_grade_count INT DEFAULT 0, data_freshness_pct REAL DEFAULT 100.0,
    subchain_id VARCHAR(120),
    project_chain_id VARCHAR(120),
    project_chain_status VARCHAR(20) DEFAULT 'pending',
    chain_focus_node_id VARCHAR(120),
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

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
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(domain_id, stock_code, theme_name, chain_node_id)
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
CREATE INDEX IF NOT EXISTS idx_followup_task_domain_status ON governance_followup_task(domain_id, status, task_type, updated_at);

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
CREATE INDEX IF NOT EXISTS idx_stock_quality_gate_run_date ON stock_quality_gate_run(run_date, status, updated_at);

-- ============================================================
-- L6: 鍥炴祴涓庢楠?-- ============================================================

CREATE TABLE IF NOT EXISTS backtest_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id VARCHAR(36) UNIQUE NOT NULL,
    run_timestamp TIMESTAMP NOT NULL,
    domain_id VARCHAR(30), user_profile VARCHAR(30),
    start_date DATE, end_date DATE,
    rebalance_freq VARCHAR(10), holding_period_days INT, score_threshold REAL,
    annual_return REAL, benchmark_return REAL, excess_return REAL,
    sharpe_ratio REAL, max_drawdown REAL, monthly_win_rate REAL,
    params_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS domain_graph_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_id VARCHAR(30) NOT NULL,
    version INT NOT NULL,
    graph_id VARCHAR(120) NOT NULL,
    manifest_path TEXT NOT NULL,
    source_chain_path TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(20) DEFAULT 'active',
    UNIQUE(domain_id, version)
);

CREATE TABLE IF NOT EXISTS domain_subchains (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_id VARCHAR(30) NOT NULL,
    version INT NOT NULL,
    subchain_id VARCHAR(120) NOT NULL,
    label VARCHAR(120) NOT NULL,
    node_count INT DEFAULT 0,
    edge_count INT DEFAULT 0,
    color_key VARCHAR(40),
    payload_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(domain_id, version, subchain_id)
);

CREATE TABLE IF NOT EXISTS project_chain_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_chain_id VARCHAR(120) UNIQUE NOT NULL,
    domain_id VARCHAR(30) NOT NULL,
    theme_name VARCHAR(80) NOT NULL,
    subchain_id VARCHAR(120),
    payload_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS project_chain_reconciliation_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id VARCHAR(36) UNIQUE NOT NULL,
    project_chain_id VARCHAR(120) NOT NULL,
    domain_id VARCHAR(30) NOT NULL,
    subchain_id VARCHAR(120),
    result_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS graph_supplement_suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    suggestion_id VARCHAR(36) UNIQUE NOT NULL,
    domain_id VARCHAR(30) NOT NULL,
    subchain_id VARCHAR(120),
    project_chain_id VARCHAR(120),
    confidence REAL,
    status VARCHAR(20) DEFAULT 'pending',
    payload_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS domain_config_quality (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    eval_date DATE NOT NULL, domain_id VARCHAR(30) NOT NULL,
    dcqs_total REAL,
    score_bottleneck_validity REAL, score_quantile_monotonicity REAL,
    score_data_coverage REAL, score_signal_stability REAL,
    recommendation TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(eval_date, domain_id)
);

-- ============================================================
-- L7: 浠诲姟璋冨害
-- ============================================================

CREATE TABLE IF NOT EXISTS task_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id VARCHAR(36) UNIQUE NOT NULL,
    task_type VARCHAR(50) NOT NULL,
    task_profile VARCHAR(20) NOT NULL,
    priority INT DEFAULT 5,
    status VARCHAR(20) DEFAULT 'pending',
    params JSON,
    worker_id VARCHAR(50),
    started_at TIMESTAMP, completed_at TIMESTAMP,
    progress_pct REAL DEFAULT 0, progress_message TEXT,
    error_message TEXT,
    max_retries INT DEFAULT 2, retry_count INT DEFAULT 0,
    retry_delay_seconds INT DEFAULT 30,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_by VARCHAR(50)
);
CREATE INDEX IF NOT EXISTS idx_task_status ON task_queue(status, priority);

-- ============================================================
-- 鏁版嵁搴撹縼绉昏褰?
-- ============================================================

CREATE TABLE IF NOT EXISTS migration_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_name VARCHAR(100) UNIQUE NOT NULL,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

