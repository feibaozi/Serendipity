"""Bounded private QDC trade reads; no raw data projection or role authority."""
from datetime import date, time, timedelta
import re

import pyarrow as pa
import pyarrow.compute as pc

from .intraday_catalogue import _partition
from .intraday_window import _read_partition
from . import trade_normalization, trade_notional
from .planning import seal


_FIELDS = ("trade_date", "code", "t", "seq", "price", "volume", "bs")
_COUNT_FIELDS = ("trade_date", "code", "t")
_COUNT_GROUP_LIMIT = 256


def _scope(day, start, end, codes):
    if (type(day) is not date or type(start) is not time or type(end) is not time
            or any(t.second or t.microsecond or t.tzinfo for t in (start, end))
            or not (time(9, 30) <= start < end <= time(11, 30)
                    or time(13) <= start < end <= time(15))
            or (end.hour - start.hour) * 60 + end.minute - start.minute > 60):
        raise ValueError("expected one continuous trade window of at most 60 minutes")
    if codes is not None and (not isinstance(codes, (list, tuple)) or not 1 <= len(codes) <= 64
            or any(not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code) for code in codes)
            or len(set(codes)) != len(codes)):
        raise ValueError("expected distinct native stock identifiers")
    partition = day.isoformat()
    try:
        path, _ = _partition("trades", partition)
    except FileNotFoundError:
        partition = partition[:7]
        path, _ = _partition("trades", partition)
    return path, partition, start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")


def quote(day, start, end, codes):
    if codes is None:
        raise ValueError("private trade reads require requested codes")
    return _read(day, start, end, codes, preview=True)[0]


def quote_count_window(day, start, end, codes):
    if codes is None:
        raise ValueError("trade count requires requested codes")
    return _read(day, start, end, codes, preview=True, count_only=True)[0]


def quote_candidates(day, start, end):
    return _read(day, start, end, None, preview=True, count_only=True)[0]


def discover_candidates(day, start, end, *, expected_quote):
    if not expected_quote:
        raise ValueError("a bound candidate quote is required")
    _, rows = _read(day, start, end, None, expected_quote=expected_quote, count_only=True)
    observed = sorted(code for code in rows["code"].unique().to_pylist()
                      if isinstance(code, str) and re.fullmatch(r"[0-9]{6}", code))
    return {"trade_candidates": observed[:8], "observed_code_count": len(observed)}


def read(day, start, end, codes, *, expected_quote):
    if not expected_quote or codes is None:
        raise ValueError("a bound trade read quote is required")
    return _read(day, start, end, codes, expected_quote=expected_quote)[1]


def count_window(day, start, end, codes, *, expected_quote):
    """Report all requested native identifiers, including those with no matching rows."""
    if not expected_quote or codes is None:
        raise ValueError("a bound trade count quote is required")
    _, rows = _read(day, start, end, codes, expected_quote=expected_quote, count_only=True)
    counts = {row["values"]: row["counts"] for row in pc.value_counts(rows["code"]).to_pylist()}
    return {"trade_counts": [dict(code=code, records=counts.get(code, 0)) for code in sorted(codes)]}


def summarize(day, start, end, codes, *, expected_quote, shares_per_volume_unit, direction_codes,
              minimum_notional, minimum_direction_coverage, denominator):
    """Local per-instrument aggregates. Source conventions must be verified by the caller."""
    if not expected_quote or codes is None:
        raise ValueError("a bound trade read quote is required")
    bound, rows = _read(day, start, end, codes, expected_quote=expected_quote)
    output = {}
    for code in codes:
        scoped = rows.filter(pc.equal(rows["code"], code)).select(("seq", "price", "volume", "bs"))
        group = (dict(sequence=row["seq"], price=row["price"], direction=row["bs"], volume=row["volume"])
                 for batch in scoped.to_batches(max_chunksize=4096) for row in batch.to_pylist())
        shares = 0

        def counted():
            nonlocal shares
            for item in trade_normalization.normalize(group, shares_per_volume_unit=shares_per_volume_unit,
                                                       direction_codes=direction_codes):
                shares += item["shares"]
                yield item
        metrics = trade_notional.summarize(counted(), minimum_notional=minimum_notional,
                                            minimum_direction_coverage=minimum_direction_coverage,
                                            denominator=denominator)
        output[code] = dict(metrics, shares=shares)
    policy = dict(shares_per_volume_unit=shares_per_volume_unit,
                  direction_codes=sorted(direction_codes.items()), minimum_notional=minimum_notional,
                  minimum_direction_coverage=minimum_direction_coverage, denominator=denominator)
    summary = dict(source_version=bound["source_version"], quote_hash=bound["quote_hash"],
                   policy_hash=seal(policy), instruments=output)
    return dict(summary, summary_hash=seal(summary))


def _read(day, start, end, codes, *, expected_quote=None, preview=False, count_only=False):
    path, part, lower, upper = _scope(day, start, end, codes)
    fields = _COUNT_FIELDS if count_only else _FIELDS
    operation = "trade_candidates" if codes is None else "trade_count" if count_only else "trades"
    bound, rows = _read_partition(path, part, list(fields),
        [operation, day.isoformat(), lower, upper, sorted(codes) if codes is not None else None],
        bounds=(day, day + timedelta(days=1)),
        preview=preview, expected_quote=expected_quote, max_groups=_COUNT_GROUP_LIMIT if count_only else 64)
    if preview:
        return bound, None
    scoped = rows.filter(pc.equal(rows["trade_date"], day))
    if codes is not None:
        scoped = scoped.filter(pc.is_in(scoped["code"], value_set=pa.array(codes)))
    clocks = set(scoped["t"].unique().to_pylist())
    if any(not isinstance(clock, str) or not re.fullmatch(
            r"(?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9](?:\.[0-9]{1,9})?)?", clock
            ) for clock in clocks):
        raise ValueError("trade time format is not established")
    return bound, scoped.filter(pc.and_(pc.greater_equal(scoped["t"], lower), pc.less(scoped["t"], upper)))
