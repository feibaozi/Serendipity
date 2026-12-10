from datetime import date
from types import SimpleNamespace
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from app.research_lab import catalogue_profile


def test_integer_key_row_group_filter_returns_original_typed_rows(tmp_path):
    path = tmp_path / "keys.parquet"
    pq.write_table(pa.table({"key": [123, 456], "day": [date(2026, 1, 2)] * 2,
                            "value": [2.0, 3.0]}), path)
    spec = SimpleNamespace(symbol_field="key", date_field="day", fields=["value"],
                           symbols=["123"], start="2026-01-01", end="2026-01-31")
    result, rows = catalogue_profile.scan(path, spec, retain_rows=True)
    assert result["matching_rows"] == 1
    assert result["invalid_key_rows"] == 0
    assert result["coverage"]["123"]["date_count"] == 1
    assert rows.to_pylist()[0]["key"] == 123


def test_string_key_leading_zero_is_preserved(tmp_path):
    path = tmp_path / "keys.parquet"
    pq.write_table(pa.table({"key": ["00123", "123"], "day": [date(2026, 1, 2)] * 2,
                            "value": [2.0, 3.0]}), path)
    spec = SimpleNamespace(symbol_field="key", date_field="day", fields=["value"],
                           symbols=["00123"], start="2026-01-01", end="2026-01-31")
    result, rows = catalogue_profile.scan(path, spec, retain_rows=True)
    assert result["matching_rows"] == 1
    assert rows.to_pylist()[0]["key"] == "00123"


def test_invalid_integer_filter_is_actionable(tmp_path):
    path = tmp_path / "keys.parquet"
    pq.write_table(pa.table({"key": [123, 456], "day": [date(2026, 1, 2)] * 2,
                            "value": [2.0, 3.0]}), path)
    spec = SimpleNamespace(symbol_field="key", date_field="day", fields=["value"],
                           symbols=["not_an_integer"], start="2026-01-01", end="2026-01-31")
    with pytest.raises(ValueError, match="symbol.*type"):
        catalogue_profile.scan(path, spec)
