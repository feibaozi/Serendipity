from __future__ import annotations

import csv
import json
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable, Literal

from app.data_sources.models import AuditCategory, AuditItemResult, AuditRunResult
from app.data_sources.probes import PROBE_SPECS, ProbeFn, run_probe

AuditMode = Literal["full", "fast"]

_FAST_PROBE_IDS = {
    ("stock_basic", "tushare", "stock_basic"),
    ("stock_daily", "tushare", "daily"),
    ("financial", "tushare", "fina_indicator"),
    ("realtime_quote", "tencent_quote", "qt_gtimg_hq"),
    ("realtime_quote", "sina_quote", "hq_sinajs"),
    ("sector_daily", "akshare_sina", "stock_sector_spot"),
    ("sector_daily", "tushare", "ths_daily"),
    ("market_breadth", "akshare_eastmoney", "stock_zt_pool_em"),
    ("commodity_overseas", "akshare_futures", "futures_foreign_commodity_realtime"),
}
from app.db.connection import get_conn, init_db


def _project_root() -> Path:
    return Path(__file__).resolve().parents[4]




def _json_safe(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    try:
        import math

        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return None
    except Exception:
        pass
    if hasattr(value, "item"):
        try:
            return _json_safe(value.item())
        except Exception:
            return str(value)
    return value


def _spec_id(spec) -> tuple[str, str, str | None]:
    return (spec.category.value, spec.provider, spec.endpoint)


def _selected_specs(categories: Iterable[AuditCategory] | None, mode: AuditMode = "full"):
    selected = set(categories or [])
    specs = list(PROBE_SPECS) if not selected else [spec for spec in PROBE_SPECS if spec.category in selected]
    if mode == "fast":
        specs = [spec for spec in specs if _spec_id(spec) in _FAST_PROBE_IDS]
    return specs


def _overall_status(items: list[AuditItemResult]) -> str:
    if not items:
        return "failed"
    if any(item.status == "passed" for item in items):
        return "degraded" if any(item.status != "passed" for item in items) else "passed"
    if any(item.status == "degraded" for item in items):
        return "degraded"
    if all(item.status == "skipped" for item in items):
        return "skipped"
    return "failed"


def _summary(items: list[AuditItemResult], mode: AuditMode = "full") -> dict[str, object]:
    by_status: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for item in items:
        by_status[item.status] = by_status.get(item.status, 0) + 1
        by_category[item.category.value] = by_category.get(item.category.value, 0) + 1
    return {"item_count": len(items), "mode": mode, "by_status": by_status, "by_category": by_category}


def run_audit(
    categories: Iterable[AuditCategory] | None = None,
    probe_fn: ProbeFn | None = None,
    mode: AuditMode = "full",
) -> AuditRunResult:
    started_at = datetime.now(timezone.utc)
    active_probe = probe_fn or run_probe
    items = [active_probe(spec) for spec in _selected_specs(categories, mode=mode)]
    finished_at = datetime.now(timezone.utc)
    return AuditRunResult(
        run_id=str(uuid.uuid4()),
        started_at=started_at,
        finished_at=finished_at,
        overall_status=_overall_status(items),
        items=items,
        summary=_summary(items, mode=mode),
    )


def persist_audit_run(result: AuditRunResult) -> None:
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO data_source_audit_run
            (run_id, started_at, finished_at, overall_status, summary_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                result.run_id,
                result.started_at.isoformat(),
                result.finished_at.isoformat() if result.finished_at else None,
                result.overall_status,
                json.dumps(result.summary, ensure_ascii=False),
            ),
        )
        for item in result.items:
            conn.execute(
                """
                INSERT INTO data_source_audit_item
                (run_id, category, provider, endpoint, status, latest_date, row_count, latency_ms,
                 connectivity_score, freshness_score, schema_score, sample_quality_score,
                 latency_score, quota_stability_score, source_score, error_type, error_message,
                 sample_json, recommendation, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.run_id,
                    item.category.value,
                    item.provider,
                    item.endpoint,
                    item.status,
                    item.latest_date,
                    item.row_count,
                    item.latency_ms,
                    item.connectivity_score,
                    item.freshness_score,
                    item.schema_score,
                    item.sample_quality_score,
                    item.latency_score,
                    item.quota_stability_score,
                    item.source_score,
                    item.error_type,
                    item.error_message,
                    json.dumps(_json_safe(item.sample), ensure_ascii=False),
                    item.recommendation,
                    item.created_at.isoformat(),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def write_audit_artifacts(result: AuditRunResult, output_root: Path | None = None) -> Path:
    root = output_root or (_project_root() / "data" / "source_audit")
    output_dir = root / result.started_at.strftime("%Y-%m-%d") / result.run_id
    output_dir.mkdir(parents=True, exist_ok=True)

    summary_path = output_dir / "summary.json"
    summary_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    detail_path = output_dir / "detail.csv"
    with detail_path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "category",
                "provider",
                "endpoint",
                "status",
                "latest_date",
                "row_count",
                "latency_ms",
                "source_score",
                "recommendation",
                "error_type",
                "error_message",
            ],
        )
        writer.writeheader()
        for item in result.items:
            writer.writerow(
                {
                    "category": item.category.value,
                    "provider": item.provider,
                    "endpoint": item.endpoint,
                    "status": item.status,
                    "latest_date": item.latest_date,
                    "row_count": item.row_count,
                    "latency_ms": item.latency_ms,
                    "source_score": item.source_score,
                    "recommendation": item.recommendation,
                    "error_type": item.error_type,
                    "error_message": item.error_message,
                }
            )
    return output_dir


def _source_id(item: AuditItemResult) -> str:
    return f"{item.provider}/{item.endpoint}" if item.endpoint else item.provider


def _append_unique(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)


def recommended_config_from_items(items: list[AuditItemResult]) -> dict[str, object]:
    config: dict[str, object] = {}
    for item in items:
        category = item.category.value
        source = _source_id(item)
        entry = config.setdefault(category, {"primary": None, "fallback": [], "manual_review": []})
        if not isinstance(entry, dict):
            continue
        if item.recommendation == "primary":
            if not entry["primary"]:
                entry["primary"] = source
            else:
                _append_unique(entry["fallback"], source)
        elif item.recommendation == "fallback":
            _append_unique(entry["fallback"], source)
        else:
            _append_unique(entry["manual_review"], source)
    return config


def recommended_config(result: AuditRunResult) -> dict[str, object]:
    return recommended_config_from_items(result.items)


def _recent_successful_sources(limit: int = 500) -> dict[str, list[str]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT category, provider, endpoint, recommendation, created_at
            FROM data_source_audit_item
            WHERE status = 'passed' AND recommendation IN ('primary', 'fallback')
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()

    by_category: dict[str, list[str]] = {}
    for row in rows:
        providers = by_category.setdefault(str(row["category"]), [])
        provider = str(row["provider"])
        endpoint = row["endpoint"]
        source = f"{provider}/{endpoint}" if endpoint else provider
        if source not in providers:
            providers.append(source)
    return by_category


def apply_recent_success_fallback(config: dict[str, object]) -> dict[str, object]:
    recent = _recent_successful_sources()
    for category, providers in recent.items():
        entry = config.setdefault(category, {"primary": None, "fallback": [], "manual_review": []})
        if not isinstance(entry, dict) or not providers:
            continue
        manual_review = entry.setdefault("manual_review", [])
        current_failed_or_manual = set(manual_review)
        if not entry.get("primary"):
            entry["primary"] = providers[0]
            entry["source_note"] = "\u672c\u6b21\u5ba1\u8ba1\u672a\u901a\u8fc7\uff0c\u6cbf\u7528\u6700\u8fd1\u4e00\u6b21\u901a\u8fc7\u5ba1\u8ba1\u7684\u6570\u636e\u6e90\u3002"
        fallback = entry.setdefault("fallback", [])
        for provider in providers[1:]:
            if provider != entry.get("primary") and provider not in current_failed_or_manual:
                _append_unique(fallback, provider)
        selected = {entry.get("primary"), *fallback}
        entry["manual_review"] = [provider for provider in manual_review if provider not in selected]
        entry["fallback"] = [provider for provider in fallback if provider != entry.get("primary")]
    return config


def recommended_config_with_recent_success(result: AuditRunResult) -> dict[str, object]:
    return apply_recent_success_fallback(recommended_config(result))
