from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def _load_fixture_module():
    project_root = Path(__file__).resolve().parents[3]
    script_path = project_root / "v2" / "scripts" / "seed_historical_linkage_fixture.py"
    spec = importlib.util.spec_from_file_location("historical_linkage_fixture", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load fixture script: {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fixture_covers_succeeded_partial_and_blocked_paths(tmp_path: Path):
    fixture = _load_fixture_module()
    result = fixture.build_fixture(tmp_path / "historical_linkage_fixture.db")

    assert result["production_db_touched"] is False
    assert [item["status"] for item in result["audits"]] == [
        "succeeded",
        "partial",
        "blocked",
    ]
    assert result["audits"][1]["alignment"]["stage_reference_mismatch_count"] == 1
    assert result["audits"][2]["gate"]["blocking_reasons"] == [
        "chain_opportunity_target_coverage_missing"
    ]
    with pytest.raises(FileExistsError):
        fixture.build_fixture(tmp_path / "historical_linkage_fixture.db")
    production_path = Path(fixture.PROJECT_ROOT) / "data" / "serendipity_v2.db"
    with pytest.raises(ValueError):
        fixture.build_fixture(production_path)
