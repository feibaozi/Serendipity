import sqlite3

import pytest

from app.platform_data.daily_store import (
    initialize, import_daily, read_daily, read_pending, acknowledge_pending,
)


def row(day="2026-09-01", volume=100):
    return dict(instrument_id="600519.SH", trade_day=day, open=10, high=12,
                low=9, close=11, volume=volume, amount=1100)


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "facts.sqlite"
    initialize(path)
    return path


def read(store, publication_id=None):
    return read_daily(store, instrument_id="600519.SH", start="2026-09-01",
                      end="2026-09-30", publication_id=publication_id)


def test_revision_replay_and_frozen_read(store):
    first = import_daily(store, [row(), row()], batch_key="first")
    assert first["inserted"] == 1 and first["duplicate_rows"] == 1
    assert import_daily(store, [row()], batch_key="first")["reused"]
    same = import_daily(store, [row()], batch_key="renamed-file")
    assert same["unchanged"] == 1 and same["revised"] == 0
    revised = import_daily(store, [row(volume=200), row("2026-09-02")], batch_key="corrected")
    assert revised["revised"] == revised["inserted"] == 1
    assert read(store, first["id"])[0]["volume"] == 100
    assert read(store, same["id"])[0]["publication_id"] == first["id"]
    assert len(read(store)) == 2 and read(store)[0]["volume"] == 200
    with sqlite3.connect(store) as conn:
        assert conn.execute("SELECT COUNT(*) FROM daily_revision").fetchone()[0] == 3


def test_conflicts_and_reused_key_do_not_change_store(store):
    import_daily(store, [row()], batch_key="first")
    with pytest.raises(ValueError, match="Conflicting"):
        import_daily(store, [row(), row(volume=200)], batch_key="conflict")
    with pytest.raises(ValueError, match="different input"):
        import_daily(store, [row(volume=200)], batch_key="first")
    assert read(store)[0]["volume"] == 100
    with sqlite3.connect(store) as conn:
        assert conn.execute("SELECT COUNT(*) FROM daily_publication").fetchone()[0] == 1


def test_partial_batch_failure_is_rolled_back(store):
    import_daily(store, [row()], batch_key="first")
    with sqlite3.connect(store) as conn:
        conn.execute("CREATE TRIGGER fail_second BEFORE INSERT ON daily_revision "
                     "WHEN new.trade_day='2026-09-02' BEGIN SELECT RAISE(ABORT,'injected failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="injected failure"):
        import_daily(store, [row(volume=200), row("2026-09-02")], batch_key="failure")
    assert read(store)[0]["volume"] == 100
    with sqlite3.connect(store) as conn:
        assert conn.execute("SELECT COUNT(*) FROM daily_publication").fetchone()[0] == 1


def test_missing_keys_are_preserved_and_unknown_version_fails(store):
    first = import_daily(store, [row(), row("2026-09-02")], batch_key="first")
    import_daily(store, [row(volume=0)], batch_key="partial")
    assert len(read(store)) == 2 and read(store)[0]["volume"] == 0
    assert read(store, first["id"])[0]["volume"] == 100
    with pytest.raises(ValueError, match="Unknown publication"):
        read(store, 999)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, True, "100"])
def test_invalid_values_cannot_publish(store, value):
    with pytest.raises(ValueError):
        import_daily(store, [row(volume=value)], batch_key="invalid")
    assert read(store) == []


def test_publication_retains_and_checks_input_manifest(store):
    manifest = {"files": [{"path": "full/2026-09.parquet", "sha256": "original"}],
                "volume_unit": "shares"}
    first = import_daily(store, [row()], batch_key="with-inputs", input_manifest=manifest)
    import json
    assert json.loads(first["input_manifest"]) == manifest
    assert import_daily(store, [row()], batch_key="with-inputs", input_manifest=manifest)["reused"]
    with pytest.raises(ValueError, match="different input"):
        import_daily(store, [row()], batch_key="with-inputs",
                     input_manifest={"files": [], "volume_unit": "shares"})
    assert read(store, first["id"])[0]["volume"] == 100


def test_pending_only_tracks_changed_keys_and_survives_reopen(store):
    first = import_daily(store, [row(), row("2026-09-02")], batch_key="first")
    assert read_pending(store)[0]["publication_id"] == first["id"]
    import_daily(store, [row(), row("2026-09-02")], batch_key="same-values")
    assert len(read_pending(store)) == 1
    revised = import_daily(store, [row(volume=200), row("2026-09-02")], batch_key="revision")
    initialize(store)
    pending = read_pending(store)
    assert [p["publication_id"] for p in pending] == [first["id"], revised["id"]]
    assert pending[1]["changed_keys"] == [{"instrument_id": "600519.SH", "trade_day": "2026-09-01"}]
    assert pending[1]["revised"] == 1 and pending[1]["inserted"] == 0
    assert acknowledge_pending(store, first["id"])
    assert not acknowledge_pending(store, first["id"])
    assert read_pending(store, limit=1)[0]["publication_id"] == revised["id"]
    import_daily(store, [row(), row("2026-09-02")], batch_key="first")
    assert len(read_pending(store)) == 1
    with pytest.raises(ValueError, match="Unknown pending"):
        acknowledge_pending(store, 999)


def test_pending_failure_rolls_back_facts_and_publication(store):
    first = import_daily(store, [row()], batch_key="first")
    with sqlite3.connect(store) as conn:
        conn.execute("CREATE TRIGGER fail_pending BEFORE INSERT ON daily_pending "
                     "BEGIN SELECT RAISE(ABORT,'pending failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="pending failure"):
        import_daily(store, [row(volume=200)], batch_key="failure")
    assert read(store)[0]["volume"] == 100
    assert [p["publication_id"] for p in read_pending(store)] == [first["id"]]
    with sqlite3.connect(store) as conn:
        assert conn.execute("SELECT COUNT(*) FROM daily_publication").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM daily_revision").fetchone()[0] == 1
