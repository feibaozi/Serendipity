"""Read a bounded local listing directory for point-in-time identifier corroboration."""
from datetime import date
import re

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from . import intraday_catalogue
from .intraday_window import _source_version


_QUOTES = {"SH": "XSHG", "SZ": "XSHE", "XSHG": "XSHG", "XSHE": "XSHE"}


def corroborate(code, as_of, *, expected_source_version=None):
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code) or type(as_of) is not date:
        raise ValueError("require one native stock code and an as-of date")
    path, fields = intraday_catalogue._partition("listing_identity", "all")
    with path.open("rb") as stream:
        version = _source_version(stream)
        if expected_source_version is not None and expected_source_version != version:
            raise ValueError("listing identity directory changed")
        with pq.ParquetFile(stream) as file:
            schema = file.schema_arrow
            types = [pa.string()] * 3 + [pa.date32()] * 2
            if any(k not in schema.names or schema.field(k).type != t for k, t in zip(fields, types, strict=True)):
                raise ValueError("unsupported listing identity directory columns")
            columns = [schema.get_field_index(k) for k in fields]
            if (file.metadata.num_rows > 32_768 or file.num_row_groups > 64 or sum(
                file.metadata.row_group(i).column(j).total_uncompressed_size
                for i in range(file.num_row_groups) for j in columns
            ) > 4 * 1024**2):
                raise ValueError("listing identity directory exceeds local lookup budget")
            table = file.read(columns=list(fields))
            rows = table.filter(pc.equal(table["code6"], code)).to_pylist()
        if _source_version(stream) != version:
            raise ValueError("listing identity directory changed")
        with path.open("rb") as current:
            if _source_version(current) != version:
                raise ValueError("listing identity directory replaced")
    matches = set()
    uncertain = False
    for row in rows:
        if row["listing_date"] is None:
            uncertain = True
            continue
        if row["listing_date"] > as_of:
            continue
        symbol, sep, suffix = (row["symbol"] or "").partition(".")
        if (row["relation_date"] is not None and row["relation_date"] > as_of
                or symbol != code or not sep or suffix not in _QUOTES):
            uncertain = True
            continue
        matches.add((row["symbol"], row["market"], row["listing_date"].isoformat(),
                     f"{symbol}.{_QUOTES[suffix]}"))
    status = ("ambiguous" if len(matches) > 1 else "unresolved" if uncertain
              else "unique" if matches else "not_found")
    candidate = None
    if status == "unique":
        registered, market, since, quote = next(iter(matches))
        candidate = dict(registered_symbol=registered, quote_symbol=quote, market=market, listing_date=since)
    return dict(status=status, code=code, as_of=as_of.isoformat(), source_version=version,
                candidate=candidate, proves_tradability=False, proves_trade_exchange=False)
