from __future__ import annotations

import pandas as pd


def test_sector_catalog_backfill_dry_run_maps_provider_types_without_writing(monkeypatch):
    import app.market_universe.sector_catalog_backfill as backfill

    monkeypatch.setattr(
        backfill,
        "query_tushare_df_paginated",
        lambda *args, **kwargs: pd.DataFrame(
            [
                {"ts_code": "700301.TI", "name": "Energy", "type": "I", "exchange": "A"},
                {"ts_code": "885800.TI", "name": "AI Hardware", "type": "N", "exchange": "A"},
                {"ts_code": "882001.TI", "name": "Anhui", "type": "R", "exchange": "A"},
                {"ts_code": "861018.TI", "name": "US Industry", "type": "I", "exchange": "US"},
            ]
        ),
    )
    writes: list[list[dict]] = []
    monkeypatch.setattr(backfill, "upsert_sector_registry_records", lambda records, **kwargs: writes.append(records))

    result = backfill.backfill_sector_catalog(confirm_write=False)

    assert result["status"] == "ready"
    assert result["normalized_count"] == 3
    assert result["excluded_non_target_market_count"] == 1
    assert result["exchange_counts"] == {"A": 3, "US": 1}
    assert result["internal_type_counts"] == {"board": 1, "concept": 1, "industry": 1}
    assert result["writes_performed"] is False
    assert writes == []


def test_sector_catalog_backfill_confirm_write_is_idempotent_at_writer_boundary(monkeypatch):
    import app.market_universe.sector_catalog_backfill as backfill

    monkeypatch.setattr(
        backfill,
        "query_tushare_df_paginated",
        lambda *args, **kwargs: pd.DataFrame(
            [{"ts_code": "700301.TI", "name": "Energy", "type": "I", "exchange": "A"}]
        ),
    )
    captured: dict = {}

    def fake_write(records, **kwargs):
        captured["records"] = records
        captured["kwargs"] = kwargs
        return {"written_count": len(records)}

    monkeypatch.setattr(backfill, "upsert_sector_registry_records", fake_write)
    monkeypatch.setattr(
        backfill,
        "_prune_catalog_to_target",
        lambda records: {"pruned_registry_count": 0, "pruned_alias_count": 0, "pruned_membership_count": 0, "pruned_daily_count": 0},
    )

    result = backfill.backfill_sector_catalog(confirm_write=True)

    assert result["status"] == "succeeded"
    assert result["writes_performed"] is True
    assert captured["records"][0]["sector_type"] == "industry"
    assert captured["kwargs"]["source_id"] == "tushare/ths_index"
    assert result["prune_result"]["pruned_registry_count"] == 0


def test_sector_catalog_backfill_rejects_missing_exchange(monkeypatch):
    import app.market_universe.sector_catalog_backfill as backfill

    monkeypatch.setattr(
        backfill,
        "query_tushare_df_paginated",
        lambda *args, **kwargs: pd.DataFrame(
            [{"ts_code": "700301.TI", "name": "Energy", "type": "I"}]
        ),
    )

    result = backfill.fetch_sector_catalog()

    assert result["status"] == "failed"
    assert result["invalid_count"] == 1
    assert result["invalid_records"][0]["reason"] == "missing_sector_identity"
