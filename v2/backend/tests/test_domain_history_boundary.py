from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.domains import catalog
from app.domains.configuration import validate_domain_draft
from app.shared.domain.domain_loader import DomainLoader
from app.signals import historical_replay_readiness


def test_configured_domains_have_explicit_history_boundaries():
    rows = catalog.list_domains()
    visible = [row for row in rows if row.get("domain_id")]

    assert all(row.get("history", {}).get("strict_ready") is True for row in visible)
    assert all(row.get("history", {}).get("effective_from") for row in visible)


def test_domain_loader_rejects_missing_history(tmp_path: Path):
    domain_file = tmp_path / "demo.yaml"
    domain_file.write_text(
        "domain:\n  id: demo\n  name: Demo\nchains: []\n",
        encoding="utf-8",
    )

    try:
        DomainLoader(str(tmp_path)).load("demo")
    except ValueError as exc:
        assert "history" in str(exc)
    else:
        raise AssertionError("missing history metadata must be rejected")


def test_creation_gate_reports_missing_history_before_save():
    result = validate_domain_draft(
        domain_id="demo",
        domain_yaml="domain:\n  id: demo\n  name: Demo\nchains:\n  - chains/demo.json\n",
        chain_json='{"chain_id":"demo","layers":[{"layer":0,"name":"root","nodes":[{"id":"root","name":"Root","parent":null}]}]}',
    )

    codes = {issue["code"] for issue in result["issues"]}
    assert result["passed"] is False
    assert "DOMAIN_HISTORY_MISSING" in codes


def test_history_layer_blocks_before_config_effective_date(monkeypatch):
    monkeypatch.setattr(
        historical_replay_readiness,
        "get_domain_history_metadata",
        lambda domain_id: {
            "policy_version": "domain_history_policy_v1",
            "status": "passed",
            "strict_ready": True,
            "effective_from": "2026-07-15",
            "config_version": "domain_config_20260715_v1",
            "chain_version": "chain_config_20260715_v1",
            "blocking_reasons": [],
        },
    )

    blocked = historical_replay_readiness._domain_history_layer(domain_id="demo", start_date="2026-07-14")
    passed = historical_replay_readiness._domain_history_layer(domain_id="demo", start_date="2026-07-15")

    assert blocked["status"] == "blocked"
    assert "domain_config_not_effective_on_start" in blocked["blocking_reasons"]
    assert passed["status"] == "passed"
    assert passed["config_version"] == "domain_config_20260715_v1"
