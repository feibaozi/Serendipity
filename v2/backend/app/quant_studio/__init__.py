"""Serendipity V2 Quant Studio (Phase Q1+): PIT data lake, factor factory, evaluation & backtesting."""
from __future__ import annotations

from app.quant_studio.config import (
    BROAD_INDEX_SPECS,
    QuantStudioConfig,
    get_quant_config,
    is_a_share_instrument,
    normalize_instrument_id,
    utc_now_iso,
)
from app.quant_studio.contracts import (
    AssetClass,
    BlockedOrder,
    DataFreq,
    DataPanelProvider,
    ExecutionContext,
    ExecutionModel,
    FactorComputeMode,
    FactorLifecycleStatus,
    FactorOutputGranularity,
    FactorSourceKind,
    FactorSpec,
    OrderFill,
    SampleAdequacyLevel,
    StrategyContract,
    TargetIntent,
    classify_sample_adequacy,
)

__all__ = [
    "AssetClass",
    "BROAD_INDEX_SPECS",
    "BlockedOrder",
    "DataFreq",
    "DataPanelProvider",
    "ExecutionContext",
    "ExecutionModel",
    "FactorComputeMode",
    "FactorLifecycleStatus",
    "FactorOutputGranularity",
    "FactorSourceKind",
    "FactorSpec",
    "OrderFill",
    "QuantStudioConfig",
    "SampleAdequacyLevel",
    "StrategyContract",
    "TargetIntent",
    "classify_sample_adequacy",
    "get_quant_config",
    "is_a_share_instrument",
    "normalize_instrument_id",
    "utc_now_iso",
]
