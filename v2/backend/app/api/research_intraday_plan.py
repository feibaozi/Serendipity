"""Pure review projection for a same-window descriptive plan. No execution authority."""
from datetime import datetime, time, timedelta

from app.research_lab import intraday_reads
from app.research_lab.planning import seal
from . import research_team_round


def preview(root, *, project, chain, round_number, review_version, result_refs, anchor, peers,
            minimum_coverage):
    _, materials, current, _ = research_team_round.context(root, project)
    if current != review_version or "intraday_catalogue" not in materials:
        raise ValueError("stale or missing intraday review")
    if (not isinstance(result_refs, list) or not 1 <= len(result_refs) <= 8
            or len(set(result_refs)) != len(result_refs) or not isinstance(peers, list)
            or not 1 <= len(peers) <= 63 or len(set(peers)) != len(peers) or anchor in peers
            or type(minimum_coverage) not in (int, float) or not 0 < minimum_coverage <= 1):
        raise ValueError("invalid same-window plan")

    inputs = [intraday_reads.plan_input(root, project=project, chain=chain, round_number=round_number,
                                       review_version=review_version, result_ref=ref) for ref in sorted(result_refs)]
    scopes = {(i["intent"]["day"], i["intent"]["start"], i["intent"]["end"]) for i in inputs}
    if len(scopes) != 1:
        raise ValueError("plan inputs must share identical day and window")
    day, start, end = scopes.pop()
    end_close = (datetime.combine(datetime.fromisoformat(day).date(), time.fromisoformat(end))
                 - timedelta(minutes=1)).time().isoformat(timespec="minutes")
    if time.fromisoformat(end_close) <= time.fromisoformat(start):
        raise ValueError("need distinct start and end closes")
    symbols = [sym for i in inputs for sym in set(i["intent"]["symbols"])]
    if len(set(symbols)) != len(symbols) or set(symbols) != {anchor, *peers}:
        raise ValueError("price inputs must match planned, non-overlapping symbols")
    body = dict(method="same_window_price_description_v1", project=project, chain=chain, round_number=round_number,
                review_version=review_version, inputs=inputs, anchor=anchor, peers=peers, day=day,
                start_close=start, end_close=end_close, minimum_coverage=minimum_coverage,
                interpretation="descriptive_only", execution_authorized=False)
    return dict(body, preview_hash=seal(body))
