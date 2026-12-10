import importlib.util
from pathlib import Path


_SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "audit_choice_stock_mapping.py"
_SPEC = importlib.util.spec_from_file_location("choice_mapping_audit", _SCRIPT_PATH)
assert _SPEC and _SPEC.loader
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)

_classify_unmatched_code = _MODULE._classify_unmatched_code
_has_non_null_value = _MODULE._has_non_null_value


def test_choice_mapping_classifies_non_target_and_unverified_codes():
    master = {"000001": {"stock_code": "000001"}}

    assert _classify_unmatched_code("200001", master, "no_observation") == "excluded_non_a_share"
    assert _classify_unmatched_code("000002", master, "observed") == "local_master_gap"
    assert _classify_unmatched_code("000003", master, "no_observation") == "source_outside_current_universe"
    assert _classify_unmatched_code("000004", master, "not_probed") == "unverified_unmatched"


def test_choice_mapping_non_null_value_handles_empty_quote_payloads():
    assert _has_non_null_value({"000001.SZ": [[None]]}) is False
    assert _has_non_null_value({"000001.SZ": [[12.3]]}) is True
    assert _has_non_null_value([]) is False
