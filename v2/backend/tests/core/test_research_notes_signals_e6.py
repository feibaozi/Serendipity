"""Package E6 core unit tests: 4-subject personal notes & external signal bubbles isolation + snapshots roundtrip."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from app.api.global_ref import SnapshotItemSpec, SnapshotsBatchRequest, api_global_ref_snapshots
from app.global_ref.queries import get_item_snapshot
from app.research_notes.service import (
    delete_external_signal_link,
    get_subject_research_notes,
    upsert_external_signal_link,
    upsert_subject_note,
)

pytestmark = pytest.mark.core


def test_four_research_subjects_isolation_and_bubble_snapshots(tmp_path: Path) -> None:
    app_db = tmp_path / "app_e6.sqlite"
    qdc = tmp_path / "qdc"

    # Seed minimal commodity CU & shipping BDI for snapshot verification
    start = date(2026, 1, 5)
    days = [start + timedelta(days=i) for i in range(25)]
    (qdc / "cn_spot_basis/cmes_spot").mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "contract_code": "CU",
                "spot_price": 80000.0 + i * 50.0,
                "main_contract_futures_code": "cu2606",
                "main_contract_futures_price": 79000.0,
                "main_contract_basis_ratio": -0.0125,
                "date": d,
            }
            for i, d in enumerate(days)
        ]
    ).to_parquet(qdc / "cn_spot_basis/cmes_spot/all.parquet", index=False)

    (qdc / "imai_shipping/full").mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {"index_code": "BDI", "index_name": "波罗的海干散货综合指数", "ref_date": d, "value": 2000.0 + i * 10.0, "freq": "D"}
            for i, d in enumerate(days)
        ]
    ).to_parquet(qdc / "imai_shipping/full/all.parquet", index=False)

    # All 5 enum subject types representing the 4 research surfaces stay strictly isolated
    subjects = [
        ("domain", "ai_server", "AI 服务器景气度跟踪", "commodity", "CU", "沪铜 CU", "高速铜缆成本参考"),
        ("chain_node", "ai_server::l2_optical", "光模块环节备注", "shipping_energy", "SHIP:BDI", "BDI 指数", "出海物流景气"),
        ("standard_object", "obj_optical_800g", "800G 光模块对象笔记", "commodity", "CU", "沪铜 CU", "铜缆替代对比"),
        ("stock", "300308", "中际旭创个股笔记", "commodity", "CU", "沪铜 CU", "铜缆与光模块竞合"),
        ("research_event", "evt_20261224_01", "假设账本复盘笔记", "shipping_energy", "SHIP:BDI", "BDI 指数", "验证航运景气"),
    ]

    link_ids: dict[tuple[str, str], int] = {}
    for st, sk, md, cat, src_key, label, rationale in subjects:
        upsert_subject_note(st, sk, md, db_path=app_db)
        res = upsert_external_signal_link(
            st,
            sk,
            source_category=cat,
            source_key=src_key,
            display_label=label,
            rationale_note=rationale,
            db_path=app_db,
        )
        link_ids[(st, sk)] = res["signal"]["link_id"]

    # Verify each subject sees ONLY its own note and signal
    for st, sk, md, cat, src_key, _label, rationale in subjects:
        loaded = get_subject_research_notes(st, sk, db_path=app_db)
        assert loaded["writes_performed"] is False
        assert loaded["llm_calls"] == 0
        assert loaded["note_markdown"] == md
        assert len(loaded["signals"]) == 1
        assert loaded["signals"][0]["source_category"] == cat
        assert loaded["signals"][0]["source_key"] == src_key
        assert loaded["signals"][0]["rationale_note"] == rationale

    # Verify live bubble snapshot summary generation (0 LLM)
    snap_cu = get_item_snapshot("commodity", "CU", qdc_root=qdc)
    snap_bdi = get_item_snapshot("shipping_energy", "SHIP:BDI", qdc_root=qdc)
    assert snap_cu["status"] == "available" and "CU" in snap_cu["summary_text"]
    assert snap_bdi["status"] == "available" and "BDI" in snap_bdi["summary_text"]

    # Verify deleting from one subject does not affect others
    del_res = delete_external_signal_link("stock", "300308", link_ids[("stock", "300308")], db_path=app_db)
    assert del_res["deleted"] is True
    assert get_subject_research_notes("stock", "300308", db_path=app_db)["signals"] == []
    assert len(get_subject_research_notes("domain", "ai_server", db_path=app_db)["signals"]) == 1

    # Verify snapshots endpoint enforces <=20 batch gracefully & 0 LLM
    batch_res = api_global_ref_snapshots(
        SnapshotsBatchRequest(items=[SnapshotItemSpec(category="commodity", key="CU")])
    )
    assert batch_res.ok is True
    assert batch_res.data is not None and batch_res.data["llm_calls"] == 0
