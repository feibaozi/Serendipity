"""Package E5 core unit tests: 6 external reference categories, 0-LLM rules, 403 LLM gate, 13F lag, verbatim sanctions."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sqlite3

from fastapi import HTTPException
import pandas as pd
import pytest

from app.api.global_ref import (
    GlobalRefAiBriefRequest,
    SnapshotsBatchRequest,
    SnapshotItemSpec,
    api_global_ref_ai_brief,
    api_global_ref_snapshots,
)
from app.global_ref.impact_rules import evaluate_rule_reading, search_related_local_news
from app.global_ref.queries import get_item_detail, get_item_snapshot, search_catalog
from app.market_cockpit.store import connect_cockpit_rw, ensure_cockpit_schema

pytestmark = pytest.mark.core


def _wpq(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def _seed_qdc_fixture(tmp_path: Path) -> tuple[Path, Path]:
    qdc = tmp_path / "qdc"
    cockpit_db = tmp_path / "market_cockpit.sqlite"
    start = date(2026, 1, 5)
    days = [start + timedelta(days=i) for i in range(30)]

    # 1. Commodity CU: rising spot premium (last day at 100% 3Y rank) + 20% destock
    _wpq(
        qdc / "cn_spot_basis/cmes_spot/all.parquet",
        pd.DataFrame(
            [
                {
                    "contract_code": "CU",
                    "spot_price": 80000.0 + i * 100.0,
                    "main_contract_futures_code": "cu2606",
                    "main_contract_futures_price": 80000.0 - i * 50.0,
                    "main_contract_basis_ratio": -0.001 * (i + 1),
                    "date": d,
                }
                for i, d in enumerate(days)
            ]
        ),
    )
    _wpq(
        qdc / "cn_futures_inventory/full/all.parquet",
        pd.DataFrame(
            [{"date": d, "variety": "沪铜", "stock": 10000.0 - i * 100.0, "change": -100.0} for i, d in enumerate(days)]
        ),
    )

    # 2. Shipping BDI
    _wpq(
        qdc / "imai_shipping/full/all.parquet",
        pd.DataFrame(
            [{"index_code": "BDI", "index_name": "波罗的海干散货综合指数", "ref_date": d, "value": 1500.0 + i * 20.0, "freq": "D"} for i, d in enumerate(days)]
        ),
    )

    # 3. US Equity NVDA + ratios + 13F with accession & 45d disclosure lag
    _wpq(
        qdc / "us_stocks_1d/full/2026.parquet",
        pd.DataFrame([{"ticker": "NVDA", "date": d, "open": 120.0, "high": 125.0, "low": 118.0, "close": 120.0 + i * 1.2, "volume": 1e7, "adj_factor": 1.0} for i, d in enumerate(days)]),
    )
    _wpq(
        qdc / "us_fundamentals/tickers/all.parquet",
        pd.DataFrame([{"cik": 1045810, "ticker": "NVDA", "title": "NVIDIA CORP"}]),
    )
    _wpq(
        qdc / "us_fundamentals/us_ratios/2026.parquet",
        pd.DataFrame([
            {"cik": 1045810, "name": "NVIDIA CORP", "period_end": date(2026, 7, 31), "period_type": "quarterly", "gross_margin": 0.75, "operating_margin": 0.62, "net_margin": 0.55, "roe": 0.28},
            {"cik": 1045810, "name": "NVIDIA CORP", "period_end": date(2026, 4, 30), "period_type": "quarterly", "gross_margin": 0.72, "operating_margin": 0.60, "net_margin": 0.53, "roe": 0.26},
        ]),
    )
    _wpq(
        qdc / "imai_insthold/us_13f_holding/2026.parquet",
        pd.DataFrame([
            {"period": date(2026, 9, 30), "cik": 1001, "manager_name": "VANGUARD GROUP INC", "accession": "0001001-26-000010", "cusip": "67066G104", "issuer": "NVIDIA CORP", "value_usd_k": 50000000.0, "shares": 400000000.0, "putcall": None},
            {"period": date(2026, 9, 30), "cik": 1002, "manager_name": "BLACKROCK INC", "accession": "0001002-26-000011", "cusip": "67066G104", "issuer": "NVIDIA CORP", "value_usd_k": 45000000.0, "shares": 360000000.0, "putcall": None},
            {"period": date(2026, 6, 30), "cik": 1001, "manager_name": "VANGUARD GROUP INC", "accession": "0001001-26-000005", "cusip": "67066G104", "issuer": "NVIDIA CORP", "value_usd_k": 48000000.0, "shares": 390000000.0, "putcall": None},
        ]),
    )

    # 4. HK 00700 daily + CCASS
    _wpq(
        qdc / "cn_hk_ccass/hk_basic/all.parquet",
        pd.DataFrame([{"ts_code": "00700.HK", "name": "腾讯控股", "enname": "TENCENT", "cn_spell": "TXKG"}]),
    )
    _wpq(
        qdc / "hk_daily/full/2026.parquet",
        pd.DataFrame([{"symbol": "00700", "trade_date": d.isoformat(), "close": 380.0 + i * 0.5, "pct_chg": 0.4} for i, d in enumerate(days)]),
    )
    _wpq(
        qdc / "cn_hk_ccass/ccass_hold/2026.parquet",
        pd.DataFrame([{"trade_date": d, "ts_code": "00700.HK", "name": "腾讯控股", "shareholding": 7000000000 + i * 1000000, "hold_nums": 500, "hold_ratio": 76.0 + i * 0.04} for i, d in enumerate(days)]),
    )

    # 5. Tariff HS6 & Sanction entity (verbatim fields)
    _wpq(
        qdc / "intl_tariff/tariff_hs6_current/all.parquet",
        pd.DataFrame([
            {"economy": "USA", "hs6": "854231", "rate_avg": 0.0, "n_lines": 14, "n_rated": 14, "n_specific": 0, "n_ch99": 2, "source": "USITC HTS", "observed_at": "2026-12-01"},
            {"economy": "EU", "hs6": "854231", "rate_avg": 0.0, "n_lines": 3, "n_rated": 3, "n_specific": 0, "n_ch99": 0, "source": "EU CN", "observed_at": "2026-12-01"},
        ]),
    )
    _wpq(
        qdc / "intl_trade_measures/sanction_entity/all.parquet",
        pd.DataFrame([
            {
                "_id": "30947",
                "source": "CMIC List - Treasury",
                "entity_number": "30947",
                "type": "Entity",
                "programs": "CMIC-EO13959",
                "name": "SAMPLE TECH CORP.",
                "title": "",
                "addresses": "Shenzhen, China",
                "alt_names": "Sample Holdings Co Ltd",
                "citizenships": "",
                "source_list_url": "https://example.org/cmic",
                "start_date": "2021-06-03",
                "end_date": "",
                "remarks": "Exact verbatim statutory remark text.",
                "observed_at": "2026-12-01",
            }
        ]),
    )

    # 6. Macro ERP panel in isolated cockpit DB
    conn = connect_cockpit_rw(cockpit_db)
    try:
        ensure_cockpit_schema(conn)
        conn.executemany(
            """
            INSERT INTO market_macro_erp_panel (trade_day, hs300_pe_ttm, hs300_earnings_yield_pct, cn_10y_yield, erp_pct, us_10y_real_yield, usdcnh_close)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [(d.isoformat(), 12.5, 8.0, 1.55, 6.45 + i * 0.01, 2.1, 7.22) for i, d in enumerate(days)],
        )
        conn.commit()
    finally:
        conn.close()

    # Local QDC news sample for 0-LLM corroboration
    _wpq(
        qdc / "imai_news/full/2026-12.parquet",
        pd.DataFrame([
            {"news_id": "n1", "source": "cls", "title": "沪铜现货偏紧去库加速，电力设备需求稳健", "available_date": "2026-12-22"},
            {"news_id": "n2", "source": "em", "title": "英伟达 NVDA 下一代算力芯片出货预期上调", "available_date": "2026-12-22"},
        ]),
    )
    return qdc, cockpit_db


def test_global_ref_six_categories_rules_13f_lag_and_verbatim_sanction(tmp_path: Path) -> None:
    qdc, cockpit_db = _seed_qdc_fixture(tmp_path)

    # 1. Commodity CU -> tight spot + destock rule triggered + related news found
    cu = get_item_detail("commodity", "CU", qdc_root=qdc)
    assert cu["status"] == "available"
    cu_rules = evaluate_rule_reading(cu)
    assert cu_rules["llm_calls"] == 0
    assert any(r["rule_id"] == "commodity_tight_spot_and_destock" for r in cu_rules["rules"])
    assert "上游铜矿/冶炼" in cu_rules["affected_sectors"]
    cu_news = search_related_local_news("commodity", "CU", cu["label"], app_db_path=tmp_path / "none.sqlite", qdc_root=qdc)
    assert len(cu_news) >= 1 and "沪铜" in cu_news[0]["title"]

    # 2. Shipping BDI
    bdi = get_item_detail("shipping_energy", "SHIP:BDI", qdc_root=qdc)
    assert bdi["status"] == "available"
    assert bdi["metrics"]["chg_4w_pct"] is not None

    # 3. US Equity NVDA -> 13F accession + 45-day disclosure lag explicitly present
    nvda = get_item_detail("us_equity", "NVDA", qdc_root=qdc)
    assert nvda["status"] == "available"
    assert nvda["metrics"]["inst_holder_count"] == 2
    assert nvda["metrics"]["inst_holder_count_prev"] == 1
    assert "45" in nvda["glassbox"]["lineage"]["availability_note"]
    f13_table = next(t for t in nvda["tables"] if "13F" in t["title"])
    assert any("0001001-26-000010" in str(row) for row in f13_table["rows"])

    # 4. HK CCASS 00700
    hk = get_item_detail("hk_ccass", "00700", qdc_root=qdc)
    assert hk["status"] == "available"
    assert hk["metrics"]["ccass_ratio_chg_20d_pp"] is not None

    # 5. Tariff HS6 & Sanction verbatim preservation
    trf = get_item_detail("tariff_sanction", "TARIFF:USA:854231", qdc_root=qdc)
    assert trf["status"] == "available"
    assert trf["metrics"]["n_ch99"] == 2
    trf_rules = evaluate_rule_reading(trf)
    assert any(r["rule_id"] == "tariff_ch99_extra_duty" for r in trf_rules["rules"])

    sanc = get_item_detail("tariff_sanction", "SANCTION:30947", qdc_root=qdc)
    assert sanc["status"] == "available"
    assert sanc["raw_fields"]["name"] == "SAMPLE TECH CORP."
    assert sanc["raw_fields"]["alt_names"] == "Sample Holdings Co Ltd"
    assert sanc["raw_fields"]["programs"] == "CMIC-EO13959"
    assert sanc["raw_fields"]["remarks"] == "Exact verbatim statutory remark text."

    # 6. Macro rate reusing E1 panel
    mac = get_item_detail("macro_rate", "CN_ERP_300", cockpit_db_path=cockpit_db)
    assert mac["status"] == "available"
    assert mac["metrics"]["value"] == pytest.approx(6.74, abs=1e-2)

    # Catalog & snapshots
    cat_us = search_catalog("us_equity", q="NV", qdc_root=qdc)
    assert len(cat_us) == 1 and cat_us[0]["key"] == "NVDA"
    snap = get_item_snapshot("commodity", "CU", qdc_root=qdc)
    assert snap["status"] == "available" and "CU" in snap["summary_text"]


def test_global_ref_ai_brief_requires_confirm_paid_llm_403_gate() -> None:
    with pytest.raises(HTTPException) as exc_info:
        api_global_ref_ai_brief(
            GlobalRefAiBriefRequest(category="commodity", key="CU", confirm_paid_llm=False)
        )
    assert exc_info.value.status_code == 403

    # Snapshots batch handles empty cleanly with 0 LLM calls
    res = api_global_ref_snapshots(SnapshotsBatchRequest(items=[]))
    assert res.ok is True
    assert res.data is not None and res.data["llm_calls"] == 0
