"""Unified incremental QDC -> qdc_market.sqlite sync orchestrator (compatibility facade).

Implementation is modularized under ``app.platform_data.sync.*`` by QDC domain.
This module re-exports all public and internal symbols for 100% backwards compatibility.
"""
from __future__ import annotations

from app.platform_data.sync.boards_and_industry import _sync_board_industry
from app.platform_data.sync.common import (
    QdcMarketSyncSettings,
    SHANGHAI_TZ,
    _check_domain_partitions_unchanged,
    _checked_source_file,
    _clean_float,
    _clean_int_flag,
    _clean_nonneg_float,
    _clean_text,
    _finalize_publication,
    _is_a_share_identity,
    _iso_day,
    _list_monthly_parquets,
    _load_identity_maps,
    _read_parquet_verified,
    _record_partition_states,
    _resolve_symbol_filter,
    _scope_key,
    _stat_and_hash,
    _ts_ms_to_shanghai_day,
    default_qdc_root,
)
from app.platform_data.sync.identity_and_ref import _sync_identity_calendar, _sync_reference_events
from app.platform_data.sync.overseas_macro import _sync_overseas_macro
from app.platform_data.sync.prices_and_limits import _sync_index_daily, _sync_limit_status, _sync_stock_daily
from app.platform_data.sync.runner import run_qdc_platform_sync, sync_qdc_market
from app.platform_data.sync.valuation_and_financial import _sync_financial_current, _sync_valuation_mainflow

__all__ = [
    "QdcMarketSyncSettings",
    "SHANGHAI_TZ",
    "default_qdc_root",
    "run_qdc_platform_sync",
    "sync_qdc_market",
]
