"""Local-only footer preview. No research rows or caller-selected paths."""
from pathlib import Path
from os import fstat
import re

import pyarrow.parquet as pq

from .qdc_review import SOURCE_ROOT


TABLES = {
    "index_minutes": ("cn_index_1m", ("symbol", "ts", "close")),
    "stock_minutes": ("stocks_1m", ("symbol", "ts", "close")),
    "industry_history": ("cn_sw_index/index_member_history", ("symbol", "l1_code", "in_date", "out_date")),
    "industry_directory": ("cn_sw_index/index_info", ("index_code", "index_name", "index_type")),
    "listing_identity": ("cn_governance/listing_identity", ("code6", "symbol", "market", "listing_date", "relation_date")),
    "trades": ("cn_tick", ("code", "trade_date", "t", "seq", "price", "volume", "bs")),
}

_MINUTE_FIELDS = {
    "symbol": "Instrument identifier; local minute reads require a six-digit code with XSHG or XSHE suffix.",
    "ts": "Unix milliseconds; the reader selects exchange-local minute labels in Asia/Shanghai.",
    "close": "Minute closing value; adjustment convention is not established by the footer.",
}
_MEMBER_FIELDS = {
    "symbol": "Constituent instrument identifier.",
    "l1_code": "Level-one industry identifier in the historical membership table, with the .SI suffix.",
    "in_date": "Effective start date, YYYYMMDD, inclusive in the local reader.",
    "out_date": "Effective end date, YYYYMMDD, exclusive; null is open-ended in the local reader.",
}


def _reading_contract(table, schema, missing):
    if table in ("index_minutes", "stock_minutes"):
        meanings, grain, operation = _MINUTE_FIELDS, "instrument_minute", "minute_window"
        limits = "Start inclusive, end exclusive; one session, at most 60 minutes and 64 instruments."
    elif table == "industry_history":
        meanings, grain, operation = _MEMBER_FIELDS, "membership_interval", "members"
        limits = "One effective date and one level-one industry per request; returns counts, not member identifiers."
    elif table == "industry_directory":
        meanings = dict(index_code="Source-native industry code; not a minute quote symbol.",
                        index_name="Source index name.", index_type="Source classification label.")
        grain, operation = "index_identity", "lookup_industry_index"
        limits = "One exact name or code; bounded identity candidates, no membership or quote availability."
    elif table == "listing_identity":
        meanings = dict(code6="Native stock identifier.", symbol="Source listing identifier.",
                        listing_date="Earliest supported listing date.", relation_date="Identity relation date, if present.")
        grain, operation = "stock_listing_identity", "listing_lookup"
        limits = "One code and registered date; corroborates listing, not tick exchange or tradability."
    else:
        meanings, grain, operation = {}, "trade", "trade_window"
        limits = "Bounded local counts only; units, direction and amount semantics are not verified."
        if not missing:
            limits += " Candidate discovery can show up to eight observed native codes, not a research sample."
    return dict(grain=grain, read_operation=operation if not missing else None, limits=limits,
                **({"candidate_operation": "trade_candidates"} if table == "trades" and not missing else {}),
                fields=[dict(name=field.name, storage_type=str(field.type),
                             meaning=meanings.get(field.name)) for field in schema],
                availability="Source coverage, source publication time and observed values are not verified by the footer.")


def _partition(table, partition):
    folder, required = TABLES[table]
    if not (partition == "all" if table in ("industry_history", "industry_directory", "listing_identity") else
            re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])(?:-[0-9]{2})?", partition)):
        raise ValueError("unsupported partition")
    root = Path(SOURCE_ROOT).resolve(strict=True)
    path = (root / folder / "full" / (partition + ".parquet")).resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError("partition outside source root")
    return path, required


def preview(table, partition):
    from .intraday_window import _source_version

    path, required = _partition(table, partition)
    with path.open("rb") as stream:
        version = _source_version(stream)
        with pq.ParquetFile(stream) as parquet:
            schema = parquet.schema_arrow
            columns = schema.names
            missing = sorted(set(required) - set(columns))
            doc = dict(table=table, partition=partition, columns=columns,
                    missing=missing, rows=parquet.metadata.num_rows,
                    row_groups=parquet.num_row_groups, bytes=fstat(stream.fileno()).st_size,
                    rows_read=0, method_admitted=False, source_version=version,
                    reading_contract=_reading_contract(table, schema, missing))
        if _source_version(stream) != version:
            raise ValueError("directory source changed")
    return doc
