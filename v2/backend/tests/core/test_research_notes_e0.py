"""Package E0 core unit tests: Personal research notes & external signal links CRUD."""
from __future__ import annotations

from pathlib import Path
import sqlite3

from fastapi import HTTPException
from pydantic import ValidationError
import pytest

from app.api.research_notes import (
    NoteUpsertRequest,
    SignalLinkUpsertRequest,
    api_delete_external_signal_link,
    api_get_subject_research_notes,
    api_post_external_signal_link,
    api_put_subject_research_note,
)
from app.research_notes.service import (
    delete_external_signal_link,
    get_subject_research_notes,
    upsert_external_signal_link,
    upsert_subject_note,
)

pytestmark = pytest.mark.core


def test_schema_app_core_contains_e0_tables() -> None:
    schema_path = Path(__file__).resolve().parents[3] / "db" / "schema_app_core.sql"
    sql = schema_path.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS user_research_note_v1" in sql
    assert "CREATE TABLE IF NOT EXISTS user_external_signal_link_v1" in sql
    assert "DROP TABLE" not in sql.upper()


def test_research_notes_crud_idempotency_and_isolation(tmp_path: Path) -> None:
    db_path = tmp_path / "isolated_app.sqlite"

    # Read on non-existent DB is strictly read-only and returns empty
    empty = get_subject_research_notes("stock", "300308.SZ", db_path=db_path)
    assert empty["note_markdown"] == ""
    assert empty["signals"] == []
    assert empty["writes_performed"] is False
    assert empty["llm_calls"] == 0
    assert not db_path.exists()

    # Upsert note twice (idempotent)
    n1 = upsert_subject_note("stock", "300308.SZ", "## 初始跟踪\n光模块订单饱满", db_path=db_path)
    assert n1["note_markdown"] == "## 初始跟踪\n光模块订单饱满"
    assert n1["llm_calls"] == 0

    n2 = upsert_subject_note("stock", "300308.SZ", "## 更新跟踪\n1.6T 放量", db_path=db_path)
    assert n2["note_markdown"] == "## 更新跟踪\n1.6T 放量"

    # Upsert external signal link & idempotent update
    s1 = upsert_external_signal_link(
        "stock",
        "300308.SZ",
        source_category="us_equity",
        source_key="NVDA",
        display_label="NVIDIA (NVDA)",
        rationale_note="下游算力资本开支风向标",
        sort_order=1,
        db_path=db_path,
    )["signal"]
    assert s1["link_id"] >= 1
    assert s1["source_category"] == "us_equity"

    s1_updated = upsert_external_signal_link(
        "stock",
        "300308.SZ",
        source_category="us_equity",
        source_key="NVDA",
        display_label="英伟达 NVDA",
        rationale_note="GB200 出货节奏直接映射 800G/1.6T 需求",
        sort_order=0,
        db_path=db_path,
    )["signal"]
    assert s1_updated["link_id"] == s1["link_id"]
    assert s1_updated["display_label"] == "英伟达 NVDA"

    s2 = upsert_external_signal_link(
        "stock",
        "300308.SZ",
        source_category="commodity",
        source_key="CU",
        display_label="沪铜 CU",
        rationale_note="铜缆连接成本参考",
        sort_order=2,
        db_path=db_path,
    )["signal"]

    # Another subject is strictly isolated
    other = get_subject_research_notes("domain", "ai_server", db_path=db_path)
    assert other["note_markdown"] == ""
    assert other["signals"] == []

    # Read back stock subject
    loaded = get_subject_research_notes("stock", "300308.SZ", db_path=db_path)
    assert loaded["note_markdown"] == "## 更新跟踪\n1.6T 放量"
    assert [s["source_key"] for s in loaded["signals"]] == ["NVDA", "CU"]

    # Delete with wrong subject_key does NOT delete
    wrong_del = delete_external_signal_link("domain", "ai_server", s1["link_id"], db_path=db_path)
    assert wrong_del["deleted"] is False

    # Delete with matching subject_key succeeds
    ok_del = delete_external_signal_link("stock", "300308.SZ", s1["link_id"], db_path=db_path)
    assert ok_del["deleted"] is True

    after = get_subject_research_notes("stock", "300308.SZ", db_path=db_path)
    assert [s["link_id"] for s in after["signals"]] == [s2["link_id"]]

    # Verify SQLite integrity
    conn = sqlite3.connect(str(db_path))
    try:
        assert conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    finally:
        conn.close()


def test_research_notes_enum_validation_and_api_handlers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "api_notes.sqlite"
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(db_path))

    # Invalid subject_type raises ValueError in service and HTTPException(422) in handler
    with pytest.raises(ValueError, match="Invalid subject_type"):
        get_subject_research_notes("invalid_type", "abc", db_path=db_path)

    with pytest.raises(HTTPException) as exc_info:
        api_get_subject_research_notes("invalid_type", "abc")  # type: ignore[arg-type]
    assert exc_info.value.status_code == 422

    # Invalid source_category rejected by Pydantic with ValidationError (422 in FastAPI)
    with pytest.raises(ValidationError):
        SignalLinkUpsertRequest(
            source_category="crypto_invalid",  # type: ignore[arg-type]
            source_key="BTC",
            display_label="BTC",
        )

    # Valid API handler roundtrip
    put_res = api_put_subject_research_note(
        "chain_node",
        NoteUpsertRequest(note_markdown="节点跟踪笔记"),
        subject_key="ai_server::l2_optical",
    )
    assert put_res.ok is True
    assert put_res.data is not None
    assert put_res.data["note_markdown"] == "节点跟踪笔记"

    post_res = api_post_external_signal_link(
        "chain_node",
        SignalLinkUpsertRequest(
            source_category="macro_rate",
            source_key="CN_ERP_300",
            display_label="沪深300股债ERP",
            rationale_note="高估值成长节点对无风险利率敏感",
        ),
        subject_key="ai_server::l2_optical",
    )
    assert post_res.ok is True
    link_id = post_res.data["signal"]["link_id"]  # type: ignore[index]

    get_res = api_get_subject_research_notes("chain_node", "ai_server::l2_optical")
    assert get_res.ok is True
    assert len(get_res.data["signals"]) == 1  # type: ignore[index]

    del_res = api_delete_external_signal_link(
        "chain_node",
        subject_key="ai_server::l2_optical",
        link_id=link_id,
    )
    assert del_res.ok is True
    assert del_res.data["deleted"] is True  # type: ignore[index]
