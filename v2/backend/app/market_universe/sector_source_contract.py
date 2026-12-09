"""Explicit source boundaries for sector and industry facts."""

from __future__ import annotations

from typing import Any

SHENWAN_SOURCE_ID = "tushare/index_member_all"
REVIEWED_SHENWAN_SOURCE_ID = "reviewed/historical_industry_snapshot"
THS_INDEX_SOURCE_ID = "tushare/ths_index"
THS_MEMBER_SOURCE_ID = "tushare/ths_member"
THS_DAILY_SOURCE_ID = "tushare/ths_daily"
EASTMONEY_SOURCE_ID = "akshare_eastmoney"
EASTMONEY_QDC_SOURCE_ID = "eastmoney"
CHOICE_SECTOR_SOURCE_ID = "choice/sector"
DEFAULT_SECTOR_SOURCE_ID = CHOICE_SECTOR_SOURCE_ID

SHENWAN_TAXONOMY = "shenwan"
THS_TAXONOMY = "ths"
EASTMONEY_TAXONOMY = "eastmoney"
CHOICE_TAXONOMY = "choice"
UNKNOWN_TAXONOMY = "unknown"

HISTORICAL_INDUSTRY_SOURCE_IDS = (
    SHENWAN_SOURCE_ID,
    REVIEWED_SHENWAN_SOURCE_ID,
)
CURRENT_THS_SOURCE_IDS = (
    THS_INDEX_SOURCE_ID,
    THS_MEMBER_SOURCE_ID,
    THS_DAILY_SOURCE_ID,
)

_SOURCE_TAXONOMY = {
    SHENWAN_SOURCE_ID: SHENWAN_TAXONOMY,
    REVIEWED_SHENWAN_SOURCE_ID: SHENWAN_TAXONOMY,
    THS_INDEX_SOURCE_ID: THS_TAXONOMY,
    THS_MEMBER_SOURCE_ID: THS_TAXONOMY,
    THS_DAILY_SOURCE_ID: THS_TAXONOMY,
    EASTMONEY_SOURCE_ID: EASTMONEY_TAXONOMY,
    EASTMONEY_QDC_SOURCE_ID: EASTMONEY_TAXONOMY,
    CHOICE_SECTOR_SOURCE_ID: CHOICE_TAXONOMY,
}


def taxonomy_for_source(source_id: Any) -> str:
    """Return the explicit taxonomy label for a persisted source id."""

    return _SOURCE_TAXONOMY.get(str(source_id or "").strip(), UNKNOWN_TAXONOMY)


def default_business_sector_source() -> str:
    """Return 'eastmoney' when unified SERENDIPITY_MARKET_DB is active, else 'choice/sector'."""
    from app.db.connection import get_market_db_path

    if get_market_db_path(configured_only=True) is not None:
        return EASTMONEY_QDC_SOURCE_ID
    return CHOICE_SECTOR_SOURCE_ID


def resolve_business_sector_source(source_id: Any = None) -> str:
    """Resolve the sector source used by the V2 business path.

    ``None`` defaults to ``eastmoney`` when SERENDIPITY_MARKET_DB is configured,
    otherwise ``choice/sector``. Explicit ``eastmoney`` and ``choice/sector``
    are both accepted; legacy ad-hoc source ids remain rejected.
    """

    normalized = str(source_id or "").strip()
    if not normalized:
        return default_business_sector_source()
    if normalized in {CHOICE_SECTOR_SOURCE_ID, EASTMONEY_QDC_SOURCE_ID}:
        return normalized
    raise ValueError(f"Unsupported sector_source_id: {source_id}")


def is_historical_industry_source(source_id: Any) -> bool:
    return str(source_id or "").strip() in HISTORICAL_INDUSTRY_SOURCE_IDS


def is_current_ths_source(source_id: Any) -> bool:
    return str(source_id or "").strip() in CURRENT_THS_SOURCE_IDS


def with_source_contract(record: dict[str, Any]) -> dict[str, Any]:
    """Add non-persisted source metadata to a fact returned by an API."""

    item = dict(record)
    source_id = str(item.get("source_id") or "").strip()
    item["source_id"] = source_id
    item["taxonomy"] = taxonomy_for_source(source_id)
    item["strict_historical_source"] = is_historical_industry_source(source_id)
    return item
