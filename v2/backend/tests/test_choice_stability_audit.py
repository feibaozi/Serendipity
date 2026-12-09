def _audit_report(status="passed"):
    return {
        "status": status,
        "read_only": True,
        "writes_performed": False,
        "sources": [
            {"source_id": "choice/sector/catalog", "status": status},
            {
                "source_id": "choice/sector/daily",
                "status": status,
                "trade_dates": [{"trade_date": "2026-09-10", "coverage_pct": 100.0}],
            },
            {"source_id": "choice/sector/membership", "status": status, "coverage_pct": 100.0},
            {"source_id": "choice/sector/history", "status": status},
        ],
    }


def test_resolve_trade_dates_rejects_mixed_inputs():
    from scripts.audit_choice_stability import resolve_trade_dates

    try:
        resolve_trade_dates(dates=["2026-09-10"], start_date="2026-09-09", end_date="2026-09-10")
    except ValueError as exc:
        assert "不能同时" in str(exc)
    else:
        raise AssertionError("mixed date inputs should be rejected")


def test_stability_report_requires_choice_sources_only():
    from scripts.audit_choice_stability import build_stability_report

    report = build_stability_report(
        ["2026-09-10"],
        audit_runner=lambda **_: _audit_report(),
    )

    assert report["status"] == "passed"
    assert report["read_only"] is True
    assert report["writes_performed"] is False
    assert report["passed_date_count"] == 1
    assert report["date_results"][0]["daily_coverage_pct"] == 100.0


def test_stability_report_flags_legacy_source_and_degraded_date():
    from scripts.audit_choice_stability import build_stability_report

    def legacy_audit(**_):
        report = _audit_report("degraded")
        report["sources"].append({"source_id": "tushare/ths_daily", "status": "passed"})
        return report

    report = build_stability_report(["2026-09-10"], audit_runner=legacy_audit)

    assert report["status"] == "failed"
    assert report["failed_date_count"] == 1
    assert report["date_results"][0]["invalid_source_ids"] == ["tushare/ths_daily"]


def test_stability_report_flags_audit_failure_and_write_behavior():
    from scripts.audit_choice_stability import build_stability_report

    def unsafe_audit(**_):
        report = _audit_report("passed")
        report["status"] = "failed"
        report["read_only"] = False
        report["writes_performed"] = True
        return report

    report = build_stability_report(["2026-09-10"], audit_runner=unsafe_audit)

    assert report["status"] == "failed"
    assert report["date_results"][0]["audit_status"] == "failed"
    assert report["date_results"][0]["read_only"] is False
    assert report["date_results"][0]["writes_performed"] is True


def test_stability_report_skips_non_trading_dates(monkeypatch):
    from scripts import audit_choice_stability as audit

    monkeypatch.setattr(audit, "get_open_trade_dates", lambda *_args, **_kwargs: [])
    report = audit.build_stability_report(
        ["2026-09-08"],
        audit_runner=lambda **_: (_ for _ in ()).throw(AssertionError("non-trading date was audited")),
    )

    assert report["status"] == "failed"
    assert report["audited_date_count"] == 0
    assert report["not_applicable_date_count"] == 1
    assert report["date_results"][0]["status"] == "not_applicable"
