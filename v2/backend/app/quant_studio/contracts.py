"""Four future-proof abstraction contracts for Quant Studio (Q1-Q5 multi-freq & multi-asset).

1. ``DataPanelProvider``: unified ``(trade_day/ts, asset_class, instrument_id)`` data gateway.
2. ``FactorSpec``: declarative metadata for all 5 factor intake modes and frequencies.
3. ``StrategyContract`` & ``TargetIntent``: uniform target portfolio/order intent interface.
4. ``ExecutionModel``: pluggable asset-class market microstructure & fill simulator.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class AssetClass(str, Enum):
    CN_STOCK = "cn_stock"
    CN_ETF = "cn_etf"
    CN_CB = "cn_cb"
    CN_INDEX = "cn_index"
    CN_FUTURE = "cn_future"
    CN_OPTION = "cn_option"


class DataFreq(str, Enum):
    D1 = "1d"
    M5 = "5m"
    M1 = "1m"
    M1_TO_D1 = "1m_to_1d"
    EVENT = "event"
    MACRO = "macro"


class FactorComputeMode(str, Enum):
    QDC_NATIVE = "qdc_native"
    DSL = "dsl"
    PYTHON_CODE = "python_code"
    EXTERNAL_PARQUET = "external_parquet"
    SERENDIPITY_TEMPLATE = "serendipity_template"


class FactorOutputGranularity(str, Enum):
    CROSS_SECTIONAL = "cross_sectional"
    SECTOR = "sector"
    MARKET_TIMING = "market_timing"


class FactorSourceKind(str, Enum):
    PAID_VENDOR = "paid_vendor"
    ACADEMIC_PAPER = "academic_paper"
    BROKER_REPORT = "broker_report"
    QDC_NATIVE = "qdc_native"
    IN_HOUSE = "in_house"


class FactorLifecycleStatus(str, Enum):
    DRAFT = "draft"
    TESTING = "testing"
    VALIDATED = "validated"
    PRODUCTION_PAPER = "production_paper"
    DEPRECATED = "deprecated"


class SampleAdequacyLevel(str, Enum):
    SUFFICIENT = "sufficient"
    LIMITED_WARNING = "limited_warning"
    SHORT_SAMPLE_PROTOTYPE = "short_sample_prototype"


def classify_sample_adequacy(trading_days: int) -> dict[str, Any]:
    """ADR-19 Sample-Adequacy Guard classification.

    - ``< 250`` trading days: ``short_sample_prototype`` (prototype verification only).
    - ``250 <= trading_days < 750``: ``limited_warning`` (single-cycle sample warning).
    - ``>= 750``: ``sufficient`` (multi-cycle statistically adequate sample).
    """
    days = max(0, int(trading_days))
    if days < 250:
        return {
            "level": SampleAdequacyLevel.SHORT_SAMPLE_PROTOTYPE.value,
            "trading_days": days,
            "badge": "短样本原型验证",
            "ml_live_allowed": False,
            "warning": (
                f"当前有效样本仅 {days} 个交易日（< 250 日），仅适用于原型联调与口径核验，"
                "不具备跨牛熊统计显著性；补齐多年 QDC 日频年卷后将自动解锁完整评级。"
            ),
        }
    if days < 750:
        return {
            "level": SampleAdequacyLevel.LIMITED_WARNING.value,
            "trading_days": days,
            "badge": "单周期样本警示",
            "ml_live_allowed": True,
            "warning": (
                f"当前有效样本 {days} 个交易日（250–749 日），仅覆盖约 1–3 年周期，"
                "建议谨慎评估跨风格切换稳健性。"
            ),
        }
    return {
        "level": SampleAdequacyLevel.SUFFICIENT.value,
        "trading_days": days,
        "badge": "跨周期充足样本",
        "ml_live_allowed": True,
        "warning": None,
    }


class FactorSpec(BaseModel):
    """Contract #2: Unified factor specification across 5 intake modes and multi-freq/multi-asset."""

    model_config = ConfigDict(extra="allow")

    factor_id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=256)
    category: str = Field(default="custom")
    compute_mode: FactorComputeMode
    input_freq: DataFreq = Field(default=DataFreq.D1)
    asset_scope: AssetClass = Field(default=AssetClass.CN_STOCK)
    output_granularity: FactorOutputGranularity = Field(
        default=FactorOutputGranularity.CROSS_SECTIONAL
    )
    source_kind: FactorSourceKind = Field(default=FactorSourceKind.IN_HOUSE)
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    hypothesis: str = Field(default="")
    code_or_expr: str = Field(default="")
    params: dict[str, Any] = Field(default_factory=dict)
    direction: int = Field(default=1)
    status: FactorLifecycleStatus = Field(default=FactorLifecycleStatus.DRAFT)


class TargetIntent(BaseModel):
    """Contract #3 payload: Standard target position/order intent emitted by any strategy."""

    model_config = ConfigDict(extra="forbid")

    trade_day: str
    asset_class: AssetClass = Field(default=AssetClass.CN_STOCK)
    instrument_id: str
    target_weight: float | None = None
    target_qty: float | None = None
    side: str = Field(default="rebalance")  # buy | sell | rebalance | close
    order_type: str = Field(default="next_open")  # next_open | vwap | close | limit
    urgency: str = Field(default="normal")  # low | normal | high
    reason: str = Field(default="")
    metadata: dict[str, Any] = Field(default_factory=dict)


class OrderFill(BaseModel):
    """Executed order fill emitted by an ExecutionModel."""

    model_config = ConfigDict(extra="allow")

    trade_day: str
    asset_class: AssetClass = Field(default=AssetClass.CN_STOCK)
    instrument_id: str
    side: str  # buy | sell
    filled_qty: float
    fill_price: float
    gross_amount: float
    commission: float = 0.0
    stamp_duty: float = 0.0
    transfer_fee: float = 0.0
    slippage_cost: float = 0.0
    reason: str = ""


class BlockedOrder(BaseModel):
    """Audit record for an order rejected or partially clipped by market microstructure rules."""

    model_config = ConfigDict(extra="allow")

    trade_day: str
    asset_class: AssetClass = Field(default=AssetClass.CN_STOCK)
    instrument_id: str
    side: str
    requested_qty: float
    filled_qty: float = 0.0
    block_reason: str  # limit_up | limit_down | one_word_limit | suspended | t_plus_1 | participation_cap | lot_size | insufficient_cash
    detail: str = ""


class ExecutionContext(BaseModel):
    """Execution parameters passed to an ExecutionModel for one simulation step."""

    model_config = ConfigDict(extra="allow")

    trade_day: str
    commission_rate: float = 0.00025
    min_commission: float = 5.0
    stamp_duty_rate: float = 0.0005
    transfer_fee_rate: float = 0.00001
    max_participation_rate: float = 0.05
    impact_coeff: float = 0.1
    lot_size: int = 100
    execution_price_mode: str = "next_open"


@runtime_checkable
class StrategyContract(Protocol):
    """Contract #3: Unified strategy interface (declarative, Python event-driven, or Multi-Pod)."""

    strategy_id: str
    version: str

    def generate_intents(
        self,
        panel: Any,
        trade_day: str,
        context: Mapping[str, Any] | None = None,
    ) -> list[TargetIntent]: ...


@runtime_checkable
class ExecutionModel(Protocol):
    """Contract #4: Pluggable asset-class execution simulator."""

    asset_class: AssetClass

    def execute_day(
        self,
        intents: Sequence[TargetIntent],
        market_slice: Any,
        portfolio_state: Mapping[str, Any],
        context: ExecutionContext,
    ) -> tuple[list[OrderFill], list[BlockedOrder]]: ...


@runtime_checkable
class DataPanelProvider(Protocol):
    """Contract #1: Unified PIT panel & alternative-data read gateway."""

    def get_panel(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        columns: Sequence[str] | None = None,
        universe: str | None = None,
        instruments: Sequence[str] | None = None,
        asset_class: AssetClass = AssetClass.CN_STOCK,
        freq: DataFreq = DataFreq.D1,
    ) -> Any: ...

    def get_trade_days(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[str]: ...

    def get_universe_mask(
        self,
        universe_id: str,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> Any: ...

    def get_pit_financials(
        self,
        as_of_date: str,
        *,
        instruments: Sequence[str] | None = None,
    ) -> Any: ...

    def get_pit_estimates(
        self,
        as_of_date: str,
        *,
        instruments: Sequence[str] | None = None,
    ) -> Any: ...

    def get_market_regime_series(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> Any: ...

    def get_graph_adjacency(self) -> Any: ...

    def get_frozen_news_signals(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        mode: str = "eod_research",
        intraday_strict: bool = False,
    ) -> Any: ...

    def get_status(self) -> dict[str, Any]: ...
