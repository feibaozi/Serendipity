"""Manual one-click end-of-day (EOD) update workflow over the unified QDC dual-DB architecture.

Guarantees:
1. Explicit manual trigger only (does not enable automatic background polling).
2. Zero LLM calls by default (`llm_calls == 0`).
3. Strictly read-only on `D:\\数据\\QDCData` (source parquet root).
4. Chains:
   - `market_sync`: incremental 9-domain QDC sync into `qdc_market.sqlite`
   - `watermarks`: read-only 9-domain watermark snapshot & effective trade date resolution
   - `news_import`: optional filtered deduplicated local `imai_news` intake into `serendipity_app.sqlite`
   - `daily_brief_check`: optional read-only daily brief verification (`writes_performed == False`)
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.connection import get_conn, init_db
from app.platform_data.board_runtime import configured_published_board_reader
from app.platform_data.news_import import (
    ingest_prepared_news,
    initialize_news_intake,
)
from app.news_policy.qdc_triage import select_and_triage_qdc_news
from app.platform_data.query_facade import get_qdc_watermarks_overview
from app.platform_data.sync_engine import default_qdc_root, run_qdc_platform_sync

DEFAULT_EOD_NEWS_SOURCES: tuple[str, ...] = ("cls", "em", "ths", "cctv")


class QdcEodUpdateSettings(BaseModel):
    """Explicit settings for a manual one-click EOD update run."""

    model_config = ConfigDict(extra="forbid")

    source_root: Path | None = None
    store_path: Path | None = None
    domains: list[str] | None = None
    target_date: str | None = None
    include_news_import: bool = True
    news_sources: list[str] = Field(default_factory=lambda: list(DEFAULT_EOD_NEWS_SOURCES))
    news_limit: int = Field(default=300, ge=1, le=1000)
    exclude_reposts: bool = True
    apply_noise_filter: bool = True
    include_brief_check: bool = True
    brief_domain_id: str | None = None
    include_domain_snapshots: bool = True
    include_quant_pit_refresh: bool = False
    include_etf_passive_flow: bool = False
    include_cockpit_sync: bool = True

    @field_validator("target_date")
    @classmethod
    def _validate_target_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        if not cleaned:
            return None
        date.fromisoformat(cleaned)
        return cleaned

    @field_validator("news_sources")
    @classmethod
    def _validate_news_sources(cls, value: list[str]) -> list[str]:
        cleaned = [str(item).strip() for item in value if str(item).strip()]
        return list(dict.fromkeys(cleaned))

    @field_validator("brief_domain_id")
    @classmethod
    def _validate_brief_domain_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None


def _resolve_effective_trade_date(
    requested_date: str | None,
    watermarks: Mapping[str, Any],
) -> str | None:
    if requested_date:
        return requested_date
    latest = watermarks.get("latest_trade_day")
    if latest:
        return str(latest)[:10]
    candidate_days = [
        str(entry["source_max_day"])[:10]
        for entry in (watermarks.get("domain_list") or [])
        if entry.get("source_max_day")
    ]
    return max(candidate_days) if candidate_days else None


def _run_news_import_step(
    settings: QdcEodUpdateSettings,
    *,
    effective_trade_date: str | None,
) -> dict[str, Any]:
    if not settings.include_news_import:
        return {
            "status": "skipped",
            "reason": "disabled_by_config",
            "llm_calls": 0,
        }
    if not effective_trade_date:
        return {
            "status": "skipped",
            "reason": "missing_effective_trade_date",
            "llm_calls": 0,
        }
    if not settings.news_sources:
        return {
            "status": "skipped",
            "reason": "empty_news_sources",
            "llm_calls": 0,
        }

    t0 = perf_counter()
    source_root = (settings.source_root or default_qdc_root()).resolve()
    init_db()
    conn = get_conn()
    try:
        try:
            prepared = select_and_triage_qdc_news(
                conn,
                source_root,
                target_date=effective_trade_date,
                sources=settings.news_sources,
                exclude_reposts=settings.exclude_reposts,
                apply_noise_filter=settings.apply_noise_filter,
                limit=settings.news_limit,
            )
        except (OSError, ValueError) as exc:
            return {
                "status": "degraded",
                "trade_date": effective_trade_date,
                "sources": list(settings.news_sources),
                "exclude_reposts": bool(settings.exclude_reposts),
                "limit": int(settings.news_limit),
                "matched_count": 0,
                "inserted": 0,
                "reused": 0,
                "error": str(exc),
                "elapsed_seconds": round(perf_counter() - t0, 3),
                "llm_calls": 0,
            }

        records = prepared.get("records") or []
        manifest = prepared.get("manifest") or {}
        triage_stats = prepared.get("triage_stats") or {}
        if not records:
            return {
                "status": "empty",
                "trade_date": effective_trade_date,
                "sources": list(settings.news_sources),
                "exclude_reposts": bool(settings.exclude_reposts),
                "limit": int(settings.news_limit),
                "matched_count": 0,
                "inserted": 0,
                "reused": 0,
                "metadata_updated": 0,
                "replaced": 0,
                "skipped_reposts": int(manifest.get("skipped_reposts") or 0),
                "filtered_noise": int(triage_stats.get("filtered_noise") or 0),
                "bucket_counts": dict(triage_stats.get("bucket_counts") or {}),
                "degraded_security_links": bool(triage_stats.get("degraded_security_links")),
                "duplicate_rows": int(manifest.get("duplicate_rows") or 0),
                "elapsed_seconds": round(perf_counter() - t0, 3),
                "llm_calls": 0,
            }

        try:
            initialize_news_intake(conn)
            observed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            ingest_res = ingest_prepared_news(
                conn,
                prepared,
                observed_at=observed_at,
                historical_backfill=False,
            )
        except (OSError, ValueError) as exc:
            return {
                "status": "degraded",
                "trade_date": effective_trade_date,
                "sources": list(settings.news_sources),
                "exclude_reposts": bool(settings.exclude_reposts),
                "limit": int(settings.news_limit),
                "matched_count": len(records),
                "inserted": 0,
                "reused": 0,
                "error": str(exc),
                "elapsed_seconds": round(perf_counter() - t0, 3),
                "llm_calls": 0,
            }
    finally:
        conn.close()

    return {
        "status": "succeeded",
        "trade_date": effective_trade_date,
        "sources": list(settings.news_sources),
        "exclude_reposts": bool(settings.exclude_reposts),
        "limit": int(settings.news_limit),
        "matched_count": len(records),
        "received": int(ingest_res.get("received") or 0),
        "inserted": int(ingest_res.get("inserted") or 0),
        "reused": int(ingest_res.get("reused") or 0),
        "metadata_updated": int(ingest_res.get("metadata_updated") or 0),
        "replaced": int(ingest_res.get("replaced") or 0),
        "skipped_reposts": int(manifest.get("skipped_reposts") or 0),
        "filtered_noise": int(triage_stats.get("filtered_noise") or 0),
        "bucket_counts": dict(triage_stats.get("bucket_counts") or {}),
        "degraded_security_links": bool(triage_stats.get("degraded_security_links")),
        "duplicate_rows": int(manifest.get("duplicate_rows") or 0),
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "llm_calls": 0,
    }


def _run_daily_brief_check_step(
    settings: QdcEodUpdateSettings,
    *,
    effective_trade_date: str | None,
) -> dict[str, Any]:
    if not settings.include_brief_check:
        return {
            "status": "skipped",
            "reason": "disabled_by_config",
            "writes_performed": False,
            "llm_calls": 0,
        }
    if not effective_trade_date:
        return {
            "status": "skipped",
            "reason": "missing_effective_trade_date",
            "writes_performed": False,
            "llm_calls": 0,
        }

    t0 = perf_counter()
    from app.research.daily_brief import build_daily_research_brief

    try:
        try:
            reader = configured_published_board_reader()
        except (OSError, ValueError):
            reader = None
        board_fn = (lambda *, trade_date: reader.observations(trade_date)) if reader else None
        result = build_daily_research_brief(
            trade_date=effective_trade_date,
            domain_id=settings.brief_domain_id,
            published_board_reader=board_fn,
        )
    except (OSError, ValueError) as exc:
        return {
            "status": "degraded",
            "trade_date": effective_trade_date,
            "error": str(exc),
            "writes_performed": False,
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
        }

    data = result.get("data") or {}
    market = data.get("market") or {}
    env = market.get("environment") or {}
    breadth = market.get("breadth") or {}
    sector_observations = market.get("sector_observations") or []
    risk_flags = data.get("risk_flags") or []
    return {
        "status": "succeeded" if result.get("ok") else "degraded",
        "brief_status": data.get("status"),
        "trade_date": data.get("trade_date") or effective_trade_date,
        "market_quality_status": market.get("quality_status"),
        "regime_label": env.get("regime_label"),
        "up_count": breadth.get("up_count"),
        "down_count": breadth.get("down_count"),
        "sector_observations_status": market.get("sector_observations_status"),
        "sector_observation_count": len(sector_observations),
        "risk_flag_count": len(risk_flags),
        "writes_performed": bool(data.get("writes_performed", False)),
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "llm_calls": 0,
    }


def _run_domain_snapshots_step(
    settings: QdcEodUpdateSettings,
    *,
    effective_trade_date: str | None,
) -> dict[str, Any]:
    if not settings.include_domain_snapshots:
        return {
            "status": "skipped",
            "reason": "disabled_by_config",
            "llm_calls": 0,
        }
    if not effective_trade_date:
        return {
            "status": "skipped",
            "reason": "missing_effective_trade_date",
            "llm_calls": 0,
        }
    t0 = perf_counter()
    from app.themes.qdc_snapshot_refresh import refresh_all_domain_snapshots

    try:
        res = refresh_all_domain_snapshots(
            trade_date=effective_trade_date,
            lookback_days=1,
            store_path=settings.store_path,
        )
    except (OSError, ValueError) as exc:
        return {
            "status": "degraded",
            "trade_date": effective_trade_date,
            "error": str(exc),
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
        }
    return {
        "status": "succeeded" if res.get("status") in {"succeeded", "partial"} else "degraded",
        "quality_status": res.get("quality_status"),
        "trade_date": effective_trade_date,
        "universe_snapshot_id": res.get("universe_snapshot_id"),
        "scope_status": res.get("scope_status"),
        "domain_count": int(res.get("domain_count") or 0),
        "succeeded_domain_count": int(res.get("succeeded_domain_count") or 0),
        "failed_domain_count": int(res.get("failed_domain_count") or 0),
        "theme_score_count": int(res.get("theme_score_count") or 0),
        "theme_stage_count": int(res.get("theme_stage_count") or 0),
        "chain_opportunity_count": int(res.get("chain_opportunity_count") or 0),
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "llm_calls": 0,
    }


def get_quant_lake_status(lake_root: Path | None = None) -> dict[str, Any]:
    """Read-only filesystem summary of the Quant Studio Parquet lake (zero writes, zero LLM)."""
    from app.quant_studio.config import get_quant_config

    try:
        resolved_root = (lake_root or get_quant_config().quant_lake_root).resolve()
        configured = True
    except (OSError, ValueError):
        return {
            "configured": False,
            "exists": False,
            "pit_ready": False,
            "pit_years": [],
            "latest_year": None,
            "pit_file_count": 0,
            "pit_total_mb": 0.0,
            "style_factor_count": 0,
            "nlp_factor_count": 0,
            "latest_updated_at": None,
            "status": "unconfigured",
            "writes_performed": False,
        }

    if not resolved_root.exists() or not resolved_root.is_dir():
        return {
            "configured": configured,
            "exists": False,
            "pit_ready": False,
            "pit_years": [],
            "latest_year": None,
            "pit_file_count": 0,
            "pit_total_mb": 0.0,
            "style_factor_count": 0,
            "nlp_factor_count": 0,
            "latest_updated_at": None,
            "status": "missing_directory",
            "writes_performed": False,
        }

    pit_dir = resolved_root / "pit_panels"
    pit_files = sorted(pit_dir.glob("*.parquet")) if pit_dir.is_dir() else []
    pit_years: list[int] = []
    total_bytes = 0
    max_mtime: float | None = None
    for pf in pit_files:
        try:
            st = pf.stat()
            total_bytes += int(st.st_size)
            if max_mtime is None or st.st_mtime > max_mtime:
                max_mtime = st.st_mtime
        except OSError:
            continue
        if len(pf.stem) == 4 and pf.stem.isdigit():
            pit_years.append(int(pf.stem))
    pit_years.sort()

    factors_dir = resolved_root / "factors"
    style_count = 0
    nlp_count = 0
    if factors_dir.is_dir():
        for child in factors_dir.iterdir():
            if not child.is_dir():
                continue
            name = child.name.lower()
            if name.startswith("style_"):
                style_count += 1
            elif name.startswith("nlp_"):
                nlp_count += 1

    latest_updated_at = (
        datetime.fromtimestamp(max_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        if max_mtime is not None
        else None
    )
    pit_ready = len(pit_files) > 0
    return {
        "configured": configured,
        "exists": True,
        "pit_ready": pit_ready,
        "pit_years": pit_years,
        "latest_year": pit_years[-1] if pit_years else None,
        "pit_file_count": len(pit_files),
        "pit_total_mb": round(total_bytes / (1024 * 1024), 2),
        "style_factor_count": style_count,
        "nlp_factor_count": nlp_count,
        "latest_updated_at": latest_updated_at,
        "status": "ready" if pit_ready else "empty",
        "writes_performed": False,
    }


def _run_quant_pit_refresh_step(
    settings: QdcEodUpdateSettings,
    *,
    effective_trade_date: str | None,
) -> dict[str, Any]:
    if not settings.include_quant_pit_refresh:
        return {
            "status": "skipped",
            "reason": "disabled_by_config",
            "llm_calls": 0,
        }
    t0 = perf_counter()
    from app.quant_studio.config import get_quant_config
    from app.quant_studio.pit_builder import build_all_available_pit_panels

    years: list[int] | None = None
    if effective_trade_date and len(effective_trade_date) >= 4 and effective_trade_date[:4].isdigit():
        years = [int(effective_trade_date[:4])]

    try:
        cfg = get_quant_config()
        built = build_all_available_pit_panels(
            config=cfg,
            years=years,
            overwrite=True,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        return {
            "status": "degraded",
            "years_requested": years,
            "error": str(exc),
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
        }

    built_years = [int(item.get("year")) for item in (built or []) if item.get("year") is not None]
    total_rows = sum(int(item.get("row_count") or 0) for item in (built or []))
    styles_summary: dict[str, Any] = {"status": "skipped"}
    if built:
        try:
            from app.quant_studio.data_provider import QdcDuckDbPanelProvider
            from app.quant_studio.factor_catalog_qdc import materialize_lite_barra_styles

            styles_res = materialize_lite_barra_styles(QdcDuckDbPanelProvider(cfg))
            styles_summary = {
                "status": "succeeded",
                "style_count": len(styles_res.get("styles") or {}),
                "trading_days": int(styles_res.get("trading_days") or 0),
                "elapsed_seconds": styles_res.get("elapsed_seconds"),
            }
        except (OSError, ValueError, RuntimeError) as exc:
            styles_summary = {"status": "degraded", "error": str(exc)}
    return {
        "status": "succeeded" if built else "empty",
        "years_requested": years,
        "built_years": built_years,
        "total_rows": total_rows,
        "lite_barra_styles": styles_summary,
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "llm_calls": 0,
    }


def _run_etf_passive_flow_step(
    settings: QdcEodUpdateSettings,
    *,
    effective_trade_date: str | None,
) -> dict[str, Any]:
    if not settings.include_etf_passive_flow:
        return {
            "status": "skipped",
            "reason": "disabled_by_config",
            "llm_calls": 0,
        }
    t0 = perf_counter()
    from app.quant_studio.etf_passive_flow import build_etf_passive_flow_panel

    years: list[int] | None = None
    if effective_trade_date and len(effective_trade_date) >= 4 and effective_trade_date[:4].isdigit():
        years = [int(effective_trade_date[:4])]
    try:
        res = build_etf_passive_flow_panel(years=years, qdc_root=settings.source_root)
        res.setdefault("elapsed_seconds", round(perf_counter() - t0, 3))
        res["llm_calls"] = 0
        return res
    except (OSError, ValueError, RuntimeError) as exc:
        return {
            "status": "degraded",
            "error": str(exc),
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
        }


def _run_cockpit_sync_step(
    settings: QdcEodUpdateSettings,
) -> dict[str, Any]:
    if not settings.include_cockpit_sync:
        return {
            "status": "skipped",
            "reason": "disabled_by_config",
            "llm_calls": 0,
        }
    t0 = perf_counter()
    source_root = (settings.source_root or default_qdc_root()).resolve()
    cockpit_db = (settings.store_path.resolve().parent / "market_cockpit.sqlite") if settings.store_path else None
    try:
        from app.market_cockpit.sync import sync_market_cockpit

        res = sync_market_cockpit(source_root=source_root, db_path=cockpit_db, full=False)
        res.setdefault("elapsed_seconds", round(perf_counter() - t0, 3))
        res["llm_calls"] = 0
        return res
    except (OSError, ValueError, RuntimeError) as exc:
        return {
            "status": "degraded",
            "error": str(exc),
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
        }


def _run_market_environment_step(
    settings: QdcEodUpdateSettings,
    *,
    effective_trade_date: str | None,
) -> dict[str, Any]:
    if not effective_trade_date:
        return {"status": "skipped", "reason": "missing_effective_trade_date", "llm_calls": 0}
    t0 = perf_counter()
    try:
        from app.data_history.market_environment import persist_market_environment_score
        from app.scoring.market_environment import compute_market_environment_from_qdc

        score = compute_market_environment_from_qdc(
            effective_trade_date,
            store_path=str(settings.store_path) if settings.store_path else None,
        )
        if not score:
            return {
                "status": "skipped",
                "reason": "no_qdc_breadth_for_trade_date",
                "trade_date": effective_trade_date,
                "elapsed_seconds": round(perf_counter() - t0, 3),
                "llm_calls": 0,
            }
        saved = persist_market_environment_score(score)
        return {
            "status": "succeeded",
            "trade_date": effective_trade_date,
            "total_score": saved.get("total_score"),
            "regime_label": saved.get("regime_label"),
            "quality_status": saved.get("quality_status"),
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
        }
    except (OSError, ValueError, RuntimeError) as exc:
        return {
            "status": "degraded",
            "trade_date": effective_trade_date,
            "error": str(exc),
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
        }


def run_qdc_eod_update(config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Explicit manual one-click EOD update entrypoint for `qdc_eod_update`."""
    started = perf_counter()
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    raw = (config or {}).get("qdc_eod") or {}
    settings = QdcEodUpdateSettings.model_validate(raw)

    sync_options: dict[str, Any] = {}
    if settings.source_root is not None:
        sync_options["source_root"] = str(settings.source_root)
    if settings.store_path is not None:
        sync_options["store_path"] = str(settings.store_path)
    if settings.domains is not None:
        sync_options["domains"] = list(settings.domains)

    market_sync_res = run_qdc_platform_sync({"qdc_market": sync_options})
    watermarks = get_qdc_watermarks_overview(store_path=settings.store_path)
    effective_trade_date = _resolve_effective_trade_date(settings.target_date, watermarks)

    market_env_step = _run_market_environment_step(
        settings,
        effective_trade_date=effective_trade_date,
    )
    news_step = _run_news_import_step(
        settings,
        effective_trade_date=effective_trade_date,
    )
    domain_snapshots_step = _run_domain_snapshots_step(
        settings,
        effective_trade_date=effective_trade_date,
    )
    brief_step = _run_daily_brief_check_step(
        settings,
        effective_trade_date=effective_trade_date,
    )
    quant_pit_step = _run_quant_pit_refresh_step(
        settings,
        effective_trade_date=effective_trade_date,
    )
    etf_passive_step = _run_etf_passive_flow_step(
        settings,
        effective_trade_date=effective_trade_date,
    )
    cockpit_sync_step = _run_cockpit_sync_step(settings)

    sync_status = str(market_sync_res.get("status") or "failed")
    if sync_status == "failed":
        overall_status = "failed"
        quality_status = "failed"
    elif (
        sync_status == "partial"
        or news_step.get("status") == "degraded"
        or domain_snapshots_step.get("status") == "degraded"
        or brief_step.get("status") == "degraded"
        or quant_pit_step.get("status") == "degraded"
        or etf_passive_step.get("status") == "degraded"
        or cockpit_sync_step.get("status") == "degraded"
    ):
        overall_status = "partial"
        quality_status = "partial"
    else:
        overall_status = "succeeded"
        quality_status = "passed"

    watermark_summary = {
        "configured": bool(watermarks.get("configured")),
        "store_exists": bool(watermarks.get("store_exists")),
        "writes_performed": bool(watermarks.get("writes_performed", False)),
        "latest_trade_day": watermarks.get("latest_trade_day"),
        "ready_count": int(watermarks.get("ready_count") or 0),
        "domain_count": int(watermarks.get("domain_count") or 0),
        "paused_count": int(watermarks.get("paused_count") or 0),
        "total_row_count": int(watermarks.get("total_row_count") or 0),
    }

    return {
        "status": overall_status,
        "quality_status": quality_status,
        "effective_trade_date": effective_trade_date,
        "started_at": started_at,
        "elapsed_seconds": round(perf_counter() - started, 3),
        "llm_calls": 0,
        "manual_only": True,
        "steps": {
            "market_sync": {
                "status": sync_status,
                "domains_requested": market_sync_res.get("domains_requested") or [],
                "failed_domains": market_sync_res.get("failed_domains") or [],
                "total_inserted": int(market_sync_res.get("total_inserted") or 0),
                "total_revised": int(market_sync_res.get("total_revised") or 0),
                "total_unchanged": int(market_sync_res.get("total_unchanged") or 0),
                "elapsed_seconds": market_sync_res.get("elapsed_seconds"),
            },
            "watermarks": watermark_summary,
            "market_environment": market_env_step,
            "news_import": news_step,
            "domain_snapshots": domain_snapshots_step,
            "daily_brief_check": brief_step,
            "quant_pit_refresh": quant_pit_step,
            "etf_passive_flow": etf_passive_step,
            "cockpit_sync": cockpit_sync_step,
        },
    }


__all__ = [
    "DEFAULT_EOD_NEWS_SOURCES",
    "QdcEodUpdateSettings",
    "get_quant_lake_status",
    "run_qdc_eod_update",
]
