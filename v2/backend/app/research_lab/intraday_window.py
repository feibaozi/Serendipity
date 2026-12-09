"""Bounded local reads. Values are not part of the team model context."""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from math import isfinite
from os import fstat
import re

import pyarrow.compute as pc
import pyarrow as pa
import pyarrow.parquet as pq

from .intraday_catalogue import _partition
from .planning import seal


def _groups(file, columns, time_bounds=None, *, max_groups=64):
    indices = [file.schema_arrow.get_field_index(col) for col in columns]
    if min(indices) < 0:
        raise ValueError("missing required column")
    groups, size = [], 0
    for i in range(file.num_row_groups):
        group = file.metadata.row_group(i)
        if time_bounds:
            stats = group.column(indices[0]).statistics
            if stats and stats.has_min_max and (stats.max < time_bounds[0] or stats.min >= time_bounds[1]):
                continue
        size += sum(group.column(j).total_uncompressed_size for j in indices)
        if size > 128 * 1024**2 or len(groups) >= max_groups:
            raise ValueError("projected scan exceeds local read budget")
        groups.append(i)
    return groups, size


def _member_read(day, industry, *, expected_quote=None, preview=False):
    path, _ = _partition("industry_history", "all")
    cols = ["symbol", "l1_code", "in_date", "out_date"]
    d = day.strftime("%Y%m%d")
    quote, table = _read_partition(path, "all", cols, ["industry_history", d, industry],
                                   expected_quote=expected_quote, preview=preview)
    if preview:
        return quote
    eligible = pc.and_(pc.equal(table["l1_code"], industry), pc.less_equal(table["in_date"], d))
    active = pc.or_(pc.is_null(table["out_date"]), pc.fill_null(pc.greater(table["out_date"], d), False))
    return dict(quote, symbols=sorted(set(table.filter(pc.and_(eligible, active))["symbol"].to_pylist())))


def quote_members(day: date, industry: str):
    return _member_read(day, industry, preview=True)


def member_snapshot(day: date, industry: str, *, expected_quote):
    return _member_read(day, industry, expected_quote=expected_quote)


def members(day: date, industry: str):
    return _member_read(day, industry)["symbols"]


def _minute_scope(table, day, start, end, symbols):
    if (table not in ("index_minutes", "stock_minutes") or not isinstance(symbols, (list, tuple))
            or not 1 <= len(symbols) <= 64 or any(not re.fullmatch(r"[0-9]{6}\.(XSHG|XSHE)", s) for s in symbols)):
        raise ValueError("outside selected minute universe")
    session = ((time(9, 30) <= start < end <= time(11, 31)) or
               (time(13) <= start < end <= time(15, 1)))
    tz = timezone(timedelta(hours=8))
    lo, hi = [int(datetime.combine(day, t, tz).timestamp() * 1000) for t in (start, end)]
    if not session or any(t.second or t.microsecond or t.tzinfo for t in (start, end)) or hi-lo > 60 * 60000:
        raise ValueError("expected one intraday window of at most 60 minutes")
    partition = day.isoformat()
    try:
        path, _ = _partition(table, partition)
    except FileNotFoundError:
        partition = partition[:7]
        path, _ = _partition(table, partition)
    return path, partition, lo, hi


def _stat(stream):
    stat = fstat(stream.fileno())
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def _source_version(stream):
    before = _stat(stream)
    stream.seek(-8, 2)
    trailer = stream.read(8)
    count = int.from_bytes(trailer[:4], "little")
    if trailer[4:] != b"PAR1" or not 0 < count <= min(16 * 1024**2, before[2] - 12):
        raise ValueError("unsupported parquet footer")
    stream.seek(-8-count, 2)
    footer = stream.read(count)
    if len(footer) != count or _stat(stream) != before:
        raise ValueError("partition changed while reading footer")
    stream.seek(0)
    return seal([before, sha256(footer).hexdigest()])


def _read_partition(path, partition, columns, scope, *, bounds=None, expected_quote=None, preview=False,
                    max_groups=64):
    with path.open("rb") as stream:
        source = _source_version(stream)
        with pq.ParquetFile(stream) as file:
            groups, size = _groups(file, columns, bounds, max_groups=max_groups)
            quote = dict(partition=partition, projected_bytes=size, row_groups=len(groups), source_version=source)
            quote["quote_hash"] = seal([scope, quote])
            if preview:
                return quote, None
            if expected_quote is not None and quote["quote_hash"] != expected_quote:
                raise ValueError("read scope or source changed since preview")
            data = file.read_row_groups(groups, columns=columns)
            if _source_version(stream) != source:
                raise ValueError("partition changed while reading rows")
        with path.open("rb") as current:
            if _source_version(current) != source:
                raise ValueError("partition replaced while reading rows")
    return quote, data


def _minute_read(table, day, start, end, symbols, *, expected_quote=None, preview=False):
    path, partition, lo, hi = _minute_scope(table, day, start, end, symbols)
    quote, data = _read_partition(path, partition, ["ts", "symbol", "close"],
        [table, sorted(set(symbols)), lo, hi], bounds=(lo, hi), expected_quote=expected_quote, preview=preview)
    if preview:
        return quote
    keep = pc.and_(pc.is_in(data["symbol"], value_set=pa.array(symbols)),
                   pc.and_(pc.greater_equal(data["ts"], lo), pc.less(data["ts"], hi)))
    rows = data.filter(keep).sort_by([("symbol", "ascending"), ("ts", "ascending")]).to_pylist()
    if len({(r["symbol"], r["ts"]) for r in rows}) != len(rows):
        raise ValueError("duplicate minute keys")
    for row in rows:
        if (row["ts"] - lo) % 60000:
            raise ValueError("minute observation does not align with requested grid")
        close = row["close"]
        if type(close) not in (int, float) or not isfinite(close) or close <= 0:
            row["close"] = None
    return dict(quote, rows=rows)


def quote_minute_window(table, day: date, start: time, end: time, symbols):
    return _minute_read(table, day, start, end, symbols, preview=True)


def minute_window(table, day: date, start: time, end: time, symbols, *, expected_quote=None):
    return _minute_read(table, day, start, end, symbols, expected_quote=expected_quote)
