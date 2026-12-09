"""Source and resource errors remain actionable on the normal role receipt path."""
import pytest

from app.api import research_team_tools as tools
from test_library_metadata_tools import initial_owner, lead_start, env
from test_team_role_receipt_boundaries import prepare_data


@pytest.mark.parametrize("reason,code", [
    ("library candidate exceeds bounded partition scope", "partition_limit"),
    ("library source partition differs from its .sku manifest", "source_version_changed"),
])
def test_key_diagnostic_error_keeps_its_source_category(initial_owner, monkeypatch, reason, code):
    scene = initial_owner
    task, packet = prepare_data(scene)
    raw = dict(tool_request=dict(op="library_key_diagnostics", candidate_id="library_" + "a" * 64,
        symbol_field="symbol", date_field="d", start="2026-02-01", end="2026-02-03"))
    scene["outputs"].append(raw)
    assert scene["provider"].role("data", packet) == raw

    def fail_source(*args, **kwargs):
        raise ValueError(reason)

    monkeypatch.setattr(tools, "_perform", fail_source)
    result = tools.accept(scene["root"], scene["project"], scene["version"], task["task_id"],
        packet["binding"], scene["chain"], 1, raw, turn=0)
    assert result["status"] == "rejected" and result["code"] == code
    assert result["reason"] == reason
    assert result["formal_execution_authorized"] is False
