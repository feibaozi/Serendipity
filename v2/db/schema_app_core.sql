-- Serendipity V2 Core Application Schema (schema_app_core.sql)
-- Loaded by default in app.db.connection.init_db().
-- Contains active core application tables (28 S2 whitelist tables + active runtime tables).

-- V2-owned LLM task audit.  This is operational metadata, not a second fact
-- source.  New V2 text tasks must not write to the legacy llm_task_run table.
CREATE TABLE IF NOT EXISTS llm_task_run_v2 (
    task_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_type TEXT NOT NULL,
    domain_id TEXT,
    payload_hash TEXT NOT NULL,
    prompt_version TEXT NOT NULL DEFAULT 'legacy',
    schema_version TEXT NOT NULL DEFAULT 'legacy',
    model TEXT,
    key_slot TEXT,
    selection_reason TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    latency_ms INTEGER NOT NULL DEFAULT 0,
    error_category TEXT,
    error_text TEXT,
    output_text TEXT,
    output_json TEXT,
    input_hash TEXT,
    output_hash TEXT,
    cache_hit INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_llm_task_run_v2_cache
    ON llm_task_run_v2(task_type, domain_id, payload_hash, status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_llm_task_run_v2_status
    ON llm_task_run_v2(task_type, status, created_at DESC);

CREATE TABLE IF NOT EXISTS research_event_v2 (
    research_event_id TEXT PRIMARY KEY,
    event_time TEXT NOT NULL,
    event_type TEXT NOT NULL,
    domain_id TEXT,
    theme_id TEXT,
    chain_node_id TEXT,
    universe_snapshot_id TEXT,
    scope_status TEXT NOT NULL DEFAULT 'scope_missing',
    source_score_record_key TEXT,
    user_note TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_basket_v2 (
    research_event_id TEXT NOT NULL,
    universe_snapshot_id TEXT,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    weight REAL NOT NULL,
    entry_trade_date TEXT NOT NULL,
    entry_price REAL,
    selection_reason_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    PRIMARY KEY (research_event_id, stock_code),
    FOREIGN KEY(research_event_id) REFERENCES research_event_v2(research_event_id)
);

CREATE TABLE IF NOT EXISTS research_basket_return_v2 (
    research_event_id TEXT NOT NULL,
    universe_snapshot_id TEXT,
    horizon_days INTEGER NOT NULL,
    calc_date TEXT NOT NULL,
    basket_return_pct REAL,
    benchmark_return_pct REAL,
    excess_return_pct REAL,
    max_drawdown_pct REAL,
    status TEXT NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    PRIMARY KEY (research_event_id, horizon_days, calc_date),
    FOREIGN KEY(research_event_id) REFERENCES research_event_v2(research_event_id)
);

CREATE INDEX IF NOT EXISTS idx_research_event_domain_theme
    ON research_event_v2(domain_id, theme_id, event_time);

CREATE INDEX IF NOT EXISTS idx_research_basket_stock
    ON research_basket_v2(stock_code, entry_trade_date);

CREATE INDEX IF NOT EXISTS idx_research_event_universe_scope
    ON research_event_v2(universe_snapshot_id, event_time);

CREATE INDEX IF NOT EXISTS idx_research_return_universe_scope
    ON research_basket_return_v2(universe_snapshot_id, calc_date);



CREATE TABLE IF NOT EXISTS theme_score_snapshot_v2 (
    snapshot_id TEXT PRIMARY KEY,
    domain_id TEXT NOT NULL,
    theme_id TEXT NOT NULL,
    theme_name TEXT,
    score_type TEXT NOT NULL DEFAULT 'theme_mainline',
    score_version TEXT NOT NULL,
    score_schema_version TEXT NOT NULL DEFAULT 'score_v2_protocol_v1',
    universe_snapshot_id TEXT,
    scope_status TEXT NOT NULL DEFAULT 'scope_missing',
    snapshot_date TEXT NOT NULL,
    as_of TEXT NOT NULL,
    total_score REAL NOT NULL,
    rating TEXT,
    score_json TEXT NOT NULL DEFAULT '{}',
    source_quality_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(domain_id, theme_id, score_version, snapshot_date, universe_snapshot_id)
);

CREATE INDEX IF NOT EXISTS idx_theme_score_snapshot_theme_date
    ON theme_score_snapshot_v2(domain_id, theme_id, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_theme_score_snapshot_version_date
    ON theme_score_snapshot_v2(score_version, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_theme_score_snapshot_universe_scope
    ON theme_score_snapshot_v2(universe_snapshot_id, snapshot_date DESC);

CREATE TABLE IF NOT EXISTS theme_stage_snapshot_v2 (
    stage_snapshot_id TEXT PRIMARY KEY,
    domain_id TEXT NOT NULL,
    theme_id TEXT NOT NULL,
    theme_name TEXT,
    stage_version TEXT NOT NULL,
    score_version TEXT NOT NULL,
    universe_snapshot_id TEXT,
    scope_status TEXT NOT NULL DEFAULT 'scope_missing',
    snapshot_date TEXT NOT NULL,
    as_of TEXT NOT NULL,
    stage_label TEXT NOT NULL,
    stage_score REAL NOT NULL,
    confidence REAL NOT NULL DEFAULT 0,
    previous_stage_label TEXT,
    stage_changed INTEGER NOT NULL DEFAULT 0,
    features_json TEXT NOT NULL DEFAULT '{}',
    weights_json TEXT NOT NULL DEFAULT '{}',
    source_quality_json TEXT NOT NULL DEFAULT '{}',
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(domain_id, theme_id, stage_version, snapshot_date, universe_snapshot_id)
);

CREATE INDEX IF NOT EXISTS idx_theme_stage_snapshot_theme_date
    ON theme_stage_snapshot_v2(domain_id, theme_id, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_theme_stage_snapshot_stage_date
    ON theme_stage_snapshot_v2(stage_label, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_theme_stage_snapshot_universe_scope
    ON theme_stage_snapshot_v2(universe_snapshot_id, snapshot_date DESC);

CREATE TABLE IF NOT EXISTS chain_opportunity_snapshot_v2 (
    snapshot_id TEXT PRIMARY KEY,
    domain_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    node_name TEXT NOT NULL,
    parent_node_id TEXT,
    layer INTEGER,
    layer_name TEXT,
    score_version TEXT NOT NULL,
    universe_snapshot_id TEXT,
    scope_status TEXT NOT NULL DEFAULT 'scope_missing',
    snapshot_date TEXT NOT NULL,
    as_of TEXT NOT NULL,
    total_score REAL NOT NULL,
    rating TEXT,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    score_json TEXT NOT NULL DEFAULT '{}',
    source_quality_json TEXT NOT NULL DEFAULT '{}',
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(domain_id, node_id, score_version, snapshot_date, universe_snapshot_id)
);

CREATE INDEX IF NOT EXISTS idx_chain_opportunity_snapshot_node_date
    ON chain_opportunity_snapshot_v2(domain_id, node_id, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_chain_opportunity_snapshot_score_date
    ON chain_opportunity_snapshot_v2(domain_id, total_score DESC, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_chain_opportunity_snapshot_scope
    ON chain_opportunity_snapshot_v2(universe_snapshot_id, snapshot_date DESC);

CREATE TABLE IF NOT EXISTS stock_score_snapshot_v2 (
    snapshot_id TEXT PRIMARY KEY,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    score_type TEXT NOT NULL DEFAULT 'stock_alpha',
    score_version TEXT NOT NULL,
    score_schema_version TEXT NOT NULL DEFAULT 'score_v2_protocol_v1',
    universe_snapshot_id TEXT NOT NULL CHECK(length(trim(universe_snapshot_id)) > 0),
    scope_status TEXT NOT NULL,
    snapshot_date TEXT NOT NULL,
    as_of TEXT NOT NULL,
    total_score REAL NOT NULL,
    rating TEXT,
    score_json TEXT NOT NULL DEFAULT '{}',
    source_quality_json TEXT NOT NULL DEFAULT '{}',
    evidence_record_key TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    score_kind TEXT NOT NULL CHECK(score_kind IN ('fact', 'research_fit')),
    analysis_cutoff TEXT NOT NULL,
    domain_id TEXT NOT NULL,
    chain_node_id TEXT NOT NULL,
    config_hash TEXT NOT NULL,
    UNIQUE(stock_code, score_kind, score_version, analysis_cutoff, universe_snapshot_id, domain_id, chain_node_id, config_hash),
    CHECK((score_kind='fact' AND domain_id='' AND chain_node_id='' AND config_hash='')
       OR (score_kind='research_fit' AND length(trim(domain_id))>0 AND length(trim(chain_node_id))>0 AND length(trim(config_hash))>0))
);

CREATE INDEX IF NOT EXISTS idx_stock_score_snapshot_stock_date
    ON stock_score_snapshot_v2(stock_code, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_stock_score_snapshot_version_date
    ON stock_score_snapshot_v2(score_version, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_stock_score_snapshot_universe_scope
    ON stock_score_snapshot_v2(universe_snapshot_id, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_stock_score_snapshot_context
    ON stock_score_snapshot_v2(domain_id, chain_node_id, config_hash, universe_snapshot_id, analysis_cutoff DESC);

CREATE TABLE IF NOT EXISTS trade_signal_snapshot_v2 (
    snapshot_id TEXT PRIMARY KEY,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    domain_id TEXT,
    theme_id TEXT,
    chain_node_id TEXT,
    score_type TEXT NOT NULL DEFAULT 'trade_signal',
    score_version TEXT NOT NULL,
    score_schema_version TEXT NOT NULL DEFAULT 'score_v2_protocol_v1',
    universe_snapshot_id TEXT,
    scope_status TEXT NOT NULL DEFAULT 'scope_missing',
    snapshot_date TEXT NOT NULL,
    as_of TEXT NOT NULL,
    total_score REAL NOT NULL,
    action_label TEXT NOT NULL,
    score_json TEXT NOT NULL DEFAULT '{}',
    source_quality_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_trade_signal_snapshot_stock_date
    ON trade_signal_snapshot_v2(stock_code, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_trade_signal_snapshot_domain_date
    ON trade_signal_snapshot_v2(domain_id, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_trade_signal_snapshot_action_date
    ON trade_signal_snapshot_v2(action_label, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_trade_signal_snapshot_scope
    ON trade_signal_snapshot_v2(universe_snapshot_id, snapshot_date DESC);

CREATE TABLE IF NOT EXISTS trade_signal_review_v2 (
    review_id TEXT PRIMARY KEY,
    snapshot_id TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    domain_id TEXT,
    theme_id TEXT,
    chain_node_id TEXT,
    score_version TEXT NOT NULL,
    review_version TEXT NOT NULL,
    universe_snapshot_id TEXT,
    scope_status TEXT NOT NULL DEFAULT 'scope_missing',
    snapshot_date TEXT NOT NULL,
    action_label TEXT NOT NULL,
    total_score REAL,
    horizon_days INTEGER NOT NULL,
    entry_trade_date TEXT,
    entry_price REAL,
    exit_trade_date TEXT,
    exit_price REAL,
    forward_return_pct REAL,
    max_drawdown_pct REAL,
    status TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(snapshot_id, horizon_days)
);

CREATE INDEX IF NOT EXISTS idx_trade_signal_review_stock_date
    ON trade_signal_review_v2(stock_code, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_trade_signal_review_action_horizon
    ON trade_signal_review_v2(action_label, horizon_days, snapshot_date DESC);

CREATE TABLE IF NOT EXISTS historical_signal_replay_v2 (
    replay_key TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    replay_date TEXT NOT NULL,
    domain_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    signal_count INTEGER NOT NULL DEFAULT 0,
    review_count INTEGER NOT NULL DEFAULT 0,
    settled_count INTEGER NOT NULL DEFAULT 0,
    partial_count INTEGER NOT NULL DEFAULT 0,
    missing_input_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(replay_date, domain_id, mode)
);

CREATE INDEX IF NOT EXISTS idx_historical_signal_replay_run_date
    ON historical_signal_replay_v2(run_id, replay_date DESC);

CREATE INDEX IF NOT EXISTS idx_historical_signal_replay_domain_date
    ON historical_signal_replay_v2(domain_id, replay_date DESC);

-- Historical overseas commodity and macro facts used by international-signal
-- interpretation. Provider-native units are preserved explicitly.
CREATE TABLE IF NOT EXISTS overseas_commodity_daily_v2 (
    trade_date TEXT NOT NULL,
    series_id TEXT NOT NULL,
    series_name TEXT NOT NULL,
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    volume REAL,
    position REAL,
    settlement REAL,
    value_unit TEXT NOT NULL DEFAULT 'source_native',
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'overseas_commodity_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, series_id, source_id)
);

CREATE INDEX IF NOT EXISTS idx_overseas_commodity_series_date
    ON overseas_commodity_daily_v2(series_id, trade_date DESC, source_id);

CREATE TABLE IF NOT EXISTS macro_series_daily_v2 (
    trade_date TEXT NOT NULL,
    series_id TEXT NOT NULL,
    series_name TEXT NOT NULL,
    value REAL,
    value_unit TEXT NOT NULL,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'macro_series_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, series_id, source_id)
);

CREATE INDEX IF NOT EXISTS idx_macro_series_date
    ON macro_series_daily_v2(series_id, trade_date DESC, source_id);

CREATE TABLE IF NOT EXISTS overseas_fact_coverage_v2 (
    trade_date TEXT NOT NULL,
    series_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    fetch_status TEXT NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    error_message TEXT,
    PRIMARY KEY (trade_date, series_id, source_id)
);

CREATE INDEX IF NOT EXISTS idx_overseas_fact_coverage_status
    ON overseas_fact_coverage_v2(series_id, source_id, trade_date, fetch_status);

-- Deterministic metrics derived from provider-observed overseas facts. This
-- table never feeds domestic scores directly; every row keeps its raw source,
-- metric version, windows and input dates for auditability.
CREATE TABLE IF NOT EXISTS overseas_fact_derived_daily_v2 (
    trade_date TEXT NOT NULL,
    series_id TEXT NOT NULL,
    series_name TEXT NOT NULL,
    source_id TEXT NOT NULL,
    derived_source_id TEXT NOT NULL DEFAULT 'derived/overseas_fact_metrics_v1',
    base_value REAL NOT NULL,
    change_1d_pct REAL,
    change_5d_pct REAL,
    moving_avg_5 REAL,
    moving_avg_20 REAL,
    percentile_60 REAL,
    trend_label TEXT NOT NULL DEFAULT 'insufficient_history',
    lookback_observation_count INTEGER NOT NULL DEFAULT 0,
    metric_version TEXT NOT NULL DEFAULT 'overseas_fact_metrics_v1',
    quality_status TEXT NOT NULL DEFAULT 'partial',
    calculated_at TEXT NOT NULL,
    calculation_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (trade_date, series_id, source_id, metric_version)
);

CREATE INDEX IF NOT EXISTS idx_overseas_fact_derived_series_date
    ON overseas_fact_derived_daily_v2(series_id, trade_date DESC, metric_version);

-- Explicit, auditable context links from overseas derived facts to V2 objects.
-- This table is a read-only interpretation layer; it never changes scores.
CREATE TABLE IF NOT EXISTS overseas_fact_context_link_v2 (
    link_id TEXT PRIMARY KEY,
    trade_date TEXT NOT NULL,
    series_id TEXT NOT NULL,
    series_name TEXT NOT NULL,
    source_id TEXT NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN ('domain', 'theme', 'chain_node')),
    target_id TEXT NOT NULL,
    relation_type TEXT NOT NULL CHECK (relation_type IN (
        'mentions', 'supports', 'contradicts', 'affected', 'supply', 'demand', 'risk', 'derived_from'
    )),
    mapping_rule_id TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    metric_version TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'passed',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    linked_at TEXT NOT NULL,
    UNIQUE (trade_date, series_id, source_id, target_type, target_id, mapping_rule_id, metric_version)
);

CREATE INDEX IF NOT EXISTS idx_overseas_fact_context_link_target
    ON overseas_fact_context_link_v2(target_type, target_id, trade_date DESC, metric_version);

CREATE INDEX IF NOT EXISTS idx_overseas_fact_context_link_series
    ON overseas_fact_context_link_v2(series_id, trade_date DESC, metric_version);

CREATE TABLE IF NOT EXISTS pipeline_run_v2 (
    run_id TEXT PRIMARY KEY,
    run_type TEXT NOT NULL,
    status TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    task_names_json TEXT NOT NULL DEFAULT '[]',
    config_json TEXT NOT NULL DEFAULT '{}',
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_pipeline_run_requested_at ON pipeline_run_v2(requested_at DESC);
CREATE INDEX IF NOT EXISTS idx_pipeline_run_status ON pipeline_run_v2(status);

-- R4.0 P2: read-only anomaly radar materialized facts.
-- One row is the explainable result for one sector on one trade date.
CREATE TABLE IF NOT EXISTS sector_anomaly_snapshot_v2 (
    snapshot_id TEXT PRIMARY KEY,
    trade_date TEXT NOT NULL,
    sector_id TEXT NOT NULL,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    sector_name TEXT,
    universe_snapshot_id TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    profile_id TEXT NOT NULL,
    anomaly_score REAL,
    quality_status TEXT NOT NULL,
    capital_score REAL,
    cause_confidence REAL,
    preheat_score REAL,
    risk_score REAL,
    capital_data_mode TEXT NOT NULL DEFAULT 'missing',
    components_json TEXT NOT NULL DEFAULT '{}',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    missing_items_json TEXT NOT NULL DEFAULT '[]',
    future_data_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(trade_date, sector_id, rule_version, profile_id, universe_snapshot_id)
);

CREATE INDEX IF NOT EXISTS idx_sector_anomaly_snapshot_date_score
    ON sector_anomaly_snapshot_v2(trade_date DESC, anomaly_score DESC);

CREATE INDEX IF NOT EXISTS idx_sector_anomaly_snapshot_scope
    ON sector_anomaly_snapshot_v2(sector_type, trade_date DESC, profile_id);

-- R4.0 P4.2: user-reviewed reverse-discovery candidate drafts.
-- A candidate is a derived draft, never a formal domain/theme/research fact.
CREATE TABLE IF NOT EXISTS market_discovery_candidate_v2 (
    candidate_id TEXT PRIMARY KEY,
    candidate_type TEXT NOT NULL,
    candidate_name TEXT NOT NULL,
    trigger_date TEXT NOT NULL,
    sector_id TEXT NOT NULL,
    sector_type TEXT NOT NULL,
    sector_code TEXT NOT NULL,
    domain_id TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    candidate_version INTEGER NOT NULL DEFAULT 1,
    candidate_score REAL,
    diffusion_score REAL,
    preheat_score REAL,
    source_snapshot_id TEXT NOT NULL,
    source_snapshot_ids_json TEXT NOT NULL DEFAULT '[]',
    candidate_json TEXT NOT NULL DEFAULT '{}',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    validation_json TEXT NOT NULL DEFAULT '{}',
    future_data_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(source_snapshot_id, candidate_type, candidate_version)
);

CREATE INDEX IF NOT EXISTS idx_market_discovery_candidate_trigger
    ON market_discovery_candidate_v2(trigger_date DESC, candidate_score DESC);

CREATE INDEX IF NOT EXISTS idx_market_discovery_candidate_status
    ON market_discovery_candidate_v2(status, updated_at DESC);

-- R4.0 P5: candidate collaboration history and human governance.
-- These are derived workflow records, never market facts or formal domains.
CREATE TABLE IF NOT EXISTS market_discovery_candidate_message_v2 (
    message_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL,
    turn_no INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(candidate_id, turn_no)
);

CREATE INDEX IF NOT EXISTS idx_market_discovery_candidate_message
    ON market_discovery_candidate_message_v2(candidate_id, turn_no);

CREATE TABLE IF NOT EXISTS market_discovery_candidate_revision_v2 (
    revision_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL,
    revision_no INTEGER NOT NULL,
    source TEXT NOT NULL,
    candidate_json TEXT NOT NULL DEFAULT '{}',
    validation_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    UNIQUE(candidate_id, revision_no)
);

CREATE INDEX IF NOT EXISTS idx_market_discovery_candidate_revision
    ON market_discovery_candidate_revision_v2(candidate_id, revision_no DESC);

CREATE TABLE IF NOT EXISTS candidate_governance_event_v2 (
    event_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL,
    action TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    revision_id TEXT,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_candidate_governance_event
    ON candidate_governance_event_v2(candidate_id, created_at DESC);


CREATE TABLE IF NOT EXISTS news_policy_raw_v2 (
    news_id TEXT PRIMARY KEY,
    published_at TEXT,
    event_date TEXT,
    title TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    url TEXT,
    source TEXT,
    stock_code TEXT,
    stock_name TEXT,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'v0',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_hash TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_news_policy_event_date
    ON news_policy_raw_v2(event_date DESC, published_at DESC);

CREATE INDEX IF NOT EXISTS idx_news_policy_stock_date
    ON news_policy_raw_v2(stock_code, event_date DESC);

CREATE INDEX IF NOT EXISTS idx_news_policy_source_date
    ON news_policy_raw_v2(source_id, event_date DESC);

CREATE TABLE IF NOT EXISTS news_source_observation_v2 (
    news_id TEXT NOT NULL REFERENCES news_policy_raw_v2(news_id) ON DELETE CASCADE,
    source_article_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source TEXT,
    url TEXT,
    raw_hash TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (news_id, source_article_id)
);

CREATE INDEX IF NOT EXISTS idx_news_source_observation_source
    ON news_source_observation_v2(source_id, news_id);

CREATE TABLE IF NOT EXISTS news_intake_state_v2 (
    news_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    lifecycle_status TEXT NOT NULL DEFAULT 'active' CHECK (
        lifecycle_status IN ('active', 'expired')
    ),
    expired_at TEXT,
    content_hash TEXT
);

CREATE INDEX IF NOT EXISTS idx_news_intake_lifecycle
    ON news_intake_state_v2(lifecycle_status, first_seen_at);

CREATE TABLE IF NOT EXISTS news_source_checkpoint_v2 (
    source_id TEXT PRIMARY KEY,
    successful_cutoff_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- P1-B: compressed raw-text archive index. The archive is not a second fact
-- table; it only points to the immutable compressed payload outside SQLite.
CREATE TABLE IF NOT EXISTS news_archive_index_v2 (
    archive_id TEXT PRIMARY KEY,
    news_id TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    archive_uri TEXT NOT NULL,
    archive_format TEXT NOT NULL DEFAULT 'jsonl.gz',
    archive_status TEXT NOT NULL DEFAULT 'archived' CHECK (
        archive_status IN ('pending', 'archived', 'failed')
    ),
    byte_size INTEGER,
    archived_at TEXT NOT NULL,
    UNIQUE(news_id, content_hash),
    FOREIGN KEY (news_id) REFERENCES news_policy_raw_v2(news_id)
);

CREATE INDEX IF NOT EXISTS idx_news_archive_news
    ON news_archive_index_v2(news_id, archived_at DESC);

CREATE INDEX IF NOT EXISTS idx_news_archive_hash
    ON news_archive_index_v2(content_hash);


CREATE TABLE IF NOT EXISTS catalyst_event_v2 (
    event_id TEXT PRIMARY KEY,
    news_id TEXT NOT NULL,
    event_date TEXT NOT NULL,
    event_time TEXT,
    as_of TEXT NOT NULL,
    published_at TEXT,
    event_type TEXT NOT NULL,
    direction TEXT NOT NULL,
    impact_scope TEXT NOT NULL,
    impact_score REAL NOT NULL,
    freshness_score REAL NOT NULL,
    confidence REAL NOT NULL,
    domain_id TEXT,
    theme_id TEXT,
    chain_node_id TEXT,
    stock_code TEXT,
    stock_name TEXT,
    title TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    source TEXT,
    source_id TEXT NOT NULL,
    url TEXT,
    matched_terms_json TEXT NOT NULL DEFAULT '[]',
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    features_json TEXT NOT NULL DEFAULT '{}',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_catalyst_event_date
    ON catalyst_event_v2(event_date DESC, event_time DESC);

CREATE INDEX IF NOT EXISTS idx_catalyst_event_domain_theme
    ON catalyst_event_v2(domain_id, theme_id, event_date DESC);

CREATE INDEX IF NOT EXISTS idx_catalyst_event_type_direction
    ON catalyst_event_v2(event_type, direction, event_date DESC);

CREATE INDEX IF NOT EXISTS idx_catalyst_event_news
    ON catalyst_event_v2(news_id, updated_at DESC);


CREATE TABLE IF NOT EXISTS scheduler_runtime_v2 (
    runtime_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'manual_until_validated',
    timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
    recommended_time TEXT NOT NULL DEFAULT '17:30',
    poll_seconds INTEGER NOT NULL DEFAULT 30,
    started_at TEXT,
    stopped_at TEXT,
    last_tick_at TEXT,
    last_run_id TEXT,
    next_run_at TEXT,
    last_error TEXT,
    updated_at TEXT NOT NULL
);


CREATE TABLE IF NOT EXISTS market_snapshot_daily_v2 (
    snapshot_id TEXT PRIMARY KEY,
    snapshot_at TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    snapshot_type TEXT NOT NULL DEFAULT 'close',
    market_status TEXT NOT NULL,
    market_breadth_json TEXT NOT NULL DEFAULT '{}',
    sector_leaders_json TEXT NOT NULL DEFAULT '[]',
    watch_quotes_json TEXT NOT NULL DEFAULT '[]',
    source_summary_json TEXT NOT NULL DEFAULT '[]',
    quality_flags_json TEXT NOT NULL DEFAULT '[]',
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    UNIQUE (trade_date, snapshot_type)
);

CREATE INDEX IF NOT EXISTS idx_market_snapshot_trade_date
    ON market_snapshot_daily_v2(trade_date DESC, snapshot_type);

CREATE INDEX IF NOT EXISTS idx_market_snapshot_created_at
    ON market_snapshot_daily_v2(created_at DESC);


CREATE TABLE IF NOT EXISTS market_environment_snapshot_v2 (
    snapshot_id TEXT PRIMARY KEY,
    trade_date TEXT NOT NULL,
    as_of TEXT NOT NULL,
    score_version TEXT NOT NULL,
    score_schema_version TEXT NOT NULL DEFAULT 'score_v2_protocol_v1',
    total_score REAL NOT NULL,
    regime_label TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    confidence REAL,
    features_json TEXT NOT NULL DEFAULT '{}',
    weights_json TEXT NOT NULL DEFAULT '{}',
    factor_breakdown_json TEXT NOT NULL DEFAULT '[]',
    source_quality_json TEXT NOT NULL DEFAULT '{}',
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(trade_date, score_version)
);

CREATE INDEX IF NOT EXISTS idx_market_environment_trade_date
    ON market_environment_snapshot_v2(trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_market_environment_version_date
    ON market_environment_snapshot_v2(score_version, trade_date DESC);

-- Reviewed, display-only crosswalk between current THS industries and
-- historical Shenwan industries.  It is never a strict calculation input.
CREATE TABLE IF NOT EXISTS sector_taxonomy_crosswalk_v2 (
    crosswalk_id TEXT PRIMARY KEY,
    from_source_id TEXT NOT NULL,
    from_sector_type TEXT NOT NULL,
    from_sector_code TEXT NOT NULL,
    from_sector_name TEXT NOT NULL,
    to_source_id TEXT NOT NULL,
    to_sector_type TEXT NOT NULL,
    to_sector_code TEXT,
    to_sector_name TEXT,
    relation_type TEXT NOT NULL,
    confidence TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    valid_from TEXT,
    valid_to TEXT,
    quality_status TEXT NOT NULL DEFAULT 'reviewed',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (from_source_id, from_sector_type, from_sector_code,
            to_source_id, to_sector_code, valid_from)
);

CREATE INDEX IF NOT EXISTS idx_sector_crosswalk_from
    ON sector_taxonomy_crosswalk_v2(from_source_id, from_sector_type, from_sector_code, quality_status);

CREATE INDEX IF NOT EXISTS idx_sector_crosswalk_to
    ON sector_taxonomy_crosswalk_v2(to_source_id, to_sector_type, to_sector_code, quality_status);

-- First auditable static-basket backtest result layer. This is deliberately
-- separate from research-event or basket-review returns.
CREATE TABLE IF NOT EXISTS backtest_run_v2 (
    run_id TEXT PRIMARY KEY,
    universe_snapshot_id TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    entry_date TEXT NOT NULL,
    requested_end_date TEXT NOT NULL,
    exit_date TEXT NOT NULL,
    status TEXT NOT NULL,
    position_count INTEGER NOT NULL DEFAULT 0,
    input_json TEXT NOT NULL DEFAULT '{}',
    summary_json TEXT NOT NULL DEFAULT '{}',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    entry_policy TEXT NOT NULL DEFAULT 'first_valid_open',
    weight_policy TEXT NOT NULL DEFAULT 'equal_weight_fixed_target',
    valuation_policy TEXT NOT NULL DEFAULT 'carry_forward_last_close',
    resume_execution_policy TEXT NOT NULL DEFAULT 'resume_open',
    end_date_policy TEXT NOT NULL DEFAULT 'mark_unrealized_if_unavailable',
    settlement_policy TEXT NOT NULL DEFAULT 'none',
    max_settlement_days INTEGER NOT NULL DEFAULT 20,
    pricing_mode TEXT NOT NULL DEFAULT 'raw',
    cost_model TEXT NOT NULL DEFAULT 'zero',
    execution_constraint_model TEXT NOT NULL DEFAULT 'valuation_only',
    created_at TEXT NOT NULL,
    finished_at TEXT,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_backtest_run_snapshot_time
    ON backtest_run_v2(universe_snapshot_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_backtest_run_status_time
    ON backtest_run_v2(status, created_at DESC);

CREATE TABLE IF NOT EXISTS backtest_position_v2 (
    run_id TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    canonical_name TEXT,
    weight REAL NOT NULL,
    entry_price REAL,
    exit_price REAL,
    entry_close REAL NOT NULL,
    exit_close REAL NOT NULL,
    return_pct REAL NOT NULL,
    entry_quality_status TEXT NOT NULL,
    exit_quality_status TEXT NOT NULL,
    source_ids_json TEXT NOT NULL DEFAULT '[]',
    actual_entry_date TEXT,
    actual_exit_date TEXT,
    entry_valuation_method TEXT NOT NULL DEFAULT 'actual_open',
    exit_valuation_method TEXT NOT NULL DEFAULT 'actual_close',
    is_stale_mark INTEGER NOT NULL DEFAULT 0,
    is_realizable INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (run_id, stock_code),
    FOREIGN KEY(run_id) REFERENCES backtest_run_v2(run_id)
);

CREATE INDEX IF NOT EXISTS idx_backtest_position_return
    ON backtest_position_v2(run_id, return_pct DESC);

-- Explicit order-level execution facts. These are optional evidence attached
-- to one persisted backtest run; they never overwrite valuation rows.
CREATE TABLE IF NOT EXISTS backtest_order_fact_v2 (
    run_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    order_side TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    order_timestamp TEXT,
    order_status TEXT NOT NULL,
    order_quantity REAL,
    filled_quantity REAL,
    average_fill_price REAL,
    queue_position REAL,
    matched_volume REAL,
    partial_fill_rule TEXT,
    source_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_version TEXT NOT NULL DEFAULT 'order_fact_v1',
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    raw_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (run_id, order_id, source_id),
    FOREIGN KEY(run_id) REFERENCES backtest_run_v2(run_id)
);

CREATE INDEX IF NOT EXISTS idx_backtest_order_fact_run_date
    ON backtest_order_fact_v2(run_id, trade_date, stock_code, order_side);

CREATE TABLE IF NOT EXISTS backtest_order_fact_coverage_v2 (
    run_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    fetch_status TEXT NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    missing_fields_json TEXT NOT NULL DEFAULT '[]',
    error_message TEXT,
    PRIMARY KEY (run_id, source_id),
    FOREIGN KEY(run_id) REFERENCES backtest_run_v2(run_id)
);

CREATE INDEX IF NOT EXISTS idx_backtest_order_fact_coverage_status
    ON backtest_order_fact_coverage_v2(run_id, fetch_status, source_id);

CREATE TABLE IF NOT EXISTS backtest_equity_curve_v2 (
    run_id TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    portfolio_value REAL NOT NULL,
    cash_value REAL NOT NULL,
    invested_value REAL NOT NULL,
    daily_return_pct REAL NOT NULL,
    actual_price_count INTEGER NOT NULL DEFAULT 0,
    stale_mark_count INTEGER NOT NULL DEFAULT 0,
    delayed_entry_count INTEGER NOT NULL DEFAULT 0,
    unrealized_position_count INTEGER NOT NULL DEFAULT 0,
    quality_status TEXT NOT NULL DEFAULT 'unknown',
    PRIMARY KEY (run_id, trade_date),
    FOREIGN KEY(run_id) REFERENCES backtest_run_v2(run_id)
);

CREATE INDEX IF NOT EXISTS idx_backtest_equity_curve_date
    ON backtest_equity_curve_v2(run_id, trade_date);

-- Versioned, explainable analytics derived from one persisted backtest run.
-- This table never replaces raw daily facts or the execution result tables.
CREATE TABLE IF NOT EXISTS backtest_analytics_v2 (
    analytics_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL UNIQUE,
    analytics_version TEXT NOT NULL,
    summary_json TEXT NOT NULL DEFAULT '{}',
    risk_json TEXT NOT NULL DEFAULT '{}',
    exposure_json TEXT NOT NULL DEFAULT '{}',
    attribution_json TEXT NOT NULL DEFAULT '{}',
    benchmark_json TEXT NOT NULL DEFAULT '{}',
    quality_json TEXT NOT NULL DEFAULT '{}',
    series_json TEXT NOT NULL DEFAULT '{}',
    input_equity_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES backtest_run_v2(run_id)
);

CREATE INDEX IF NOT EXISTS idx_backtest_analytics_run
    ON backtest_analytics_v2(run_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_backtest_analytics_version
    ON backtest_analytics_v2(analytics_version, created_at DESC);

-- Persisted, explainable AI commentary generated from one daily research brief.
-- This is a derived presentation artifact, not a market or scoring fact table.
CREATE TABLE IF NOT EXISTS daily_brief_comment_v2 (
    comment_id TEXT PRIMARY KEY,
    trade_date TEXT NOT NULL,
    domain_id TEXT NOT NULL,
    comment_version TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'success',
    content TEXT NOT NULL,
    sections_json TEXT NOT NULL DEFAULT '{}',
    caption TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    key_slot TEXT NOT NULL DEFAULT '',
    selection_reason TEXT NOT NULL DEFAULT '',
    fallback_used INTEGER NOT NULL DEFAULT 0,
    input_quality_status TEXT NOT NULL,
    source_tables_json TEXT NOT NULL DEFAULT '[]',
    source_dates_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (trade_date, domain_id, comment_version)
);

CREATE INDEX IF NOT EXISTS idx_daily_brief_comment_domain_date
    ON daily_brief_comment_v2(domain_id, trade_date DESC);

-- Persisted, explainable AI review generated from one research event fact snapshot.
-- This is a derived presentation artifact; it never changes event facts or returns.
CREATE TABLE IF NOT EXISTS research_event_ai_report_v2 (
    report_id TEXT PRIMARY KEY,
    research_event_id TEXT NOT NULL,
    report_version TEXT NOT NULL,
    input_signature TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'success',
    content TEXT NOT NULL,
    sections_json TEXT NOT NULL DEFAULT '{}',
    input_quality_status TEXT NOT NULL DEFAULT 'unknown',
    settlement_status TEXT NOT NULL DEFAULT 'pending',
    source_tables_json TEXT NOT NULL DEFAULT '[]',
    source_dates_json TEXT NOT NULL DEFAULT '[]',
    facts_json TEXT NOT NULL DEFAULT '{}',
    caption TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    key_slot TEXT NOT NULL DEFAULT '',
    selection_reason TEXT NOT NULL DEFAULT '',
    fallback_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (research_event_id, report_version, input_signature),
    FOREIGN KEY(research_event_id) REFERENCES research_event_v2(research_event_id)
);

CREATE INDEX IF NOT EXISTS idx_research_event_ai_report_latest
    ON research_event_ai_report_v2(research_event_id, report_version, updated_at DESC);

-- One current human review for each generated report version/signature.
-- Feedback is a derived quality signal and never changes research facts.
CREATE TABLE IF NOT EXISTS research_event_ai_report_feedback_v2 (
    feedback_id TEXT PRIMARY KEY,
    report_id TEXT NOT NULL,
    research_event_id TEXT NOT NULL,
    report_version TEXT NOT NULL,
    input_signature TEXT NOT NULL,
    rating TEXT NOT NULL,
    comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (report_id),
    FOREIGN KEY(report_id) REFERENCES research_event_ai_report_v2(report_id),
    FOREIGN KEY(research_event_id) REFERENCES research_event_v2(research_event_id)
);

CREATE TABLE IF NOT EXISTS standard_object_v2 (
    object_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('industry_segment','product_technology','organization','commodity','financial_asset','economic_variable')),
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    definition TEXT NOT NULL CHECK(length(trim(definition)) > 0),
    identity_hash TEXT NOT NULL UNIQUE,
    identity_json TEXT NOT NULL CHECK(json_valid(identity_json)),
    aliases_json TEXT NOT NULL CHECK(json_valid(aliases_json)),
    evidence_json TEXT NOT NULL CHECK(json_valid(evidence_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS domain_node_binding_v2 (
    binding_id TEXT PRIMARY KEY,
    domain_id TEXT NOT NULL CHECK(length(trim(domain_id)) > 0),
    node_id TEXT NOT NULL CHECK(length(trim(node_id)) > 0),
    object_id TEXT NOT NULL REFERENCES standard_object_v2(object_id) ON DELETE RESTRICT,
    config_hash TEXT NOT NULL,
    research_profile_json TEXT NOT NULL CHECK(json_valid(research_profile_json)),
    reason TEXT NOT NULL CHECK(length(trim(reason)) > 0),
    evidence_json TEXT NOT NULL CHECK(json_valid(evidence_json)),
    created_at TEXT NOT NULL,
    ended_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_domain_node_binding_active
    ON domain_node_binding_v2(domain_id,node_id) WHERE ended_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_domain_node_binding_object
    ON domain_node_binding_v2(object_id);

CREATE TABLE IF NOT EXISTS object_identity_resolution_v2 (
    resolution_id TEXT PRIMARY KEY,
    domain_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    catalog_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running','succeeded','ambiguous','failed')),
    owner TEXT NOT NULL,
    claimed_at TEXT NOT NULL,
    finished_at TEXT,
    request_json TEXT NOT NULL CHECK(json_valid(request_json)),
    answer_json TEXT NOT NULL CHECK(json_valid(answer_json)),
    raw_answer TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    task_run_id INTEGER,
    object_id TEXT REFERENCES standard_object_v2(object_id) ON DELETE RESTRICT,
    attempt_count INTEGER NOT NULL CHECK(attempt_count > 0),
    UNIQUE(input_hash,catalog_hash)
);

-- Only fully validated profile snapshots are committed; older versions remain immutable.
CREATE TABLE IF NOT EXISTS news_navigation_research_v2 (
    research_id TEXT PRIMARY KEY,
    news_id TEXT NOT NULL,
    object_id TEXT NOT NULL,
    input_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running','succeeded','failed')),
    owner TEXT NOT NULL,
    claimed_at REAL NOT NULL,
    decided_at REAL,
    answer TEXT NOT NULL DEFAULT '',
    answer_hash TEXT NOT NULL DEFAULT '',
    attempts_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS news_navigation_job_v2 (
    job_id TEXT PRIMARY KEY,
    news_id TEXT NOT NULL,
    run_key TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    packet_json TEXT NOT NULL,
    packet_hash TEXT NOT NULL,
    bindings_json TEXT NOT NULL,
    bindings_hash TEXT NOT NULL,
    contract_version TEXT NOT NULL,
    prompt TEXT NOT NULL,
    created_at REAL NOT NULL,
    decided_at REAL,
    status TEXT NOT NULL CHECK(status IN ('running','succeeded','failed')),
    raw_answer TEXT NOT NULL DEFAULT '',
    answer_hash TEXT NOT NULL DEFAULT '',
    attempts_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS news_navigation_pair_v2 (
    news_id TEXT NOT NULL,
    object_id TEXT NOT NULL,
    job_id TEXT NOT NULL REFERENCES news_navigation_job_v2(job_id),
    label TEXT NOT NULL,
    PRIMARY KEY(news_id,object_id)
);
CREATE TABLE IF NOT EXISTS news_navigation_lease_v2 (
    news_id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    claimed_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS object_navigation_card_v2 (
    card_key TEXT PRIMARY KEY,
    object_id TEXT NOT NULL,
    profile_version INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    contract_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running','succeeded','failed')),
    owner TEXT NOT NULL,
    claimed_at TEXT NOT NULL,
    raw_answer TEXT NOT NULL DEFAULT '',
    attempts_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS object_profile_snapshot_v2 (
    object_id TEXT NOT NULL REFERENCES standard_object_v2(object_id) ON DELETE RESTRICT,
    version INTEGER NOT NULL CHECK(version > 0),
    profile_hash TEXT NOT NULL,
    content_json TEXT NOT NULL CHECK(json_valid(content_json)),
    created_at TEXT NOT NULL,
    PRIMARY KEY(object_id,version)
);

-- Published graph + exact profile versions form one immutable execution scope.
CREATE TABLE IF NOT EXISTS matching_network_snapshot_v2 (
    revision INTEGER PRIMARY KEY AUTOINCREMENT,
    network_id TEXT NOT NULL UNIQUE,
    payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS object_facet_embedding_v2 (
    facet_hash TEXT NOT NULL,
    model_revision TEXT NOT NULL,
    vector_json TEXT NOT NULL CHECK(json_valid(vector_json)),
    created_at TEXT NOT NULL,
    PRIMARY KEY(facet_hash,model_revision)
);

CREATE TABLE IF NOT EXISTS object_profile_build_v2 (
    build_id TEXT PRIMARY KEY,
    object_id TEXT NOT NULL REFERENCES standard_object_v2(object_id) ON DELETE RESTRICT,
    input_hash TEXT NOT NULL,
    request_json TEXT NOT NULL CHECK(json_valid(request_json)),
    answer_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(answer_json)),
    raw_answer TEXT NOT NULL DEFAULT '',
    task_run_id INTEGER,
    owner TEXT NOT NULL,
    claimed_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK(status IN ('running','succeeded','failed')),
    error TEXT NOT NULL DEFAULT '',
    profile_version INTEGER,
    UNIQUE(object_id,input_hash)
);

-- Successful pair extractions survive publication, index and provider failures.
CREATE TABLE IF NOT EXISTS object_relation_build_v2 (
    input_hash TEXT PRIMARY KEY,
    request_json TEXT NOT NULL CHECK(json_valid(request_json)),
    answer_json TEXT CHECK(answer_json IS NULL OR json_valid(answer_json)),
    raw_answer TEXT NOT NULL DEFAULT '',
    task_run_id INTEGER,
    owner TEXT NOT NULL,
    claimed_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running','succeeded','failed')),
    error TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_research_event_ai_report_feedback_event
    ON research_event_ai_report_feedback_v2(research_event_id, updated_at DESC);

-- Keep frozen negative decisions after unmatched source expiration, like the match ledger.
CREATE TABLE IF NOT EXISTS market_driver_reading_v2 (
    reading_id TEXT PRIMARY KEY,
    news_id TEXT NOT NULL,
    driver_object_id TEXT NOT NULL REFERENCES standard_object_v2(object_id),
    driver_key TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed')),
    input_hash TEXT NOT NULL,
    input_json TEXT NOT NULL CHECK(json_valid(input_json)),
    created_at REAL NOT NULL,
    owner TEXT,
    lease_until REAL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    history_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(history_json)),
    raw_answer TEXT,
    answer_json TEXT,
    model TEXT,
    error TEXT,
    decided_at REAL,
    published_at REAL NOT NULL,
    UNIQUE(news_id,driver_object_id)
);

CREATE TABLE IF NOT EXISTS news_event_profile_v2 (
    news_id TEXT PRIMARY KEY REFERENCES news_policy_raw_v2(news_id) ON DELETE CASCADE,
    input_hash TEXT NOT NULL,
    material_json TEXT NOT NULL CHECK(json_valid(material_json)),
    request_json TEXT NOT NULL CHECK(json_valid(request_json)),
    prompt_version TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    prompt_text TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed')),
    created_at REAL NOT NULL,
    owner TEXT,
    lease_until REAL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    history_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(history_json)),
    raw_answer TEXT,
    profile_json TEXT,
    model TEXT,
    error TEXT,
    decided_at REAL
);

CREATE TABLE IF NOT EXISTS news_screening_task_v2 (
    task_key TEXT PRIMARY KEY,
    news_id TEXT NOT NULL REFERENCES news_policy_raw_v2(news_id) ON DELETE CASCADE,
    payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
    status TEXT NOT NULL CHECK(status IN ('queued','running','success','failed')),
    owner TEXT,
    lease_until REAL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    history_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(history_json)),
    raw_answer TEXT,
    output_json TEXT,
    error TEXT,
    created_at REAL NOT NULL,
    decided_at REAL
);
CREATE INDEX IF NOT EXISTS idx_news_screening_task_source ON news_screening_task_v2(news_id);

CREATE TABLE IF NOT EXISTS news_screening_call_v2 (
    call_id TEXT PRIMARY KEY,
    news_id TEXT NOT NULL REFERENCES news_policy_raw_v2(news_id) ON DELETE CASCADE,
    input_hash TEXT NOT NULL,
    input_json TEXT NOT NULL CHECK(json_valid(input_json)),
    status TEXT NOT NULL CHECK(status IN ('running','succeeded','failed')),
    result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json)),
    error TEXT,
    started_at REAL NOT NULL,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS idx_news_screening_call_source ON news_screening_call_v2(news_id,started_at);

CREATE TABLE IF NOT EXISTS news_screening_run_v2 (
    run_key TEXT PRIMARY KEY,
    news_id TEXT NOT NULL REFERENCES news_policy_raw_v2(news_id) ON DELETE CASCADE,
    input_json TEXT NOT NULL CHECK(json_valid(input_json)),
    status TEXT NOT NULL CHECK(status IN ('pending','complete','no_entry')),
    result_json TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    completed_at REAL
);
CREATE INDEX IF NOT EXISTS idx_news_screening_run_source ON news_screening_run_v2(news_id);

CREATE TABLE IF NOT EXISTS news_driver_eligibility_v2 (
    news_id TEXT PRIMARY KEY REFERENCES news_policy_raw_v2(news_id) ON DELETE CASCADE,
    input_hash TEXT NOT NULL,
    input_json TEXT NOT NULL CHECK(json_valid(input_json)),
    status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed')),
    created_at REAL NOT NULL,
    owner TEXT,
    lease_until REAL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    history_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(history_json)),
    raw_answer TEXT,
    answer_json TEXT CHECK(answer_json IS NULL OR json_valid(answer_json)),
    model TEXT,
    error TEXT,
    decided_at REAL
);

CREATE TABLE IF NOT EXISTS news_routing_scope_v2 (
    route_key TEXT PRIMARY KEY,
    news_id TEXT NOT NULL REFERENCES news_policy_raw_v2(news_id) ON DELETE CASCADE,
    input_json TEXT NOT NULL CHECK(json_valid(input_json)),
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_news_routing_news ON news_routing_scope_v2(news_id,created_at);

CREATE TABLE IF NOT EXISTS news_screening_consumption_v2 (
    receipt_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key TEXT NOT NULL REFERENCES news_screening_run_v2(run_key) ON DELETE CASCADE,
    state_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','complete')),
    result_json TEXT NOT NULL CHECK(json_valid(result_json)),
    created_at REAL NOT NULL,
    UNIQUE(run_key,state_hash)
);
CREATE INDEX IF NOT EXISTS idx_news_consumption_run ON news_screening_consumption_v2(run_key,receipt_id DESC);

CREATE TABLE IF NOT EXISTS news_screening_supersession_v2 (
    run_key TEXT PRIMARY KEY REFERENCES news_screening_run_v2(run_key) ON DELETE CASCADE,
    replacement_key TEXT NOT NULL REFERENCES news_screening_run_v2(run_key) ON DELETE CASCADE,
    old_run_hash TEXT NOT NULL,
    replacement_state_hash TEXT NOT NULL,
    created_at REAL NOT NULL,
    CHECK(run_key <> replacement_key)
);

-- ============================================================================
-- Quant Studio Core Metadata Tables (Phase Q1-Q2, ADR-16 / ADR-17 / ADR-18 / ADR-19)
-- Lightweight metadata, immutable versions, evaluation summaries, and audit ledgers.
-- Large panels, factor matrices, and trade/position logs reside in quant_lake/ Parquet.
-- ============================================================================

CREATE TABLE IF NOT EXISTS quant_universe_v1 (
    universe_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL CHECK(source_type IN ('builtin_index','eastmoney_board','domain','research_event','custom_list')),
    source_ref_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(source_ref_json)),
    symbols_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(symbols_json)),
    symbol_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_universe_source_type
    ON quant_universe_v1(source_type, updated_at DESC);

CREATE TABLE IF NOT EXISTS quant_factor_v1 (
    factor_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'custom',
    compute_mode TEXT NOT NULL CHECK(compute_mode IN ('qdc_native','dsl','python_code','external_parquet','serendipity_template')),
    input_freq TEXT NOT NULL DEFAULT '1d',
    asset_scope TEXT NOT NULL DEFAULT 'cn_stock',
    output_granularity TEXT NOT NULL DEFAULT 'cross_sectional' CHECK(output_granularity IN ('cross_sectional','sector','market_timing')),
    source_kind TEXT NOT NULL DEFAULT 'in_house' CHECK(source_kind IN ('paid_vendor','academic_paper','broker_report','qdc_native','in_house')),
    source_metadata_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(source_metadata_json)),
    hypothesis TEXT NOT NULL DEFAULT '',
    direction INTEGER NOT NULL DEFAULT 1 CHECK(direction IN (-1, 1)),
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','testing','validated','production_paper','deprecated')),
    active_version TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_factor_status_cat
    ON quant_factor_v1(status, category, updated_at DESC);

CREATE TABLE IF NOT EXISTS quant_factor_version_v1 (
    factor_id TEXT NOT NULL REFERENCES quant_factor_v1(factor_id) ON DELETE CASCADE,
    version TEXT NOT NULL,
    code_or_expr TEXT NOT NULL DEFAULT '',
    code_sha256 TEXT NOT NULL,
    params_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(params_json)),
    parquet_rel_path TEXT,
    audit_status TEXT NOT NULL DEFAULT 'pending' CHECK(audit_status IN ('pending','passed','warning','blocked')),
    lookahead_passed INTEGER NOT NULL DEFAULT 0 CHECK(lookahead_passed IN (0, 1)),
    audit_report_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(audit_report_json)),
    created_at TEXT NOT NULL,
    PRIMARY KEY (factor_id, version)
);
CREATE INDEX IF NOT EXISTS idx_quant_factor_version_sha
    ON quant_factor_version_v1(factor_id, code_sha256);

CREATE TABLE IF NOT EXISTS quant_preprocess_template_v1 (
    template_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    config_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(config_json)),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK(is_default IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quant_factor_eval_run_v1 (
    eval_run_id TEXT PRIMARY KEY,
    factor_id TEXT NOT NULL REFERENCES quant_factor_v1(factor_id) ON DELETE CASCADE,
    factor_version TEXT NOT NULL,
    universe_id TEXT NOT NULL DEFAULT 'ALL_A',
    template_id TEXT,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    trading_days INTEGER NOT NULL DEFAULT 0,
    sample_adequacy TEXT NOT NULL DEFAULT 'short_sample_prototype' CHECK(sample_adequacy IN ('sufficient','limited_warning','short_sample_prototype')),
    ic_mean REAL,
    rank_ic_mean REAL,
    rank_icir REAL,
    nw_t_stat REAL,
    nw_p_value REAL,
    monotonicity_score REAL,
    top_turnover_mean REAL,
    summary_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(summary_json)),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_factor_eval_factor_time
    ON quant_factor_eval_run_v1(factor_id, factor_version, created_at DESC);

CREATE TABLE IF NOT EXISTS quant_strategy_v1 (
    strategy_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    strategy_kind TEXT NOT NULL DEFAULT 'declarative' CHECK(strategy_kind IN ('declarative','python_event','multi_pod')),
    asset_scope TEXT NOT NULL DEFAULT 'cn_stock',
    source_kind TEXT NOT NULL DEFAULT 'in_house' CHECK(source_kind IN ('paid_vendor','academic_paper','broker_report','in_house')),
    source_metadata_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(source_metadata_json)),
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','testing','validated','production_paper','deprecated')),
    active_version TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_strategy_status
    ON quant_strategy_v1(status, updated_at DESC);

CREATE TABLE IF NOT EXISTS quant_strategy_version_v1 (
    strategy_id TEXT NOT NULL REFERENCES quant_strategy_v1(strategy_id) ON DELETE CASCADE,
    version TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(config_json)),
    config_sha256 TEXT NOT NULL,
    upstream_factors_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(upstream_factors_json)),
    created_at TEXT NOT NULL,
    PRIMARY KEY (strategy_id, version)
);

CREATE TABLE IF NOT EXISTS quant_backtest_run_v1 (
    run_id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL REFERENCES quant_strategy_v1(strategy_id) ON DELETE CASCADE,
    strategy_version TEXT NOT NULL,
    engine_type TEXT NOT NULL CHECK(engine_type IN ('vectorized','event_astock')),
    universe_id TEXT NOT NULL DEFAULT 'ALL_A',
    benchmark_code TEXT NOT NULL DEFAULT '000300.XSHG',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    trading_days INTEGER NOT NULL DEFAULT 0,
    sample_adequacy TEXT NOT NULL DEFAULT 'short_sample_prototype' CHECK(sample_adequacy IN ('sufficient','limited_warning','short_sample_prototype')),
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','succeeded','failed')),
    kpi_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(kpi_json)),
    lake_run_rel_dir TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_quant_backtest_strategy_time
    ON quant_backtest_run_v1(strategy_id, strategy_version, created_at DESC);

CREATE TABLE IF NOT EXISTS quant_trial_ledger_v1 (
    trial_id TEXT PRIMARY KEY,
    strategy_family_id TEXT NOT NULL,
    run_id TEXT,
    eval_run_id TEXT,
    trial_kind TEXT NOT NULL DEFAULT 'backtest' CHECK(trial_kind IN ('backtest','factor_eval','param_sweep')),
    params_hash TEXT NOT NULL,
    sharpe_annual REAL,
    returns_skew REAL,
    returns_kurtosis REAL,
    trading_days INTEGER NOT NULL DEFAULT 0,
    sample_adequacy TEXT NOT NULL DEFAULT 'short_sample_prototype',
    dsr_probability REAL,
    meta_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(meta_json)),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_trial_family_time
    ON quant_trial_ledger_v1(strategy_family_id, created_at DESC);

CREATE TRIGGER IF NOT EXISTS trg_quant_trial_ledger_no_delete
BEFORE DELETE ON quant_trial_ledger_v1
BEGIN
    SELECT RAISE(ABORT, 'quant_trial_ledger_v1 is immutable and rows cannot be deleted');
END;

CREATE TABLE IF NOT EXISTS quant_lineage_edge_v1 (
    edge_id TEXT PRIMARY KEY,
    upstream_kind TEXT NOT NULL,
    upstream_id TEXT NOT NULL,
    upstream_version TEXT NOT NULL DEFAULT '',
    downstream_kind TEXT NOT NULL,
    downstream_id TEXT NOT NULL,
    downstream_version TEXT NOT NULL DEFAULT '',
    relation_type TEXT NOT NULL DEFAULT 'uses',
    meta_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(meta_json)),
    created_at TEXT NOT NULL,
    UNIQUE(upstream_kind, upstream_id, upstream_version, downstream_kind, downstream_id, downstream_version, relation_type)
);
CREATE INDEX IF NOT EXISTS idx_quant_lineage_upstream
    ON quant_lineage_edge_v1(upstream_kind, upstream_id, upstream_version);
CREATE INDEX IF NOT EXISTS idx_quant_lineage_downstream
    ON quant_lineage_edge_v1(downstream_kind, downstream_id, downstream_version);

-- ---------------------------------------------------------------------------
-- Quant Studio Q3D: EOD Manual Paper Trading Tables (Zero Auto-Order)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS quant_paper_portfolio_v1 (
    portfolio_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    strategy_version TEXT NOT NULL DEFAULT 'v1',
    universe_id TEXT NOT NULL DEFAULT 'HS300',
    benchmark_code TEXT NOT NULL DEFAULT '000300.XSHG',
    initial_capital REAL NOT NULL DEFAULT 1000000.0,
    cash REAL NOT NULL DEFAULT 1000000.0,
    latest_equity REAL NOT NULL DEFAULT 1000000.0,
    latest_nav REAL NOT NULL DEFAULT 1.0,
    latest_trade_day TEXT,
    execution_price_mode TEXT NOT NULL DEFAULT 'next_open' CHECK(execution_price_mode IN ('next_open','vwap','close')),
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','paused','archived')),
    config_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(config_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_paper_portfolio_status
    ON quant_paper_portfolio_v1(status, updated_at DESC);

CREATE TABLE IF NOT EXISTS quant_paper_nav_v1 (
    portfolio_id TEXT NOT NULL REFERENCES quant_paper_portfolio_v1(portfolio_id) ON DELETE CASCADE,
    trade_day TEXT NOT NULL,
    equity REAL NOT NULL,
    cash REAL NOT NULL,
    nav REAL NOT NULL,
    daily_return REAL NOT NULL DEFAULT 0.0,
    benchmark_nav REAL NOT NULL DEFAULT 1.0,
    theoretical_nav REAL NOT NULL DEFAULT 1.0,
    implementation_shortfall_bps REAL NOT NULL DEFAULT 0.0,
    holding_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    PRIMARY KEY (portfolio_id, trade_day)
);

CREATE TABLE IF NOT EXISTS quant_paper_position_v1 (
    portfolio_id TEXT NOT NULL REFERENCES quant_paper_portfolio_v1(portfolio_id) ON DELETE CASCADE,
    trade_day TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    total_shares INTEGER NOT NULL,
    sellable_shares INTEGER NOT NULL,
    avg_cost REAL NOT NULL DEFAULT 0.0,
    last_price REAL NOT NULL DEFAULT 0.0,
    market_value REAL NOT NULL DEFAULT 0.0,
    weight REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (portfolio_id, trade_day, instrument_id)
);

CREATE TABLE IF NOT EXISTS quant_paper_order_v1 (
    order_id TEXT PRIMARY KEY,
    portfolio_id TEXT NOT NULL REFERENCES quant_paper_portfolio_v1(portfolio_id) ON DELETE CASCADE,
    signal_day TEXT NOT NULL,
    exec_day TEXT,
    instrument_id TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('buy','sell','rebalance')),
    target_weight REAL,
    requested_qty REAL NOT NULL DEFAULT 0.0,
    filled_qty REAL NOT NULL DEFAULT 0.0,
    fill_price REAL NOT NULL DEFAULT 0.0,
    gross_amount REAL NOT NULL DEFAULT 0.0,
    commission REAL NOT NULL DEFAULT 0.0,
    stamp_duty REAL NOT NULL DEFAULT 0.0,
    transfer_fee REAL NOT NULL DEFAULT 0.0,
    slippage_cost REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'pending_next_day' CHECK(status IN ('pending_next_day','filled','partially_filled','blocked','cancelled')),
    block_reason TEXT,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_paper_order_port_status
    ON quant_paper_order_v1(portfolio_id, status, signal_day DESC);

-- ---------------------------------------------------------------------------
-- Quant Studio Q4A: Anti-Leakage ML/DL Model Registry & Training Runs
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS quant_ml_model_v1 (
    model_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    model_family TEXT NOT NULL CHECK(model_family IN ('ridge','lasso','elasticnet','lightgbm_reg','lightgbm_binary','lightgbm_lambdarank','mlp','gru','transformer','industry_gat')),
    active_version TEXT NOT NULL DEFAULT 'v1',
    feature_ids_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(feature_ids_json)),
    target_horizon INTEGER NOT NULL DEFAULT 5,
    sample_adequacy TEXT NOT NULL DEFAULT 'short_sample_prototype',
    not_for_live_paper INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'prototype' CHECK(status IN ('prototype','validated','deprecated')),
    meta_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(meta_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quant_ml_train_run_v1 (
    train_run_id TEXT PRIMARY KEY,
    model_id TEXT NOT NULL REFERENCES quant_ml_model_v1(model_id) ON DELETE CASCADE,
    model_version TEXT NOT NULL DEFAULT 'v1',
    device TEXT NOT NULL DEFAULT 'cpu',
    trading_days INTEGER NOT NULL DEFAULT 0,
    fold_count INTEGER NOT NULL DEFAULT 0,
    oos_rank_ic REAL,
    oos_rank_icir REAL,
    peak_vram_mb REAL,
    pred_parquet_rel_path TEXT,
    shap_summary_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(shap_summary_json)),
    metrics_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metrics_json)),
    sample_adequacy TEXT NOT NULL DEFAULT 'short_sample_prototype',
    not_for_live_paper INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'succeeded' CHECK(status IN ('queued','running','succeeded','failed','cancelled')),
    created_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_quant_ml_train_model_time
    ON quant_ml_train_run_v1(model_id, created_at DESC);

-- Package Q4C: Constrained GP Symbolic Factor Mining & Multi-Pod Composition
CREATE TABLE IF NOT EXISTS quant_gp_job_v1 (
    job_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    universe_id TEXT NOT NULL DEFAULT 'ALL_A',
    config_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(config_json)),
    candidates_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(candidates_json)),
    generations_completed INTEGER NOT NULL DEFAULT 0,
    total_evaluated INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'completed' CHECK(status IN ('queued','running','completed','failed')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_gp_job_created
    ON quant_gp_job_v1(created_at DESC);

CREATE TABLE IF NOT EXISTS quant_multipod_v1 (
    multipod_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    allocation_method TEXT NOT NULL CHECK(allocation_method IN ('fixed','inv_volatility','risk_parity','max_diversification')),
    run_ids_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(run_ids_json)),
    weights_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(weights_json)),
    corr_matrix_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(corr_matrix_json)),
    dd_control_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(dd_control_json)),
    kpis_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(kpis_json)),
    curve_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(curve_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_multipod_created
    ON quant_multipod_v1(created_at DESC);

-- ---------------------------------------------------------------------------
-- Package Q6A: Controlled Quant AI Copilot Audit & Alpha-Evolve Sessions (ADR-20)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS quant_copilot_run_v1 (
    run_id TEXT PRIMARY KEY,
    task_type TEXT NOT NULL CHECK(task_type IN ('paper_to_factor','postmortem','bl_views_draft','alpha_evolve')),
    provider TEXT NOT NULL DEFAULT 'deepseek',
    model TEXT NOT NULL DEFAULT '',
    slot_index INTEGER,
    confirm_paid_llm INTEGER NOT NULL DEFAULT 0 CHECK(confirm_paid_llm IN (0, 1)),
    is_mock INTEGER NOT NULL DEFAULT 0 CHECK(is_mock IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'succeeded' CHECK(status IN ('succeeded','failed','blocked')),
    repair_rounds INTEGER NOT NULL DEFAULT 0,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL NOT NULL DEFAULT 0.0,
    request_summary_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(request_summary_json)),
    response_summary_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(response_summary_json)),
    attempts_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(attempts_json)),
    error_message TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_copilot_run_task_time
    ON quant_copilot_run_v1(task_type, created_at DESC);

CREATE TABLE IF NOT EXISTS quant_alpha_evolve_session_v1 (
    session_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    research_goal TEXT NOT NULL DEFAULT '',
    initial_hypothesis TEXT NOT NULL DEFAULT '',
    universe_id TEXT NOT NULL DEFAULT 'ALL_A',
    strategy_family_id TEXT NOT NULL DEFAULT 'alpha_evolve',
    max_rounds INTEGER NOT NULL DEFAULT 5 CHECK(max_rounds >= 1 AND max_rounds <= 5),
    current_round INTEGER NOT NULL DEFAULT 0,
    total_trials INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','completed','archived')),
    config_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(config_json)),
    rounds_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(rounds_json)),
    candidates_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(candidates_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quant_alpha_evolve_updated
    ON quant_alpha_evolve_session_v1(updated_at DESC);

-- ---------------------------------------------------------------------------
-- Package W0: Personal Watchlist Pool (Workbench Command Center)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_watchlist_item_v1 (
    item_id TEXT PRIMARY KEY,
    group_name TEXT NOT NULL DEFAULT '核心关注',
    stock_code TEXT NOT NULL,
    stock_name TEXT,
    note TEXT NOT NULL DEFAULT '',
    pinned INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(group_name, stock_code)
);
CREATE INDEX IF NOT EXISTS idx_user_watchlist_group_sort
    ON user_watchlist_item_v1(group_name, pinned DESC, sort_order ASC, updated_at DESC);

-- ---------------------------------------------------------------------------
-- Package E0: Personal Research Notes & External Signal Links (Glass-Box Base)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_research_note_v1 (
    subject_type TEXT NOT NULL CHECK(subject_type IN ('domain','chain_node','standard_object','stock','research_event')),
    subject_key TEXT NOT NULL,
    note_markdown TEXT NOT NULL DEFAULT '',
    thesis_json TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (subject_type, subject_key)
);

CREATE TABLE IF NOT EXISTS user_catalyst_event_v1 (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_date TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL CHECK(category IN ('custom','conference','survey','product','policy','other')),
    symbol TEXT,
    domain_id TEXT,
    importance TEXT NOT NULL DEFAULT 'normal' CHECK(importance IN ('high','normal','low')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_user_catalyst_event_date
    ON user_catalyst_event_v1(event_date ASC, event_id ASC);

CREATE TABLE IF NOT EXISTS user_external_signal_link_v1 (
    link_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_type TEXT NOT NULL CHECK(subject_type IN ('domain','chain_node','standard_object','stock','research_event')),
    subject_key TEXT NOT NULL,
    source_category TEXT NOT NULL CHECK(source_category IN ('commodity','shipping_energy','us_equity','hk_ccass','tariff_sanction','macro_rate')),
    source_key TEXT NOT NULL,
    display_label TEXT NOT NULL,
    rationale_note TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (subject_type, subject_key, source_category, source_key)
);
CREATE INDEX IF NOT EXISTS idx_user_external_signal_subject
    ON user_external_signal_link_v1(subject_type, subject_key, sort_order ASC, link_id ASC);

-- ---------------------------------------------------------------------------
-- Package C1: Universal Multi-Asset Compare Saved Presets
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_compare_preset_v1 (
    preset_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    symbols_json TEXT NOT NULL DEFAULT '[]',
    metrics_json TEXT NOT NULL DEFAULT '[]',
    config_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_user_compare_preset_updated
    ON user_compare_preset_v1(updated_at DESC, preset_id DESC);

-- ---------------------------------------------------------------------------
-- Package V1: Pro Charting User Drawings & Annotations
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_chart_drawing_v1 (
    drawing_id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    period TEXT NOT NULL DEFAULT '1d',
    drawing_type TEXT NOT NULL CHECK(drawing_type IN ('hline','trendline','price_note')),
    label TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#f59e0b',
    line_style TEXT NOT NULL DEFAULT 'solid' CHECK(line_style IN ('solid','dashed','dotted')),
    points_json TEXT NOT NULL,
    visible INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_user_chart_drawing_symbol_period
    ON user_chart_drawing_v1(symbol, period, drawing_id ASC);
