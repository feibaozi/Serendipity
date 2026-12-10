import importlib.util
from pathlib import Path


_SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "probe_choice_sector_catalog.py"
_SPEC = importlib.util.spec_from_file_location("choice_sector_catalog_probe", _SCRIPT_PATH)
assert _SPEC and _SPEC.loader
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)


def _row(error_code: int, non_empty: bool) -> dict[str, object]:
    return {"error_code": error_code, "non_empty": non_empty}


def test_board_with_no_data_but_supported_parent_is_review_candidate():
    child = {
        "board_code": "004017005",
        "board_name": "其他互联网应用",
        "kind": "industry_l2",
        "parent_code": "004017",
    }
    result = _MODULE._assess_board_coverage(
        child,
        [_row(10000009, False), _row(10000009, False)],
        parent_status="supported",
    )

    assert result["status"] == "no_data_all_dates"
    assert result["parent_supported_child_no_data"] is True


def test_board_with_any_success_is_not_classified_as_unsupported():
    result = _MODULE._assess_board_coverage(
        {"board_code": "007001", "board_name": "概念", "kind": "concept_or_style"},
        [_row(10000009, False), _row(0, True)],
    )

    assert result["status"] == "partial"
    assert result["parent_supported_child_no_data"] is False


def test_declared_source_boundary_is_excluded_from_required_coverage():
    result = _MODULE._assess_board_coverage(
        {
            "board_code": "004017005",
            "board_name": "其他互联网应用",
            "kind": "industry_l2",
            "parent_code": "004017",
            "choice_coverage_policy": "excluded_from_required_coverage",
            "coverage_reason": "parent_supported_child_no_data",
        },
        [_row(10000009, False), _row(10000009, False)],
        parent_status="supported",
    )

    assert result["excluded_from_required_coverage"] is True
    assert result["coverage_reason"] == "parent_supported_child_no_data"


def test_early_history_gap_is_profiled_without_becoming_supported():
    result = _MODULE._assess_board_coverage(
        {"board_code": "007001", "board_name": "概念", "kind": "concept_or_style"},
        [
            {"error_code": 10000009, "non_empty": False, "trade_date": "2024-09-02"},
            {"error_code": 10000009, "non_empty": False, "trade_date": "2025-05-13"},
            {"error_code": 0, "non_empty": True, "trade_date": "2026-08-28"},
            {"error_code": 0, "non_empty": True, "trade_date": "2026-09-07"},
        ],
    )

    assert result["status"] == "partial"
    assert result["history_profile"] == "early_history_unavailable"
    assert result["earliest_success_date"] == "2026-08-28"


def test_period_specific_board_gets_review_hint_only():
    result = _MODULE._assess_board_coverage(
        {"board_code": "007626", "board_name": "2026一季报预增", "kind": "concept_or_style"},
        [
            {"error_code": 10000009, "non_empty": False, "trade_date": "2024-09-02"},
            {"error_code": 0, "non_empty": True, "trade_date": "2026-08-28"},
        ],
    )

    assert result["history_review_reason"] == "period_specific_or_dynamic"
    assert result["status"] == "partial"
