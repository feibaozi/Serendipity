-- Serendipity V2 Legacy & Sealed Compatibility Schema (schema_legacy_compat.sql)
-- Loaded only when SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1 or SERENDIPITY_INCLUDE_LEGACY_SCHEMA=1,
-- or explicitly requested by compatibility fixtures/tests. Never drops existing tables.

CREATE TABLE IF NOT EXISTS data_source_audit_run (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    overall_status TEXT NOT NULL,
    summary_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS data_source_audit_item (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    category TEXT NOT NULL,
    provider TEXT NOT NULL,
    endpoint TEXT,
    status TEXT NOT NULL,
    latest_date TEXT,
    row_count INTEGER,
    latency_ms REAL,
    connectivity_score REAL NOT NULL DEFAULT 0,
    freshness_score REAL NOT NULL DEFAULT 0,
    schema_score REAL NOT NULL DEFAULT 0,
    sample_quality_score REAL NOT NULL DEFAULT 0,
    latency_score REAL NOT NULL DEFAULT 0,
    quota_stability_score REAL NOT NULL DEFAULT 0,
    source_score REAL NOT NULL DEFAULT 0,
    error_type TEXT,
    error_message TEXT,
    sample_json TEXT NOT NULL DEFAULT '{}',
    recommendation TEXT NOT NULL DEFAULT 'manual_review',
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES data_source_audit_run(run_id)
);

CREATE INDEX IF NOT EXISTS idx_data_source_audit_item_run
    ON data_source_audit_item(run_id);

CREATE INDEX IF NOT EXISTS idx_data_source_audit_item_category_provider
    ON data_source_audit_item(category, provider);

CREATE TABLE IF NOT EXISTS raw_evidence_v2 (
    evidence_id TEXT PRIMARY KEY,
    evidence_type TEXT NOT NULL,
    source_provider TEXT NOT NULL,
    source_name TEXT,
    url TEXT,
    title TEXT,
    summary TEXT,
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    content_hash TEXT,
    related_domain_ids_json TEXT NOT NULL DEFAULT '[]',
    related_themes_json TEXT NOT NULL DEFAULT '[]',
    related_chain_nodes_json TEXT NOT NULL DEFAULT '[]',
    related_stocks_json TEXT NOT NULL DEFAULT '[]',
    llm_extract_json TEXT,
    reliability_score REAL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS score_evidence_link_v2 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    score_table TEXT NOT NULL,
    score_record_key TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    contribution_label TEXT,
    contribution_score REAL,
    universe_snapshot_id TEXT,
    scope_status TEXT NOT NULL DEFAULT 'scope_missing',
    created_at TEXT NOT NULL,
    FOREIGN KEY(evidence_id) REFERENCES raw_evidence_v2(evidence_id)
);

CREATE TABLE IF NOT EXISTS data_source_audit_job (
    job_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    status TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    run_id TEXT,
    output_dir TEXT,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT,
    FOREIGN KEY(run_id) REFERENCES data_source_audit_run(run_id)
);

CREATE INDEX IF NOT EXISTS idx_data_source_audit_job_requested_at
    ON data_source_audit_job(requested_at);

CREATE INDEX IF NOT EXISTS idx_data_source_audit_job_status
    ON data_source_audit_job(status);

CREATE INDEX IF NOT EXISTS idx_raw_evidence_content_hash
    ON raw_evidence_v2(content_hash);

CREATE INDEX IF NOT EXISTS idx_raw_evidence_type_provider
    ON raw_evidence_v2(evidence_type, source_provider);

-- Known data exceptions are separate from source facts.  A case records why
-- an object is unavailable and whether the exception affects the whole system.
CREATE TABLE IF NOT EXISTS data_exception_case_v2 (
    case_id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL UNIQUE,
    object_type TEXT NOT NULL,
    object_key TEXT NOT NULL,
    exception_type TEXT NOT NULL,
    availability_state TEXT NOT NULL,
    resolution_state TEXT NOT NULL,
    impact_scope TEXT NOT NULL DEFAULT 'limited',
    blocking INTEGER NOT NULL DEFAULT 0,
    retryable INTEGER NOT NULL DEFAULT 0,
    scope_json TEXT NOT NULL DEFAULT '{}',
    evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    source_run_id TEXT,
    llm_run_id TEXT,
    detected_at TEXT NOT NULL,
    last_checked_at TEXT NOT NULL,
    next_review_at TEXT,
    resolution_note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_data_exception_case_object
    ON data_exception_case_v2(object_type, object_key, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_data_exception_case_state
    ON data_exception_case_v2(resolution_state, blocking, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_data_exception_case_type
    ON data_exception_case_v2(exception_type, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_score_evidence_record
    ON score_evidence_link_v2(score_table, score_record_key);

CREATE INDEX IF NOT EXISTS idx_score_evidence_scope
    ON score_evidence_link_v2(score_table, universe_snapshot_id, scope_status, created_at DESC);

-- P0-B: one auditable edge between a source evidence item and a V2 object.
-- The relation is deliberately narrow: raw text remains in raw_evidence_v2.
CREATE TABLE IF NOT EXISTS evidence_relation_v2 (
    relation_id TEXT PRIMARY KEY,
    evidence_id TEXT NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN (
        'fact', 'domain', 'theme', 'chain_node', 'stock', 'market',
        'catalyst_event', 'score_factor', 'research_event'
    )),
    target_id TEXT NOT NULL,
    relation_type TEXT NOT NULL CHECK (relation_type IN (
        'mentions', 'supports', 'contradicts', 'affected', 'catalyst',
        'supply', 'demand', 'risk', 'company_exposure', 'derived_from'
    )),
    match_method TEXT NOT NULL CHECK (match_method IN ('rule', 'llm_proposal', 'human')),
    matched_terms_json TEXT NOT NULL DEFAULT '[]',
    confidence REAL NOT NULL DEFAULT 0 CHECK (confidence >= 0 AND confidence <= 1),
    review_status TEXT NOT NULL DEFAULT 'candidate' CHECK (
        review_status IN ('candidate', 'confirmed', 'rejected', 'superseded')
    ),
    valid_from TEXT,
    valid_to TEXT,
    task_run_id INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE (evidence_id, target_type, target_id, relation_type, valid_from, valid_to),
    FOREIGN KEY (evidence_id) REFERENCES raw_evidence_v2(evidence_id),
    FOREIGN KEY (task_run_id) REFERENCES llm_task_run_v2(task_run_id)
);

CREATE INDEX IF NOT EXISTS idx_evidence_relation_evidence_status
    ON evidence_relation_v2(evidence_id, review_status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_evidence_relation_target_status
    ON evidence_relation_v2(target_type, target_id, review_status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_evidence_relation_task_run
    ON evidence_relation_v2(task_run_id, created_at DESC);

-- A confirmed review records that a relation was reviewed. Formal consumers
-- additionally require a direct, target-specific textual basis.
CREATE TABLE IF NOT EXISTS evidence_relation_relevance_v2 (
    relation_id TEXT PRIMARY KEY,
    relevance_class TEXT NOT NULL CHECK (
        relevance_class IN ('direct', 'context', 'unmatched')
    ),
    rule_version TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    evidence_terms_json TEXT NOT NULL DEFAULT '[]',
    evaluated_at TEXT NOT NULL,
    FOREIGN KEY (relation_id) REFERENCES evidence_relation_v2(relation_id)
);

CREATE INDEX IF NOT EXISTS idx_evidence_relation_relevance_class
    ON evidence_relation_relevance_v2(relevance_class, evaluated_at DESC);

-- Immutable audit history. `evidence_relation_v2.review_status` is only the
-- current-state projection used by the interactive review queue.
CREATE TABLE IF NOT EXISTS evidence_relation_review_event_v2 (
    review_event_id TEXT PRIMARY KEY,
    relation_id TEXT NOT NULL,
    review_status TEXT NOT NULL CHECK (
        review_status IN ('candidate', 'confirmed', 'rejected', 'superseded')
    ),
    effective_at TEXT NOT NULL,
    reviewer_kind TEXT NOT NULL DEFAULT 'system' CHECK (
        reviewer_kind IN ('human', 'system')
    ),
    review_reason TEXT NOT NULL DEFAULT '',
    replacement_relation_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (relation_id) REFERENCES evidence_relation_v2(relation_id),
    FOREIGN KEY (replacement_relation_id) REFERENCES evidence_relation_v2(relation_id)
);

CREATE INDEX IF NOT EXISTS idx_evidence_relation_review_event_relation_time
    ON evidence_relation_review_event_v2(relation_id, effective_at DESC, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_evidence_relation_review_event_status_time
    ON evidence_relation_review_event_v2(review_status, effective_at DESC);

-- P6.1: structured text interpretation snapshots.
-- This is an auditable explanation layer only; it never stores a final score,
-- trading action, or replaces the source evidence/relation records.
CREATE TABLE IF NOT EXISTS text_interpretation_snapshot_v2 (
    snapshot_id TEXT PRIMARY KEY,
    relation_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    as_of TEXT,
    event_date TEXT,
    feature_json TEXT NOT NULL DEFAULT '{}',
    confidence REAL NOT NULL DEFAULT 0 CHECK (confidence >= 0 AND confidence <= 1),
    uncertainty REAL NOT NULL DEFAULT 1 CHECK (uncertainty >= 0 AND uncertainty <= 1),
    direction TEXT NOT NULL DEFAULT 'uncertain',
    transmission_stage TEXT NOT NULL DEFAULT 'unknown',
    evidence_quality TEXT NOT NULL DEFAULT 'unknown',
    review_status TEXT NOT NULL DEFAULT 'unreviewed' CHECK (
        review_status IN ('unreviewed', 'accepted', 'rejected')
    ),
    prompt_version TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    output_hash TEXT,
    schema_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('generated', 'failed')),
    source_evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    task_run_id INTEGER,
    error_text TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (relation_id, prompt_version, input_hash),
    FOREIGN KEY (relation_id) REFERENCES evidence_relation_v2(relation_id),
    FOREIGN KEY (evidence_id) REFERENCES raw_evidence_v2(evidence_id),
    FOREIGN KEY (task_run_id) REFERENCES llm_task_run_v2(task_run_id)
);

CREATE INDEX IF NOT EXISTS idx_text_interpretation_relation
    ON text_interpretation_snapshot_v2(relation_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_text_interpretation_target
    ON text_interpretation_snapshot_v2(target_type, target_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_text_interpretation_status
    ON text_interpretation_snapshot_v2(status, created_at DESC);

-- One-time LLM-generated knowledge summary proposal for a confirmed relation.
-- The structured proposal is cached here; Markdown remains a Vault concern.
CREATE TABLE IF NOT EXISTS knowledge_summary_proposal_v2 (
    proposal_id TEXT PRIMARY KEY,
    relation_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    as_of TEXT NOT NULL,
    proposal_json TEXT NOT NULL DEFAULT '{}',
    input_hash TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('generated', 'failed')),
    task_run_id INTEGER,
    error_text TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (relation_id, as_of, input_hash)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_summary_proposal_relation
    ON knowledge_summary_proposal_v2(relation_id, as_of, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_knowledge_summary_proposal_status
    ON knowledge_summary_proposal_v2(status, updated_at DESC);

-- P7.4: manual quality decisions for historical text-factor samples.
-- This is a report-level audit record; it never changes interpretation snapshots
-- and never authorizes formal scores, signals, briefs, or backtests.
CREATE TABLE IF NOT EXISTS text_factor_quality_review_v1 (
    review_id TEXT PRIMARY KEY,
    relation_id TEXT NOT NULL,
    report_hash TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('accepted', 'rejected')),
    reviewer TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    report_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (relation_id, report_hash),
    FOREIGN KEY (relation_id) REFERENCES evidence_relation_v2(relation_id)
);

CREATE INDEX IF NOT EXISTS idx_text_factor_quality_review_relation
    ON text_factor_quality_review_v1(relation_id, updated_at DESC);

-- Structured workflow metadata for Obsidian knowledge change sets.
-- This table never stores Markdown content or replaces database facts.
CREATE TABLE IF NOT EXISTS knowledge_change_set_v2 (
    change_set_id TEXT PRIMARY KEY,
    relation_id TEXT NOT NULL,
    evidence_id TEXT,
    vault_path TEXT NOT NULL,
    as_of TEXT,
    status TEXT NOT NULL CHECK (status IN (
        'previewed', 'accepted', 'rejected', 'conflicted', 'expired'
    )),
    base_fingerprint TEXT NOT NULL,
    operation_count INTEGER NOT NULL DEFAULT 0,
    manifest_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_knowledge_change_set_status
    ON knowledge_change_set_v2(status, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_knowledge_change_set_relation
    ON knowledge_change_set_v2(relation_id, updated_at DESC);

-- Explicit scope for one relation or one user-reviewed relation batch.
-- The parent change-set remains the only Vault write boundary; this table
-- stores IDs only and never stores Markdown or source text.
CREATE TABLE IF NOT EXISTS knowledge_change_scope_v2 (
    change_set_id TEXT PRIMARY KEY,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('relation', 'relation_batch')),
    relation_ids_json TEXT NOT NULL DEFAULT '[]',
    evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    FOREIGN KEY(change_set_id) REFERENCES knowledge_change_set_v2(change_set_id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS knowledge_change_operation_v2 (
    change_set_id TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    operation_type TEXT NOT NULL,
    action TEXT NOT NULL,
    path TEXT NOT NULL,
    base_sha256 TEXT,
    proposed_sha256 TEXT,
    decision TEXT NOT NULL DEFAULT 'pending' CHECK (decision IN (
        'pending', 'accepted', 'rejected', 'unchanged', 'conflicted'
    )),
    PRIMARY KEY (change_set_id, operation_id),
    FOREIGN KEY(change_set_id) REFERENCES knowledge_change_set_v2(change_set_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_knowledge_change_operation_path
    ON knowledge_change_operation_v2(path, change_set_id);

-- Snapshot metadata for controlled rollback. Snapshot Markdown stays in Vault;
-- the database only records its path and hashes.
CREATE TABLE IF NOT EXISTS knowledge_change_snapshot_v2 (
    change_set_id TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    snapshot_path TEXT,
    original_exists INTEGER NOT NULL DEFAULT 0,
    original_sha256 TEXT,
    accepted_sha256 TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (change_set_id, operation_id),
    FOREIGN KEY(change_set_id, operation_id)
        REFERENCES knowledge_change_operation_v2(change_set_id, operation_id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS knowledge_change_rollback_v2 (
    rollback_id TEXT PRIMARY KEY,
    change_set_id TEXT NOT NULL UNIQUE,
    vault_path TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'requested', 'rolled_back', 'rollback_conflicted', 'rollback_failed'
    )),
    manifest_path TEXT,
    error_text TEXT NOT NULL DEFAULT '',
    requested_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY(change_set_id) REFERENCES knowledge_change_set_v2(change_set_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_knowledge_change_rollback_status
    ON knowledge_change_rollback_v2(status, requested_at DESC);

-- User research synthesis proposals are reproducible knowledge drafts. They
-- retain structured LLM output and provenance only; source text and Markdown
-- remain in their existing authoritative stores.
CREATE TABLE IF NOT EXISTS research_synthesis_proposal_v2 (
    proposal_id TEXT PRIMARY KEY,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    question TEXT NOT NULL,
    as_of TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    proposal_json TEXT NOT NULL DEFAULT '{}',
    prompt_version TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ready', 'accepted', 'rejected', 'failed', 'empty')),
    task_run_id INTEGER,
    error_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    accepted_at TEXT,
    UNIQUE(target_type, target_id, question, as_of, input_hash)
);

CREATE INDEX IF NOT EXISTS idx_research_synthesis_proposal_target
    ON research_synthesis_proposal_v2(target_type, target_id, as_of DESC, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_research_synthesis_proposal_status
    ON research_synthesis_proposal_v2(status, updated_at DESC);

CREATE TABLE IF NOT EXISTS stock_daily_v2 (
    trade_date TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    pre_close REAL,
    pct_change REAL,
    volume REAL,
    amount REAL,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    baseline_id TEXT,
    source_probe_job_id TEXT,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    PRIMARY KEY (trade_date, stock_code, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_daily_code_date
    ON stock_daily_v2(stock_code, trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_stock_daily_source_date
    ON stock_daily_v2(source_id, trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_stock_daily_baseline_date
    ON stock_daily_v2(baseline_id, trade_date DESC);

-- Observed daily limit events from an authoritative event source.  This table
-- does not claim to be a complete board/ST rule table; coverage is recorded
-- separately so a zero-event day is distinguishable from an unfetched day.
CREATE TABLE IF NOT EXISTS stock_limit_event_v2 (
    trade_date TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    limit_type TEXT NOT NULL,
    close REAL,
    pct_change REAL,
    first_time TEXT,
    last_time TEXT,
    open_times INTEGER,
    up_stat TEXT,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'limit_event_v1',
    quality_status TEXT NOT NULL DEFAULT 'observed',
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, stock_code, limit_type, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_limit_event_date
    ON stock_limit_event_v2(trade_date, limit_type, source_id);

CREATE TABLE IF NOT EXISTS stock_limit_fact_coverage_v2 (
    trade_date TEXT NOT NULL,
    source_id TEXT NOT NULL,
    fetch_status TEXT NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    error_message TEXT,
    PRIMARY KEY (trade_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_limit_fact_coverage_status
    ON stock_limit_fact_coverage_v2(source_id, trade_date, fetch_status);

-- Daily capital-flow facts. Amount and volume keep the provider-native unit
-- until a source-specific conversion rule has been independently verified.
CREATE TABLE IF NOT EXISTS stock_moneyflow_daily_v2 (
    trade_date TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    buy_sm_vol REAL,
    buy_sm_amount REAL,
    buy_md_vol REAL,
    buy_md_amount REAL,
    buy_lg_vol REAL,
    buy_lg_amount REAL,
    buy_elg_vol REAL,
    buy_elg_amount REAL,
    net_mf_vol REAL,
    net_mf_amount REAL,
    amount_unit TEXT NOT NULL DEFAULT 'source_native',
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'moneyflow_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, stock_code, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_moneyflow_code_date
    ON stock_moneyflow_daily_v2(stock_code, trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_stock_moneyflow_source_date
    ON stock_moneyflow_daily_v2(source_id, trade_date DESC);

CREATE TABLE IF NOT EXISTS market_moneyflow_daily_v2 (
    trade_date TEXT NOT NULL,
    ggt_ss REAL,
    ggt_sz REAL,
    hgt REAL,
    sgt REAL,
    north_money REAL,
    south_money REAL,
    value_unit TEXT NOT NULL DEFAULT 'source_native',
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'moneyflow_hsgt_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_market_moneyflow_date
    ON market_moneyflow_daily_v2(trade_date DESC, source_id);

-- A-share open dates on which Stock Connect northbound/southbound sessions
-- were actually available.  This is separate from the A-share trade calendar:
-- an A-share trading day can legitimately have no moneyflow_hsgt row when the
-- Hong Kong market is closed or Stock Connect is suspended.
CREATE TABLE IF NOT EXISTS stock_connect_calendar_v2 (
    trade_date TEXT PRIMARY KEY,
    cn_a_share_open INTEGER NOT NULL DEFAULT 1,
    hk_market_open INTEGER NOT NULL DEFAULT 1,
    northbound_open INTEGER NOT NULL DEFAULT 1,
    southbound_open INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL,
    closure_reason TEXT,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'stock_connect_calendar_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_stock_connect_calendar_status
    ON stock_connect_calendar_v2(trade_date, status, source_id);

CREATE TABLE IF NOT EXISTS capital_event_v2 (
    trade_date TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    close REAL,
    pct_change REAL,
    turnover_rate REAL,
    amount REAL,
    l_sell REAL,
    l_buy REAL,
    l_amount REAL,
    net_amount REAL,
    net_rate REAL,
    amount_rate REAL,
    float_values REAL,
    reason TEXT,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'top_list_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, stock_code, source_id, reason)
);

CREATE INDEX IF NOT EXISTS idx_capital_event_date
    ON capital_event_v2(trade_date DESC, net_amount DESC);

CREATE INDEX IF NOT EXISTS idx_capital_event_stock_date
    ON capital_event_v2(stock_code, trade_date DESC);

-- Per-date, per-source coverage for capital-flow facts. A missing row in a
-- fact table alone cannot distinguish an empty result from a failed fetch.
CREATE TABLE IF NOT EXISTS capital_flow_fact_coverage_v2 (
    trade_date TEXT NOT NULL,
    source_id TEXT NOT NULL,
    fetch_status TEXT NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    error_message TEXT,
    PRIMARY KEY (trade_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_capital_flow_fact_coverage_status
    ON capital_flow_fact_coverage_v2(source_id, trade_date, fetch_status);

-- Corporate-action evidence for future adjusted-price and dividend-aware
-- valuation. These facts never mutate raw stock_daily_v2 prices.
CREATE TABLE IF NOT EXISTS stock_adjustment_factor_daily_v2 (
    trade_date TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    adj_factor REAL,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'adj_factor_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, stock_code, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_adj_factor_code_date
    ON stock_adjustment_factor_daily_v2(stock_code, trade_date DESC, source_id);

CREATE TABLE IF NOT EXISTS stock_corporate_action_v2 (
    action_id TEXT PRIMARY KEY,
    stock_code TEXT NOT NULL,
    end_date TEXT,
    ann_date TEXT,
    ex_date TEXT,
    pay_date TEXT,
    div_proc TEXT,
    stk_div REAL,
    stk_bo_rate REAL,
    stk_co_rate REAL,
    cash_div REAL,
    cash_div_tax REAL,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'dividend_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (stock_code, end_date, ann_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_corporate_action_ann_date
    ON stock_corporate_action_v2(ann_date DESC, stock_code);

CREATE TABLE IF NOT EXISTS corporate_action_fact_coverage_v2 (
    trade_date TEXT NOT NULL,
    fact_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    fetch_status TEXT NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    error_message TEXT,
    PRIMARY KEY (trade_date, fact_type, source_id)
);

CREATE INDEX IF NOT EXISTS idx_corporate_action_coverage_status
    ON corporate_action_fact_coverage_v2(fact_type, source_id, trade_date, fetch_status);

-- Daily valuation and liquidity facts. Share and market-value units remain
-- provider-native until a downstream display rule explicitly converts them.
CREATE TABLE IF NOT EXISTS stock_valuation_daily_v2 (
    trade_date TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    close REAL,
    turnover_rate REAL,
    turnover_rate_f REAL,
    volume_ratio REAL,
    pe REAL,
    pe_ttm REAL,
    pb REAL,
    ps REAL,
    ps_ttm REAL,
    dv_ratio REAL,
    dv_ttm REAL,
    total_share REAL,
    float_share REAL,
    free_share REAL,
    total_mv REAL,
    circ_mv REAL,
    value_unit TEXT NOT NULL DEFAULT 'source_native',
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'daily_basic_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, stock_code, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_valuation_code_date
    ON stock_valuation_daily_v2(stock_code, trade_date DESC, source_id);

CREATE INDEX IF NOT EXISTS idx_stock_valuation_date
    ON stock_valuation_daily_v2(trade_date DESC, source_id);

CREATE TABLE IF NOT EXISTS stock_valuation_fact_coverage_v2 (
    trade_date TEXT NOT NULL,
    source_id TEXT NOT NULL,
    fetch_status TEXT NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    error_message TEXT,
    PRIMARY KEY (trade_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_valuation_coverage_status
    ON stock_valuation_fact_coverage_v2(source_id, trade_date, fetch_status);

-- Independent benchmark/index daily facts. Benchmark observations are kept
-- separate from stock facts so a benchmark refresh cannot overwrite the
-- execution layer or hide source-level coverage gaps.
CREATE TABLE IF NOT EXISTS benchmark_daily_v2 (
    benchmark_code TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    pre_close REAL,
    pct_change REAL,
    volume REAL,
    amount REAL,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    PRIMARY KEY (benchmark_code, trade_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_benchmark_daily_code_date
    ON benchmark_daily_v2(benchmark_code, trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_benchmark_daily_source_date
    ON benchmark_daily_v2(source_id, trade_date DESC);

CREATE TABLE IF NOT EXISTS historical_data_job_v2 (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    symbols_json TEXT NOT NULL DEFAULT '[]',
    start_date TEXT,
    end_date TEXT,
    per_stock_limit INTEGER NOT NULL DEFAULT 500,
    batch_size INTEGER NOT NULL DEFAULT 20,
    max_retries INTEGER NOT NULL DEFAULT 1,
    total_count INTEGER NOT NULL DEFAULT 0,
    processed_count INTEGER NOT NULL DEFAULT 0,
    success_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    rows_written INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL DEFAULT '{}',
    universe_snapshot_id TEXT,
    job_context_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_historical_data_job_universe_scope
    ON historical_data_job_v2(universe_snapshot_id, requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_historical_data_job_requested_at
    ON historical_data_job_v2(requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_historical_data_job_status
    ON historical_data_job_v2(status);

-- Date-batched price backfills are separate from the legacy per-stock job so
-- progress and source failures remain auditable at the trading-date level.
CREATE TABLE IF NOT EXISTS backtest_daily_bulk_job_v2 (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    universe_snapshot_id TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    status TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    trade_dates_json TEXT NOT NULL DEFAULT '[]',
    total_count INTEGER NOT NULL DEFAULT 0,
    processed_count INTEGER NOT NULL DEFAULT 0,
    success_count INTEGER NOT NULL DEFAULT 0,
    partial_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    rows_written INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_backtest_daily_bulk_job_snapshot_time
    ON backtest_daily_bulk_job_v2(universe_snapshot_id, requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_backtest_daily_bulk_job_status
    ON backtest_daily_bulk_job_v2(status, requested_at DESC);

CREATE TABLE IF NOT EXISTS coverage_gap_job_v2 (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL DEFAULT 'coverage_gap_refill',
    table_key TEXT NOT NULL,
    market TEXT NOT NULL DEFAULT 'CN_A_SHARE',
    status TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    scope_json TEXT NOT NULL DEFAULT '{}',
    missing_dates_json TEXT NOT NULL DEFAULT '[]',
    total_count INTEGER NOT NULL DEFAULT 0,
    processed_count INTEGER NOT NULL DEFAULT 0,
    success_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    rows_written INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_coverage_gap_job_requested_at
    ON coverage_gap_job_v2(requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_coverage_gap_job_status
    ON coverage_gap_job_v2(status);

CREATE INDEX IF NOT EXISTS idx_coverage_gap_job_table
    ON coverage_gap_job_v2(table_key, requested_at DESC);


CREATE TABLE IF NOT EXISTS stock_basic_v2 (
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    ts_code TEXT,
    area TEXT,
    industry TEXT,
    market TEXT,
    exchange TEXT,
    list_status TEXT,
    list_date TEXT,
    delist_date TEXT,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    baseline_id TEXT,
    source_probe_job_id TEXT,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    PRIMARY KEY (stock_code, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_basic_code
    ON stock_basic_v2(stock_code);

CREATE INDEX IF NOT EXISTS idx_stock_basic_industry
    ON stock_basic_v2(industry, market);

CREATE INDEX IF NOT EXISTS idx_stock_basic_fetched_at
    ON stock_basic_v2(fetched_at DESC);

CREATE TABLE IF NOT EXISTS stock_financial_v2 (
    report_period TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    ts_code TEXT,
    announce_date TEXT,
    roe REAL,
    grossprofit_margin REAL,
    netprofit_margin REAL,
    debt_to_assets REAL,
    revenue_yoy REAL,
    netprofit_yoy REAL,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    baseline_id TEXT,
    source_probe_job_id TEXT,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (stock_code, report_period, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_financial_code_period
    ON stock_financial_v2(stock_code, report_period DESC);

CREATE INDEX IF NOT EXISTS idx_stock_financial_source_period
    ON stock_financial_v2(source_id, report_period DESC);

CREATE TABLE IF NOT EXISTS financial_period_calendar_v2 (
    report_period TEXT NOT NULL,
    period_type TEXT NOT NULL,
    expected_due_date TEXT NOT NULL,
    is_required INTEGER NOT NULL DEFAULT 1,
    rule_version TEXT NOT NULL DEFAULT 'v1',
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (report_period, period_type, source_id)
);

CREATE INDEX IF NOT EXISTS idx_financial_period_calendar_due
    ON financial_period_calendar_v2(expected_due_date, report_period);

CREATE INDEX IF NOT EXISTS idx_financial_period_calendar_period
    ON financial_period_calendar_v2(report_period DESC);

CREATE TABLE IF NOT EXISTS sector_daily_v2 (
    trade_date TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    sector_name TEXT NOT NULL,
    pct_change REAL,
    amount REAL,
    volume REAL,
    turnover REAL,
    total_market_value REAL,
    up_count INTEGER,
    down_count INTEGER,
    stock_count INTEGER,
    leader_stock_code TEXT,
    leader_stock_name TEXT,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    baseline_id TEXT,
    source_probe_job_id TEXT,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, sector_code, source_id)
);

CREATE INDEX IF NOT EXISTS idx_sector_daily_date_code
    ON sector_daily_v2(trade_date DESC, sector_code);

CREATE INDEX IF NOT EXISTS idx_sector_daily_source_date
    ON sector_daily_v2(source_id, trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_sector_daily_baseline_date
    ON sector_daily_v2(baseline_id, trade_date DESC);

-- Canonical system-sector read model.  It is derived only from dated
-- membership facts and stock daily facts; source sector rows remain untouched.
CREATE TABLE IF NOT EXISTS sector_daily_canonical_v2 (
    trade_date TEXT NOT NULL,
    sector_id TEXT NOT NULL,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    sector_name TEXT NOT NULL,
    pct_change REAL,
    amount REAL,
    volume REAL,
    turnover REAL,
    total_market_value REAL,
    up_count INTEGER,
    down_count INTEGER,
    stock_count INTEGER NOT NULL DEFAULT 0,
    observed_stock_count INTEGER NOT NULL DEFAULT 0,
    missing_stock_count INTEGER NOT NULL DEFAULT 0,
    leader_stock_code TEXT,
    leader_stock_name TEXT,
    member_source_id TEXT NOT NULL,
    membership_as_of_date TEXT NOT NULL,
    stock_daily_source_id TEXT NOT NULL,
    calculation_method TEXT NOT NULL,
    coverage_pct REAL NOT NULL DEFAULT 0,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    data_version TEXT NOT NULL DEFAULT 'v1',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    calculated_at TEXT NOT NULL,
    PRIMARY KEY (trade_date, sector_code)
);

CREATE INDEX IF NOT EXISTS idx_sector_daily_canonical_date_code
    ON sector_daily_canonical_v2(trade_date DESC, sector_code);

CREATE INDEX IF NOT EXISTS idx_sector_daily_canonical_source_date
    ON sector_daily_canonical_v2(member_source_id, trade_date DESC);

-- Unified business read model: a canonical row takes precedence for the same
-- sector/date; otherwise the best available raw source row is retained.
CREATE VIEW IF NOT EXISTS sector_daily_system_v2 AS
SELECT
    c.trade_date, c.sector_code, c.sector_name, c.pct_change, c.amount,
    c.volume, c.turnover, c.total_market_value, c.up_count, c.down_count,
    c.stock_count, c.leader_stock_code, c.leader_stock_name,
    'derived/sector_daily_canonical_v1' AS source_id,
    c.calculated_at AS fetched_at, NULL AS baseline_id,
    NULL AS source_probe_job_id, c.data_version, c.quality_status,
    NULL AS raw_hash, c.evidence_json AS raw_json,
    'canonical' AS record_layer
FROM sector_daily_canonical_v2 c
UNION ALL
SELECT
    d.trade_date, d.sector_code, d.sector_name, d.pct_change, d.amount,
    d.volume, d.turnover, d.total_market_value, d.up_count, d.down_count,
    d.stock_count, d.leader_stock_code, d.leader_stock_name,
    d.source_id, d.fetched_at, d.baseline_id, d.source_probe_job_id,
    d.data_version, d.quality_status, d.raw_hash, d.raw_json,
    'raw' AS record_layer
FROM sector_daily_v2 d
WHERE NOT EXISTS (
    SELECT 1 FROM sector_daily_canonical_v2 c
    WHERE c.trade_date=d.trade_date AND c.sector_code=d.sector_code
);



CREATE TABLE IF NOT EXISTS market_breadth_daily_v2 (
    trade_date TEXT NOT NULL,
    amount REAL,
    amount_unit TEXT NOT NULL DEFAULT 'source_native',
    up_count INTEGER,
    down_count INTEGER,
    limit_up_count INTEGER,
    limit_down_count INTEGER,
    broken_board_count INTEGER,
    total_stock_count INTEGER,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    baseline_id TEXT,
    source_probe_job_id TEXT,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    derivation_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_market_breadth_date
    ON market_breadth_daily_v2(trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_market_breadth_source_date
    ON market_breadth_daily_v2(source_id, trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_market_breadth_baseline_date
    ON market_breadth_daily_v2(baseline_id, trade_date DESC);

CREATE TABLE IF NOT EXISTS news_object_match_v2 (
    news_id TEXT NOT NULL,
    target_type TEXT NOT NULL CHECK(target_type IN ('domain','theme','chain_node','stock','market')),
    target_id TEXT NOT NULL CHECK(length(trim(target_id)) > 0),
    processing_status TEXT NOT NULL CHECK(processing_status IN ('pending','running','succeeded','failed')),
    match_result TEXT CHECK(match_result IN ('direct','indirect','background','no_relation','insufficient_text')),
    relation_id TEXT,
    input_hash TEXT NOT NULL,
    text_level TEXT NOT NULL CHECK(text_level IN ('title','summary','full_text')),
    decided_at TEXT,
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 1 CHECK(attempt_count > 0),
    last_error TEXT,
    task_id TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(news_id, target_type, target_id),
    FOREIGN KEY(relation_id) REFERENCES evidence_relation_v2(relation_id),
    CHECK((processing_status='succeeded' AND match_result IS NOT NULL AND decided_at IS NOT NULL)
       OR (processing_status<>'succeeded' AND match_result IS NULL AND decided_at IS NULL)),
    CHECK(match_result NOT IN ('no_relation','insufficient_text') OR relation_id IS NULL),
    CHECK(match_result NOT IN ('direct','indirect','background') OR relation_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_news_object_match_status
    ON news_object_match_v2(processing_status, news_id);

CREATE INDEX IF NOT EXISTS idx_news_object_match_relation
    ON news_object_match_v2(relation_id) WHERE relation_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS news_match_scope_v2 (
    news_id TEXT NOT NULL,
    scope_id TEXT NOT NULL CHECK(length(trim(scope_id)) > 0),
    catalog_fingerprint TEXT NOT NULL,
    covered_target_ids_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(covered_target_ids_json)),
    screening_status TEXT NOT NULL CHECK(screening_status IN ('pending','running','completed','failed')),
    screening_method TEXT NOT NULL,
    screening_version TEXT NOT NULL,
    completed_at TEXT,
    task_id TEXT,
    PRIMARY KEY(news_id, scope_id),
    CHECK((screening_status='completed' AND completed_at IS NOT NULL)
       OR (screening_status<>'completed' AND completed_at IS NULL))
);

CREATE TABLE IF NOT EXISTS universe_market_metric_daily_v2 (
    metric_snapshot_id TEXT PRIMARY KEY,
    universe_snapshot_id TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    metric_version TEXT NOT NULL DEFAULT 'universe_market_metrics_v1',
    scope_status TEXT NOT NULL DEFAULT 'resolved',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    member_count INTEGER NOT NULL DEFAULT 0,
    observed_count INTEGER NOT NULL DEFAULT 0,
    missing_count INTEGER NOT NULL DEFAULT 0,
    coverage_pct REAL,
    up_count INTEGER,
    down_count INTEGER,
    flat_count INTEGER,
    limit_up_proxy_count INTEGER,
    limit_down_proxy_count INTEGER,
    total_amount REAL,
    avg_pct_change REAL,
    median_pct_change REAL,
    source_quality_json TEXT NOT NULL DEFAULT '{}',
    features_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (universe_snapshot_id, as_of_date, metric_version),
    FOREIGN KEY(universe_snapshot_id) REFERENCES market_universe_snapshot_v2(snapshot_id)
);

CREATE INDEX IF NOT EXISTS idx_universe_market_metric_scope_date
    ON universe_market_metric_daily_v2(universe_snapshot_id, as_of_date DESC, metric_version);

CREATE INDEX IF NOT EXISTS idx_universe_market_metric_date_quality
    ON universe_market_metric_daily_v2(as_of_date DESC, quality_status);

CREATE TABLE IF NOT EXISTS trade_calendar_v2 (
    trade_date TEXT NOT NULL,
    market TEXT NOT NULL DEFAULT 'CN_A_SHARE',
    is_open INTEGER NOT NULL,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, market, source_id)
);

CREATE INDEX IF NOT EXISTS idx_trade_calendar_market_date
    ON trade_calendar_v2(market, trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_trade_calendar_source_date
    ON trade_calendar_v2(source_id, trade_date DESC);

-- Market universe U0: canonical stock master and time-scoped universe snapshots.
CREATE TABLE IF NOT EXISTS stock_master_v2 (
    entity_id TEXT PRIMARY KEY,
    stock_code TEXT NOT NULL UNIQUE,
    ts_code TEXT,
    canonical_name TEXT NOT NULL,
    name_aliases_json TEXT NOT NULL DEFAULT '[]',
    exchange TEXT,
    market TEXT NOT NULL DEFAULT 'A_SHARE',
    board TEXT,
    industry_code TEXT,
    list_status TEXT,
    list_date TEXT,
    delist_date TEXT,
    is_st INTEGER NOT NULL DEFAULT 0,
    data_version TEXT NOT NULL,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_run_id TEXT,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    updated_at TEXT NOT NULL
);

-- Market universe point-in-time master state history.
CREATE TABLE IF NOT EXISTS stock_master_history_v2 (
    stock_code TEXT NOT NULL,
    entity_id TEXT,
    as_of_date TEXT NOT NULL,
    canonical_name TEXT,
    list_status TEXT,
    is_st INTEGER,
    is_suspended INTEGER,
    list_date TEXT,
    delist_date TEXT,
    source_id TEXT NOT NULL,
    source_run_id TEXT,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (stock_code, as_of_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_master_history_code_date
    ON stock_master_history_v2(stock_code, as_of_date DESC);

CREATE INDEX IF NOT EXISTS idx_stock_master_history_date_quality
    ON stock_master_history_v2(as_of_date, quality_status);

CREATE INDEX IF NOT EXISTS idx_stock_master_history_source_date
    ON stock_master_history_v2(source_id, as_of_date DESC);

-- Reviewed security-code continuity. This maps a historical trading code to
-- the canonical listed entity without rewriting source facts.
CREATE TABLE IF NOT EXISTS stock_code_change_v2 (
    old_stock_code TEXT NOT NULL,
    new_stock_code TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_url TEXT NOT NULL,
    data_version TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    PRIMARY KEY (old_stock_code, new_stock_code, effective_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_stock_code_change_new_date
    ON stock_code_change_v2(new_stock_code, effective_date);

CREATE INDEX IF NOT EXISTS idx_stock_code_change_entity_date
    ON stock_code_change_v2(entity_id, effective_date);

CREATE INDEX IF NOT EXISTS idx_stock_master_name
    ON stock_master_v2(canonical_name);

CREATE INDEX IF NOT EXISTS idx_stock_master_status
    ON stock_master_v2(market, list_status, is_st);

CREATE INDEX IF NOT EXISTS idx_stock_master_updated_at
    ON stock_master_v2(updated_at DESC);

CREATE TABLE IF NOT EXISTS market_universe_rule_v2 (
    rule_id TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    rule_name TEXT NOT NULL,
    rule_type TEXT NOT NULL,
    market TEXT NOT NULL,
    definition_json TEXT NOT NULL,
    source_policy_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (rule_id, rule_version)
);

CREATE TABLE IF NOT EXISTS market_universe_snapshot_v2 (
    snapshot_id TEXT PRIMARY KEY,
    rule_id TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    market TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    built_at TEXT NOT NULL,
    source_run_id TEXT,
    status TEXT NOT NULL DEFAULT 'completed',
    member_count INTEGER NOT NULL DEFAULT 0,
    excluded_count INTEGER NOT NULL DEFAULT 0,
    insufficient_data_count INTEGER NOT NULL DEFAULT 0,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    state_quality_status TEXT NOT NULL DEFAULT 'unverified',
    state_observed_count INTEGER NOT NULL DEFAULT 0,
    state_missing_count INTEGER NOT NULL DEFAULT 0,
    state_degraded_count INTEGER NOT NULL DEFAULT 0,
    UNIQUE (rule_id, rule_version, market, as_of_date)
);

CREATE INDEX IF NOT EXISTS idx_universe_snapshot_rule_date
    ON market_universe_snapshot_v2(rule_id, rule_version, as_of_date DESC);

CREATE INDEX IF NOT EXISTS idx_universe_snapshot_market_date
    ON market_universe_snapshot_v2(market, as_of_date DESC);

CREATE TABLE IF NOT EXISTS market_universe_member_v2 (
    snapshot_id TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    canonical_name TEXT,
    is_included INTEGER NOT NULL DEFAULT 0,
    is_tradable INTEGER NOT NULL DEFAULT 0,
    eligibility_status TEXT NOT NULL,
    inclusion_reason TEXT,
    exclusion_reason TEXT,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    state_quality_status TEXT NOT NULL DEFAULT 'unverified',
    source_run_id TEXT,
    PRIMARY KEY (snapshot_id, entity_id)
);

CREATE INDEX IF NOT EXISTS idx_universe_member_stock_snapshot
    ON market_universe_member_v2(stock_code, snapshot_id);

CREATE INDEX IF NOT EXISTS idx_universe_member_snapshot_included
    ON market_universe_member_v2(snapshot_id, is_included);

-- Market universe historical snapshot backfill jobs.
CREATE TABLE IF NOT EXISTS market_universe_backfill_job_v2 (
    job_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'queued',
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    market TEXT NOT NULL DEFAULT 'A_SHARE',
    rule_ids_json TEXT NOT NULL DEFAULT '[]',
    rule_version TEXT,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    max_dates INTEGER NOT NULL DEFAULT 20,
    total_date_count INTEGER NOT NULL DEFAULT 0,
    processed_date_count INTEGER NOT NULL DEFAULT 0,
    success_date_count INTEGER NOT NULL DEFAULT 0,
    failed_date_count INTEGER NOT NULL DEFAULT 0,
    snapshot_count INTEGER NOT NULL DEFAULT 0,
    last_completed_date TEXT,
    source_run_id TEXT,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_universe_backfill_requested
    ON market_universe_backfill_job_v2(requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_universe_backfill_status
    ON market_universe_backfill_job_v2(status);

-- Point-in-time stock state materialization and verification jobs.
CREATE TABLE IF NOT EXISTS market_universe_state_backfill_job_v2 (
    job_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'queued',
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    market TEXT NOT NULL DEFAULT 'A_SHARE',
    as_of_dates_json TEXT NOT NULL DEFAULT '[]',
    rule_ids_json TEXT NOT NULL DEFAULT '["BACKTEST_A"]',
    rule_version TEXT,
    max_dates INTEGER NOT NULL DEFAULT 1,
    dry_run INTEGER NOT NULL DEFAULT 1,
    rebuild_snapshots INTEGER NOT NULL DEFAULT 1,
    history_window_start TEXT,
    history_window_end TEXT,
    processed_date_count INTEGER NOT NULL DEFAULT 0,
    success_date_count INTEGER NOT NULL DEFAULT 0,
    strict_date_count INTEGER NOT NULL DEFAULT 0,
    partial_date_count INTEGER NOT NULL DEFAULT 0,
    failed_date_count INTEGER NOT NULL DEFAULT 0,
    history_rows_written INTEGER NOT NULL DEFAULT 0,
    verified_rows INTEGER NOT NULL DEFAULT 0,
    snapshot_count INTEGER NOT NULL DEFAULT 0,
    last_completed_date TEXT,
    source_run_id TEXT,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_universe_state_backfill_requested
    ON market_universe_state_backfill_job_v2(requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_universe_state_backfill_status
    ON market_universe_state_backfill_job_v2(status);

-- One-day incremental refresh orchestration for the market universe.
CREATE TABLE IF NOT EXISTS market_universe_daily_update_job_v2 (
    job_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'queued',
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    market TEXT NOT NULL DEFAULT 'A_SHARE',
    as_of_date TEXT,
    rule_ids_json TEXT NOT NULL DEFAULT '["BACKTEST_A"]',
    rule_version TEXT,
    dry_run INTEGER NOT NULL DEFAULT 1,
    refresh_trade_calendar INTEGER NOT NULL DEFAULT 1,
    refresh_stock_basic INTEGER NOT NULL DEFAULT 1,
    materialize_prices INTEGER NOT NULL DEFAULT 1,
    rebuild_snapshots INTEGER NOT NULL DEFAULT 1,
    state_job_id TEXT,
    snapshot_id TEXT,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_universe_daily_update_requested
    ON market_universe_daily_update_job_v2(requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_universe_daily_update_status
    ON market_universe_daily_update_job_v2(status);

CREATE INDEX IF NOT EXISTS idx_universe_daily_update_date
    ON market_universe_daily_update_job_v2(market, as_of_date, requested_at DESC);

-- Read-only quality scans over the post-backfill daily universe layer.
CREATE TABLE IF NOT EXISTS market_universe_daily_quality_scan_job_v2 (
    job_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'queued',
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    market TEXT NOT NULL DEFAULT 'A_SHARE',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    max_dates INTEGER NOT NULL DEFAULT 31,
    retryable_date_count INTEGER NOT NULL DEFAULT 0,
    passed_date_count INTEGER NOT NULL DEFAULT 0,
    partial_date_count INTEGER NOT NULL DEFAULT 0,
    missing_date_count INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_universe_daily_quality_scan_requested
    ON market_universe_daily_quality_scan_job_v2(requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_universe_daily_quality_scan_status
    ON market_universe_daily_quality_scan_job_v2(status);

CREATE INDEX IF NOT EXISTS idx_universe_daily_quality_scan_date
    ON market_universe_daily_quality_scan_job_v2(market, end_date DESC, requested_at DESC);

-- Read-only audit jobs for the market breadth -> market snapshot quality chain.
CREATE TABLE IF NOT EXISTS market_context_quality_job_v2 (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL DEFAULT 'market_context_audit',
    status TEXT NOT NULL DEFAULT 'queued',
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    market TEXT NOT NULL DEFAULT 'CN_A_SHARE',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    total_date_count INTEGER NOT NULL DEFAULT 0,
    processed_date_count INTEGER NOT NULL DEFAULT 0,
    passed_date_count INTEGER NOT NULL DEFAULT 0,
    warning_date_count INTEGER NOT NULL DEFAULT 0,
    failed_date_count INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_market_context_quality_job_requested
    ON market_context_quality_job_v2(requested_at DESC);

CREATE TABLE IF NOT EXISTS market_context_repair_job_v2 (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL DEFAULT 'market_context_repair',
    status TEXT NOT NULL DEFAULT 'queued',
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    market TEXT NOT NULL DEFAULT 'CN_A_SHARE',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    write_mode TEXT NOT NULL DEFAULT 'explicit_write',
    total_date_count INTEGER NOT NULL DEFAULT 0,
    processed_date_count INTEGER NOT NULL DEFAULT 0,
    breadth_written_count INTEGER NOT NULL DEFAULT 0,
    snapshot_written_count INTEGER NOT NULL DEFAULT 0,
    passed_date_count INTEGER NOT NULL DEFAULT 0,
    partial_date_count INTEGER NOT NULL DEFAULT 0,
    failed_date_count INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_market_context_repair_job_status
    ON market_context_repair_job_v2(status, requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_market_context_repair_job_scope
    ON market_context_repair_job_v2(market, start_date, end_date);

CREATE INDEX IF NOT EXISTS idx_market_context_quality_job_status
    ON market_context_quality_job_v2(status);

CREATE INDEX IF NOT EXISTS idx_market_context_quality_job_scope
    ON market_context_quality_job_v2(market, end_date DESC, requested_at DESC);

-- Read-only probes for candidate historical second sources.  The summary is
-- evidence about source coverage and schema only; no fact table is written.
CREATE TABLE IF NOT EXISTS market_context_source_probe_job_v2 (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL DEFAULT 'market_context_source_probe',
    status TEXT NOT NULL DEFAULT 'queued',
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    market TEXT NOT NULL DEFAULT 'CN_A_SHARE',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    max_dates INTEGER NOT NULL DEFAULT 31,
    candidate_ids_json TEXT NOT NULL DEFAULT '[]',
    symbols_json TEXT NOT NULL DEFAULT '[]',
    sector_names_json TEXT NOT NULL DEFAULT '[]',
    total_probe_count INTEGER NOT NULL DEFAULT 0,
    processed_probe_count INTEGER NOT NULL DEFAULT 0,
    passed_count INTEGER NOT NULL DEFAULT 0,
    partial_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    active_candidate_id TEXT,
    active_candidate_label TEXT,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_market_context_source_probe_requested
    ON market_context_source_probe_job_v2(requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_market_context_source_probe_status
    ON market_context_source_probe_job_v2(status, requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_market_context_source_probe_scope
    ON market_context_source_probe_job_v2(market, start_date, end_date);

-- Explicitly approved primary-source baseline derived from a completed,
-- read-only historical source probe. This table is governance evidence only;
-- it never writes or replaces market facts.
CREATE TABLE IF NOT EXISTS data_source_baseline_v2 (
    baseline_id TEXT PRIMARY KEY,
    baseline_version TEXT NOT NULL,
    scope TEXT NOT NULL,
    category TEXT NOT NULL,
    primary_source_id TEXT NOT NULL,
    operational_status TEXT NOT NULL,
    source_probe_job_id TEXT NOT NULL,
    evidence_start_date TEXT NOT NULL,
    evidence_end_date TEXT NOT NULL,
    expected_date_count INTEGER NOT NULL DEFAULT 0,
    observed_date_count INTEGER NOT NULL DEFAULT 0,
    warning_count INTEGER NOT NULL DEFAULT 0,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    approved_by TEXT NOT NULL DEFAULT 'user',
    approved_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(category, baseline_version)
);

CREATE INDEX IF NOT EXISTS idx_data_source_baseline_scope_status
    ON data_source_baseline_v2(scope, operational_status, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_data_source_baseline_source
    ON data_source_baseline_v2(primary_source_id, updated_at DESC);

-- Market universe U1: canonical sector/concept registry and date-scoped membership.
CREATE TABLE IF NOT EXISTS sector_registry_v2 (
    sector_id TEXT PRIMARY KEY,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    canonical_name TEXT NOT NULL,
    name_aliases_json TEXT NOT NULL DEFAULT '[]',
    market TEXT NOT NULL DEFAULT 'CN_A_SHARE',
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    UNIQUE (sector_type, sector_code)
);

CREATE INDEX IF NOT EXISTS idx_sector_registry_type_name
    ON sector_registry_v2(sector_type, canonical_name);

CREATE TABLE IF NOT EXISTS sector_alias_v2 (
    sector_id TEXT NOT NULL,
    alias TEXT NOT NULL,
    alias_type TEXT NOT NULL DEFAULT 'source_name',
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (sector_id, alias, source_id)
);

CREATE INDEX IF NOT EXISTS idx_sector_alias_lookup
    ON sector_alias_v2(alias, quality_status);

CREATE TABLE IF NOT EXISTS sector_membership_v2 (
    sector_id TEXT NOT NULL,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    is_member INTEGER NOT NULL DEFAULT 1,
    source_id TEXT NOT NULL,
    source_run_id TEXT,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (sector_id, stock_code, as_of_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_sector_membership_sector_date
    ON sector_membership_v2(sector_id, as_of_date DESC, is_member);

CREATE INDEX IF NOT EXISTS idx_sector_membership_stock_date
    ON sector_membership_v2(stock_code, as_of_date DESC, quality_status);

CREATE INDEX IF NOT EXISTS idx_sector_membership_type_date
    ON sector_membership_v2(sector_type, as_of_date DESC, sector_code);

-- Choice facts are isolated because the generic sector registry is consumed by
-- current SW/THS workflows whose default denominator is source-bound.
CREATE TABLE IF NOT EXISTS choice_sector_registry_v2 (
    sector_id TEXT PRIMARY KEY,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    canonical_name TEXT NOT NULL,
    name_aliases_json TEXT NOT NULL DEFAULT '[]',
    market TEXT NOT NULL DEFAULT 'CN_A_SHARE',
    source_id TEXT NOT NULL DEFAULT 'choice/sector',
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'choice-sector-v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    UNIQUE (sector_type, sector_code)
);

CREATE INDEX IF NOT EXISTS idx_choice_sector_registry_type_name
    ON choice_sector_registry_v2(sector_type, canonical_name);

CREATE TABLE IF NOT EXISTS choice_sector_membership_v2 (
    sector_id TEXT NOT NULL,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    is_member INTEGER NOT NULL DEFAULT 1,
    source_id TEXT NOT NULL DEFAULT 'choice/sector',
    source_run_id TEXT,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'choice-sector-v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (sector_id, stock_code, as_of_date)
);

CREATE INDEX IF NOT EXISTS idx_choice_sector_membership_sector_date
    ON choice_sector_membership_v2(sector_id, as_of_date DESC, is_member);

CREATE INDEX IF NOT EXISTS idx_choice_sector_membership_stock_date
    ON choice_sector_membership_v2(stock_code, as_of_date DESC, quality_status);

CREATE INDEX IF NOT EXISTS idx_choice_sector_membership_source_date
    ON choice_sector_membership_v2(source_id, as_of_date, is_member, quality_status, sector_code, stock_code);

-- One row per fixed-catalog board and trading date.  This ledger distinguishes
-- a confirmed source-level empty observation from a request failure.  Empty
-- observations never create fabricated membership rows.
CREATE TABLE IF NOT EXISTS choice_sector_observation_v2 (
    observation_id TEXT PRIMARY KEY,
    sector_id TEXT NOT NULL,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    catalog_version TEXT NOT NULL,
    source_status TEXT NOT NULL,
    observation_state TEXT NOT NULL,
    verification_state TEXT NOT NULL DEFAULT 'pending',
    materialization_status TEXT NOT NULL DEFAULT 'not_ready',
    is_accounted INTEGER NOT NULL DEFAULT 0,
    retryable INTEGER NOT NULL DEFAULT 0,
    attempt_count INTEGER NOT NULL DEFAULT 1,
    raw_member_count INTEGER NOT NULL DEFAULT 0,
    parsed_member_count INTEGER NOT NULL DEFAULT 0,
    eligible_member_count INTEGER NOT NULL DEFAULT 0,
    usable_member_count INTEGER NOT NULL DEFAULT 0,
    malformed_count INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    unmatched_codes_json TEXT NOT NULL DEFAULT '[]',
    excluded_codes_json TEXT NOT NULL DEFAULT '[]',
    error_code INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    source_run_id TEXT,
    fetched_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (sector_id, as_of_date)
);

CREATE INDEX IF NOT EXISTS idx_choice_sector_observation_date
    ON choice_sector_observation_v2(as_of_date DESC, source_status, verification_state);

CREATE INDEX IF NOT EXISTS idx_choice_sector_observation_sector
    ON choice_sector_observation_v2(sector_id, as_of_date DESC);

-- Historical industry membership intervals are kept separately from the
-- date-scoped compatibility table.  out_date is exclusive; NULL means active.
CREATE TABLE IF NOT EXISTS sector_membership_interval_v2 (
    interval_id TEXT PRIMARY KEY,
    sector_id TEXT NOT NULL,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    sector_name TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    in_date TEXT NOT NULL,
    out_date TEXT,
    is_current INTEGER NOT NULL DEFAULT 0,
    source_id TEXT NOT NULL,
    source_run_id TEXT,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (sector_id, stock_code, in_date, out_date, source_id)
);

CREATE INDEX IF NOT EXISTS idx_sector_interval_stock_dates
    ON sector_membership_interval_v2(stock_code, sector_type, in_date, out_date);

CREATE INDEX IF NOT EXISTS idx_sector_interval_sector_dates
    ON sector_membership_interval_v2(sector_id, in_date, out_date, quality_status);

CREATE TABLE IF NOT EXISTS sector_source_audit_v2 (
    audit_id TEXT PRIMARY KEY,
    adapter_id TEXT NOT NULL DEFAULT '',
    source_id TEXT NOT NULL,
    names_source_id TEXT,
    sector_type TEXT NOT NULL,
    sector_name TEXT,
    status TEXT NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    usable_row_count INTEGER NOT NULL DEFAULT 0,
    missing_code_count INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL,
    latest_date TEXT,
    error_type TEXT,
    error_message TEXT,
    sample_json TEXT NOT NULL DEFAULT '[]',
    capabilities_json TEXT NOT NULL DEFAULT '{}',
    writes_performed INTEGER NOT NULL DEFAULT 0,
    requested_at TEXT NOT NULL,
    completed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sector_source_audit_source_time
    ON sector_source_audit_v2(source_id, completed_at DESC);

CREATE INDEX IF NOT EXISTS idx_sector_source_audit_adapter_time
    ON sector_source_audit_v2(adapter_id, completed_at DESC);

CREATE INDEX IF NOT EXISTS idx_sector_source_audit_status_time
    ON sector_source_audit_v2(status, completed_at DESC);

-- Controlled, resumable sector membership imports. Page facts are retained as
-- source evidence until the import gate produces a verified membership write.
CREATE TABLE IF NOT EXISTS sector_membership_import_job_v2 (
    job_id TEXT PRIMARY KEY,
    adapter_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    audit_id TEXT NOT NULL,
    sector_type TEXT NOT NULL,
    sector_name TEXT NOT NULL,
    sector_code TEXT,
    as_of_date TEXT NOT NULL,
    status TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    page_size INTEGER NOT NULL DEFAULT 7000,
    max_pages INTEGER NOT NULL DEFAULT 100,
    next_offset INTEGER NOT NULL DEFAULT 0,
    page_count INTEGER NOT NULL DEFAULT 0,
    raw_count INTEGER NOT NULL DEFAULT 0,
    normalized_count INTEGER NOT NULL DEFAULT 0,
    written_count INTEGER NOT NULL DEFAULT 0,
    dry_run INTEGER NOT NULL DEFAULT 1,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_sector_membership_import_job_requested
    ON sector_membership_import_job_v2(requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_sector_membership_import_job_status
    ON sector_membership_import_job_v2(status, requested_at DESC);

CREATE TABLE IF NOT EXISTS sector_membership_import_page_v2 (
    job_id TEXT NOT NULL,
    page_offset INTEGER NOT NULL,
    row_count INTEGER NOT NULL,
    records_json TEXT NOT NULL DEFAULT '[]',
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (job_id, page_offset),
    FOREIGN KEY(job_id) REFERENCES sector_membership_import_job_v2(job_id)
);

CREATE INDEX IF NOT EXISTS idx_sector_membership_import_page_job
    ON sector_membership_import_page_v2(job_id, page_offset);

-- Full-market current membership is fetched one sector at a time.  The bulk
-- job stores only control state and bounded evidence; membership facts remain
-- in sector_membership_v2 and are written idempotently after explicit confirm.
CREATE TABLE IF NOT EXISTS sector_membership_bulk_job_v2 (
    job_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    sector_types_json TEXT NOT NULL DEFAULT '["concept"]',
    status TEXT NOT NULL DEFAULT 'pending',
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    batch_size INTEGER NOT NULL DEFAULT 20,
    confirm_write INTEGER NOT NULL DEFAULT 0,
    total_sector_count INTEGER NOT NULL DEFAULT 0,
    processed_sector_count INTEGER NOT NULL DEFAULT 0,
    passed_sector_count INTEGER NOT NULL DEFAULT 0,
    failed_sector_count INTEGER NOT NULL DEFAULT 0,
    raw_member_count INTEGER NOT NULL DEFAULT 0,
    written_member_count INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_sector_membership_bulk_job_requested
    ON sector_membership_bulk_job_v2(requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_sector_membership_bulk_job_status
    ON sector_membership_bulk_job_v2(status, requested_at DESC);

CREATE TABLE IF NOT EXISTS sector_membership_bulk_item_v2 (
    job_id TEXT NOT NULL,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    sector_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    raw_member_count INTEGER NOT NULL DEFAULT 0,
    usable_member_count INTEGER NOT NULL DEFAULT 0,
    matched_stock_count INTEGER NOT NULL DEFAULT 0,
    missing_stock_count INTEGER NOT NULL DEFAULT 0,
    written_member_count INTEGER NOT NULL DEFAULT 0,
    error_type TEXT,
    error_message TEXT,
    sample_json TEXT NOT NULL DEFAULT '[]',
    fetched_at TEXT,
    processed_at TEXT,
    PRIMARY KEY (job_id, sector_type, sector_code),
    FOREIGN KEY(job_id) REFERENCES sector_membership_bulk_job_v2(job_id)
);

CREATE INDEX IF NOT EXISTS idx_sector_membership_bulk_item_status
    ON sector_membership_bulk_item_v2(job_id, status, sector_type, sector_code);

CREATE TABLE IF NOT EXISTS news_object_reading_v2 (
    reading_id TEXT PRIMARY KEY,
    news_id TEXT NOT NULL REFERENCES news_policy_raw_v2(news_id) ON DELETE CASCADE,
    target_type TEXT NOT NULL CHECK(target_type IN ('chain_node','stock')),
    target_id TEXT NOT NULL,
    published_at TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    model TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    input_json TEXT NOT NULL,
    answer_json TEXT NOT NULL,
    raw_answer TEXT NOT NULL,
    relation_level TEXT NOT NULL CHECK(relation_level IN ('strong','ordinary','unrelated','insufficient_information')),
    citations_json TEXT NOT NULL,
    UNIQUE(news_id,target_type,target_id)
);

CREATE TABLE IF NOT EXISTS news_standard_reading_v2 (
    reading_id TEXT PRIMARY KEY,
    news_id TEXT NOT NULL REFERENCES news_policy_raw_v2(news_id) ON DELETE CASCADE,
    object_id TEXT NOT NULL,
    run_key TEXT NOT NULL REFERENCES news_screening_run_v2(run_key),
    input_hash TEXT NOT NULL,
    input_json TEXT NOT NULL CHECK(json_valid(input_json)),
    citations_json TEXT NOT NULL CHECK(json_valid(citations_json)),
    prompt_version TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed')),
    owner TEXT,
    lease_until REAL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    history_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(history_json)),
    raw_answer TEXT,
    answer_json TEXT,
    relation_level TEXT CHECK(relation_level IN ('strong','ordinary','unrelated','insufficient_information')),
    model TEXT,
    error TEXT,
    published_at TEXT NOT NULL,
    created_at REAL NOT NULL,
    decided_at REAL,
    UNIQUE(news_id,object_id)
);

CREATE TABLE IF NOT EXISTS standard_text_relation_v2 (
    relation_id TEXT PRIMARY KEY,
    reading_id TEXT NOT NULL UNIQUE REFERENCES news_standard_reading_v2(reading_id) ON DELETE CASCADE,
    reading_hash TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    admitted_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_standard_reading_object_time
    ON news_standard_reading_v2(object_id,published_at);
