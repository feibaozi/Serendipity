"""Bounded local lookup of source-native index identifiers, not market observations."""
import re
import unicodedata

import pyarrow as pa
import pyarrow.parquet as pq

from . import intraday_catalogue
from .intraday_window import _source_version


def _key(value):
    return unicodedata.normalize("NFKC", value).strip().casefold()


def lookup_industry_index(query, *, expected_source_version=None):
    """Return exact local name/code matches; do not translate to a quote symbol."""
    if not isinstance(query, str) or not 1 <= len(query) <= 64 or not _key(query):
        raise ValueError("provide one bounded index name or source code")
    path, fields = intraday_catalogue._partition("industry_directory", "all")
    with path.open("rb") as stream:
        version = _source_version(stream)
        if expected_source_version is not None and expected_source_version != version:
            raise ValueError("identifier directory changed")
        with pq.ParquetFile(stream) as file:
            schema = file.schema_arrow
            if any(name not in schema.names or schema.field(name).type != pa.string() for name in fields):
                raise ValueError("unsupported identifier directory columns")
            columns = [schema.get_field_index(name) for name in fields]
            if (file.metadata.num_rows > 4096 or file.num_row_groups > 32 or sum(
                file.metadata.row_group(i).column(j).total_uncompressed_size
                for i in range(file.num_row_groups) for j in columns
            ) > 1024 * 1024):
                raise ValueError("identifier directory exceeds local lookup budget")
            rows = file.read(columns=list(fields)).to_pylist()
        if _source_version(stream) != version:
            raise ValueError("identifier directory changed")
        with path.open("rb") as current:
            if _source_version(current) != version:
                raise ValueError("identifier directory replaced")
    target = _key(query)
    matches = set()
    for row in rows:
        code, name, kind = (row[field] for field in fields)
        if (not code or not name or not kind or len(name) > 100 or len(kind) > 40
                or not re.fullmatch(r"[0-9]{6}(?:\.SI)?", code)):
            continue
        if target in (_key(code), _key(name)):
            matches.add((code, name, kind))
    if len(matches) > 8:
        return dict(status="too_many_matches", source_version=version, matches=[])
    return dict(status="matched" if len(matches) == 1 else "ambiguous" if matches else "not_found",
                source_version=version,
                matches=[dict(code=code, name=name, kind=kind) for code, name, kind in sorted(matches)])
