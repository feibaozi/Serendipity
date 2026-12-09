"""Strict, auditable industry attribution for persisted static backtests.

The first version intentionally attributes the full-period stock return to the
industry membership observed on each position's actual entry date.  It does
not use the current stock master label and does not infer a daily industry
return from an industry index.  A complete stock-date membership evidence gate
must pass before any industry rows are returned.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from app.db.connection import get_market_db_path
from app.market_universe.choice_industry_membership import get_choice_industry_membership_evidence
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


ATTRIBUTION_VERSION = "industry_attribution_v1"
INDUSTRY_LEVELS = {"l1", "l2", "l3"}


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _blocked_payload(
    *,
    level: str,
    evidence: dict[str, Any],
    reason: str | None = None,
) -> dict[str, Any]:
    return {
        "status": "blocked",
        "strict_ready": False,
        "attribution_version": ATTRIBUTION_VERSION,
        "level": level,
        "scope": "full_period_entry_membership",
        "reason": reason or str(evidence.get("reason") or "industry_membership_evidence_incomplete"),
        "rows": [],
        "quality_gate": {
            "status": str(evidence.get("status") or "blocked"),
            "strict_ready": bool(evidence.get("strict_ready")),
            "expected_pair_count": int(evidence.get("expected_pair_count") or 0),
            "observed_pair_count": int(evidence.get("observed_pair_count") or 0),
            "missing_pair_count": int(evidence.get("missing_pair_count") or 0),
            "ambiguous_pair_count": int(evidence.get("ambiguous_pair_count") or 0),
            "coverage_pct": evidence.get("coverage_pct"),
            "missing_pairs_sample": evidence.get("missing_pairs_sample") or [],
            "ambiguous_pairs_sample": evidence.get("ambiguous_pairs_sample") or [],
            "missing_stock_summary": evidence.get("missing_stock_summary") or [],
            "ambiguous_stock_summary": evidence.get("ambiguous_stock_summary") or [],
            "source_ids": evidence.get("source_ids") or [],
        },
        "provenance": {
            "membership_table": "sector_membership_interval_v2",
            "membership_policy": "in_date <= actual_entry_date < out_date; NULL out_date is current",
            "entry_date_policy": "position.actual_entry_date",
            "current_label_fallback": False,
            "source_id": CHOICE_SECTOR_SOURCE_ID,
            "taxonomy": "choice",
            "multi_membership_policy": "equal_weight_across_complete_paths",
        },
    }


def build_industry_attribution(
    positions: Iterable[dict[str, Any]],
    evidence: dict[str, Any],
    *,
    level: str = "l3",
) -> dict[str, Any]:
    """Group persisted position returns by the verified entry-date industry."""

    normalized_level = str(level or "l3").lower()
    if normalized_level not in INDUSTRY_LEVELS:
        raise ValueError(f"Unsupported industry attribution level: {level}")
    if not evidence.get("strict_ready"):
        return _blocked_payload(level=normalized_level, evidence=evidence)

    position_rows = [dict(row) for row in positions]
    evidence_by_pair = {
        (str(row.get("stock_code") or ""), str(row.get("trade_date") or "")): row
        for row in (evidence.get("evidence") or [])
    }
    missing_positions: list[dict[str, str]] = []
    grouped: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {
            "position_count": 0,
            "weight": 0.0,
            "contribution_pct": 0.0,
            "returns": [],
            "winner_count": 0,
            "loser_count": 0,
            "flat_count": 0,
            "source_ids": set(),
            "stock_codes": [],
        }
    )

    for position in position_rows:
        stock_code = str(position.get("stock_code") or "")
        entry_date = str(position.get("actual_entry_date") or "")
        evidence_row = evidence_by_pair.get((stock_code, entry_date))
        level_rows = (evidence_row or {}).get("levels", {}).get(normalized_level) or []
        if not evidence_row or evidence_row.get("status") != "verified" or not level_rows:
            missing_positions.append({"stock_code": stock_code, "trade_date": entry_date})
            continue

        weight = _as_float(position.get("weight"))
        return_pct = _as_float(position.get("return_pct"))
        allocation_count = len(level_rows)
        allocation_weight = weight / allocation_count if allocation_count else 0.0
        for level_row in level_rows:
            sector_code = str(level_row.get("sector_code") or "").strip()
            sector_name = str(level_row.get("sector_name") or "").strip()
            if not sector_code or not sector_name:
                missing_positions.append({"stock_code": stock_code, "trade_date": entry_date})
                continue
            group = grouped[(sector_code, sector_name)]
            group["position_count"] += 1
            group["weight"] += allocation_weight
            group["contribution_pct"] += allocation_weight * return_pct
            group["returns"].append(return_pct)
            group["winner_count"] += int(return_pct > 0)
            group["loser_count"] += int(return_pct < 0)
            group["flat_count"] += int(return_pct == 0)
            group["source_ids"].add(str(level_row.get("source_id") or ""))
            group["stock_codes"].append(stock_code)

    if missing_positions:
        blocked = _blocked_payload(
            level=normalized_level,
            evidence=evidence,
            reason="entry_membership_evidence_missing_for_positions",
        )
        blocked["quality_gate"]["missing_position_count"] = len(missing_positions)
        blocked["quality_gate"]["missing_positions_sample"] = missing_positions[:200]
        return blocked

    rows: list[dict[str, Any]] = []
    for (sector_code, sector_name), group in grouped.items():
        weight = group["weight"]
        rows.append(
            {
                "sector_code": sector_code,
                "sector_name": sector_name,
                "level": normalized_level,
                "position_count": group["position_count"],
                "unique_stock_count": len(set(group["stock_codes"])),
                "weight": weight,
                "weight_pct": weight * 100.0,
                "industry_return_pct": group["contribution_pct"] / weight if weight else None,
                "contribution_pct": group["contribution_pct"],
                "winner_count": group["winner_count"],
                "loser_count": group["loser_count"],
                "flat_count": group["flat_count"],
                "win_rate_pct": group["winner_count"] / group["position_count"] * 100.0
                if group["position_count"]
                else None,
                "average_stock_return_pct": sum(group["returns"]) / len(group["returns"])
                if group["returns"]
                else None,
                "source_ids": sorted(source_id for source_id in group["source_ids"] if source_id),
                "stock_codes": sorted(group["stock_codes"]),
            }
        )
    rows.sort(key=lambda row: row["contribution_pct"], reverse=True)

    return {
        "status": "ready",
        "strict_ready": True,
        "attribution_version": ATTRIBUTION_VERSION,
        "level": normalized_level,
        "scope": "full_period_entry_membership",
        "reason": None,
        "rows": rows,
        "quality_gate": {
            "status": "ready",
            "strict_ready": True,
            "expected_pair_count": evidence.get("expected_pair_count"),
            "observed_pair_count": evidence.get("observed_pair_count"),
            "missing_pair_count": evidence.get("missing_pair_count"),
            "ambiguous_pair_count": evidence.get("ambiguous_pair_count"),
            "coverage_pct": evidence.get("coverage_pct"),
            "attributed_position_count": len(position_rows),
            "industry_count": len(rows),
            "source_ids": evidence.get("source_ids") or [],
            "multi_membership_policy": "equal_weight_across_complete_paths",
        },
        "provenance": {
            "membership_table": "sector_membership_interval_v2",
            "membership_policy": "in_date <= actual_entry_date < out_date; NULL out_date is current",
            "entry_date_policy": "position.actual_entry_date",
            "current_label_fallback": False,
            "source_id": CHOICE_SECTOR_SOURCE_ID,
            "taxonomy": "choice",
            "formula": {
                "weight_pct": "sum(position.weight) * 100",
                "contribution_pct": "sum(position.weight * position.return_pct)",
                "industry_return_pct": "contribution_pct / sum(position.weight)",
            },
        },
    }


def get_static_backtest_industry_attribution(
    run_id: str,
    *,
    level: str = "l3",
) -> dict[str, Any] | None:
    """Run the full-range evidence gate and return entry-date attribution."""

    from app.backtests.static_executor import get_static_backtest

    run = get_static_backtest(run_id)
    if run is None:
        return None
    positions = run.get("positions") or []
    stock_codes = [str(row.get("stock_code") or "") for row in positions]
    start_date = str(run.get("entry_date") or "")
    end_date = str(run.get("exit_date") or run.get("requested_end_date") or start_date)
    if not positions or not start_date or not end_date:
        return {
            "run_id": run_id,
            "status": "blocked",
            "strict_ready": False,
            "reason": "backtest_positions_or_dates_missing",
            "rows": [],
        }

    if get_market_db_path(configured_only=True) is not None:
        from app.platform_data.query_facade import get_backtest_price_grid

        grid = get_backtest_price_grid(stock_codes, start_date, end_date, pricing_mode="raw")
        industries = grid.get("industries") or {}
        normalized_level = str(level or "l3").lower()
        if normalized_level not in INDUSTRY_LEVELS:
            raise ValueError(f"Unsupported industry attribution level: {level}")
        level_key = f"{normalized_level}_name"
        grouped: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "position_count": 0,
                "weight": 0.0,
                "contribution_pct": 0.0,
                "returns": [],
                "winner_count": 0,
                "loser_count": 0,
                "flat_count": 0,
                "stock_codes": [],
            }
        )
        matched_count = 0
        for pos in positions:
            code = str(pos.get("stock_code") or "")
            ind = industries.get(code)
            sec_name = str((ind or {}).get(level_key) or (ind or {}).get("l1_name") or "未分类")
            if ind and ind.get(level_key):
                matched_count += 1
            w = _as_float(pos.get("weight"))
            ret = _as_float(pos.get("return_pct"))
            g = grouped[sec_name]
            g["position_count"] += 1
            g["weight"] += w
            g["contribution_pct"] += w * ret
            g["returns"].append(ret)
            g["stock_codes"].append(code)
            if ret > 0:
                g["winner_count"] += 1
            elif ret < 0:
                g["loser_count"] += 1
            else:
                g["flat_count"] += 1
        rows = []
        for sec_name, g in sorted(grouped.items(), key=lambda kv: kv[1]["contribution_pct"], reverse=True):
            w = g["weight"]
            rows.append(
                {
                    "sector_code": sec_name,
                    "sector_name": sec_name,
                    "position_count": g["position_count"],
                    "weight_pct": round(w * 100.0, 4),
                    "contribution_pct": round(g["contribution_pct"], 4),
                    "industry_return_pct": round(g["contribution_pct"] / w, 4) if w > 0 else 0.0,
                    "mean_stock_return_pct": round(sum(g["returns"]) / len(g["returns"]), 4) if g["returns"] else 0.0,
                    "winner_count": g["winner_count"],
                    "loser_count": g["loser_count"],
                    "flat_count": g["flat_count"],
                    "stock_codes": g["stock_codes"],
                    "source_ids": ["qdc/qdc_market.sqlite"],
                }
            )
        cov_pct = round(matched_count / len(positions) * 100.0, 2) if positions else 0.0
        return {
            "run_id": run_id,
            "universe_snapshot_id": run.get("universe_snapshot_id"),
            "entry_date": start_date,
            "exit_date": end_date,
            "status": "ready" if rows else "blocked",
            "strict_ready": bool(rows),
            "attribution_version": "industry_attribution_qdc_sw_v1",
            "level": normalized_level,
            "scope": "qdc_shenwan_current_revision",
            "rows": rows,
            "quality_gate": {
                "status": "ready" if matched_count == len(positions) else "partial",
                "strict_ready": bool(rows),
                "expected_pair_count": len(positions),
                "observed_pair_count": matched_count,
                "missing_pair_count": len(positions) - matched_count,
                "ambiguous_pair_count": 0,
                "coverage_pct": cov_pct,
                "attributed_position_count": len(positions),
                "industry_count": len(rows),
                "source_ids": ["qdc/qdc_market.sqlite"],
            },
            "provenance": {
                "membership_table": "stock_industry (qdc_market.sqlite)",
                "time_mode": "current_revision",
                "taxonomy": "shenwan_qdc",
                "source_id": "qdc/qdc_market.sqlite",
                "note": "基于 QDC 申万行业映射（current_revision），非历史时点行业变更版本。",
            },
        }

    full_evidence = get_choice_industry_membership_evidence(
        start_date=start_date,
        end_date=end_date,
        stock_codes=stock_codes,
        sample_limit=1,
    )
    if not full_evidence.get("strict_ready"):
        blocked = _blocked_payload(level=str(level or "l3").lower(), evidence=full_evidence)
        blocked.update(
            {
                "run_id": run_id,
                "universe_snapshot_id": run.get("universe_snapshot_id"),
                "entry_date": start_date,
                "exit_date": end_date,
            }
        )
        return blocked

    entry_dates = sorted(
        {
            str(row.get("actual_entry_date") or start_date)
            for row in positions
        }
    )
    entry_evidence = get_choice_industry_membership_evidence(
        start_date=start_date,
        end_date=end_date,
        stock_codes=stock_codes,
        sample_limit=len(stock_codes),
        target_dates=entry_dates,
    )
    result = build_industry_attribution(positions, entry_evidence, level=level)
    result.update(
        {
            "run_id": run_id,
            "universe_snapshot_id": run.get("universe_snapshot_id"),
            "entry_date": start_date,
            "exit_date": end_date,
            "full_range_evidence": {
                "expected_date_count": full_evidence.get("expected_date_count"),
                "expected_pair_count": full_evidence.get("expected_pair_count"),
                "observed_pair_count": full_evidence.get("observed_pair_count"),
                "coverage_pct": full_evidence.get("coverage_pct"),
                "source_ids": full_evidence.get("source_ids") or [],
            },
        }
    )
    return result
