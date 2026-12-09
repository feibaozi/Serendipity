"""Build a local same-window report from already verified worker inputs."""
from datetime import date, datetime, time, timedelta, timezone

from .intraday_comparison import describe_window
from .planning import seal


def build(plan, rows):
    if plan["method"] != "same_window_price_description_v1" or plan["preview_hash"] != seal(
            {k: v for k, v in plan.items() if k != "preview_hash"}):
        raise ValueError("not a bound same-window plan")
    day = date.fromisoformat(plan["day"])
    tz = timezone(timedelta(hours=8))

    def timestamp(key):
        return int(datetime.combine(day, time.fromisoformat(plan[key]), tz).timestamp() * 1_000)

    result = describe_window(rows, anchor=plan["anchor"], peers=plan["peers"],
                             start_ms=timestamp("start_close"), end_ms=timestamp("end_close"),
                             minimum_coverage=plan["minimum_coverage"])
    report = dict(method=plan["method"], plan_hash=plan["preview_hash"], day=plan["day"],
                  window=[plan["start_close"], plan["end_close"]], timezone="Asia/Shanghai",
                  inputs=[{k: item[k] for k in ("result_ref", "content_hash", "source_version")} for item in plan["inputs"]],
                  coverage_threshold=plan["minimum_coverage"], result=result,
                  exclusions=dict(pairs=result["requested_pairs"] - result["valid_pairs"],
                                  reasons=[dict(symbol=p["symbol"], reason=p["reason"])
                                           for p in result["peers"] if p["reason"]]),
                  limitations=["Selected window only; no inference about other intervals.",
                               "Price co-movement cannot establish causality or fund flow."])
    return dict(report, report_hash=seal(report))


def _render_paired(first, refs, aggregates, paired, verified_rows):
    if (first["anchor"] != paired["anchor"]
            or first["peers"] != paired["peers"] or first["minimum_coverage"] != paired["minimum_coverage"]
            or sorted(refs) != sorted(i["result_ref"] for i in paired["inputs"])):
        raise ValueError("recipe and paired input differ")
    paired_report = build(paired, verified_rows)
    report = {k: v for k, v in paired_report.items() if k not in ("method", "plan_hash", "result", "report_hash")}
    result = dict(paired_report["result"])
    metrics = dict(median_return_pct=result.pop("peer_median_return_pct"),
                   falling_share=result.pop("falling_share"))
    falling = result.pop("falling_peers")
    derived = {}
    for step in aggregates:
        metric = step["metric"]
        if (step["op"] != "peer_aggregate" or step["denominator"] != "valid_pairs"
                or metric not in metrics or metric in derived):
            raise ValueError("invalid selected recipe aggregate")
        summary = dict(value=metrics[metric], denominator="valid_pairs", valid_pairs=result["valid_pairs"])
        if metric == "falling_share":
            summary["falling_pairs"] = falling
        derived[metric] = summary
    return dict(report, result=dict(paired_returns=result, aggregates=derived))


def build_recipe(preview, verified_rows):
    """Render selected operators from worker-verified rows; ordered windows are kept distinct."""
    if preview["preview_hash"] != seal({k: v for k, v in preview.items() if k != "preview_hash"}):
        raise ValueError("not a bound recipe preview")
    first, *aggregates = preview["recipe"]["operations"]
    if first["op"] == "paired_returns":
        report = _render_paired(first, first["result_refs"], aggregates, preview["paired_input"], verified_rows)
    elif first["op"] == "ordered_paired_returns":
        earlier, later = (preview["ordered_inputs"][k] for k in ("earlier", "later"))
        if (earlier["day"] != later["day"] or earlier["end_close"] >= later["start_close"]
                or not isinstance(verified_rows, dict) or set(verified_rows) != {"earlier", "later"}):
            raise ValueError("invalid ordered window inputs")
        report = dict(windows={slot: _render_paired(first, first[slot + "_refs"], aggregates,
                                                   preview["ordered_inputs"][slot], verified_rows[slot])
                               for slot in ("earlier", "later")},
                      interpretation="Descriptive timing; no prediction or causal inference.")
    else:
        raise ValueError("unknown recipe operation")
    report.update(plan_hash=preview["preview_hash"], recipe=preview["recipe"])
    return dict(report, report_hash=seal(report))
