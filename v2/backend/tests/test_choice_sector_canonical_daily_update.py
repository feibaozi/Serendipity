from app.market_universe import choice_sector_canonical_daily_update as canonical_daily
import pytest


@pytest.fixture(autouse=True)
def ready_industry(monkeypatch):
    monkeypatch.setattr(canonical_daily,'reconcile_choice_sector_memberships',lambda **_: {
        'resolved_count':0,'inserted_count':0,'writes_performed':False,
    })
    monkeypatch.setattr(canonical_daily,'materialize_choice_historical_industry',lambda **_: {
        'status':'succeeded','strict_ready':True,'writes_performed':False,
    },raising=False)


def _open_day(monkeypatch):
    monkeypatch.setattr(canonical_daily, "get_open_trade_dates", lambda *args, **kwargs: ["2026-09-10"])


def test_choice_canonical_skips_closed_date(monkeypatch):
    monkeypatch.setattr(canonical_daily, "get_open_trade_dates", lambda *args, **kwargs: [])
    result = canonical_daily.run_choice_sector_canonical_daily_update(as_of_date="2026-09-13")

    assert result["status"] == "not_applicable"
    assert result["error_code"] == "target_date_not_open"


def test_choice_canonical_blocks_unresolved_membership(monkeypatch):
    _open_day(monkeypatch)
    monkeypatch.setattr(
        canonical_daily,
        "get_choice_sector_coverage",
        lambda **kwargs: {
            "expected_sector_count": 2,
            "covered_sector_count": 1,
            "missing_sector_count": 1,
            "observation_by_type": {
                "industry_l1": {"member_observed_count": 1, "confirmed_empty_count": 0},
            },
        },
    )

    result = canonical_daily.run_choice_sector_canonical_daily_update(as_of_date="2026-09-10")

    assert result["status"] == "blocked"
    assert result["error_code"] == "choice_membership_coverage_incomplete"
    assert result["root_causes"][0]["action_id"] == "retry_choice_sector_membership"


def test_choice_canonical_blocks_when_catalog_is_missing(monkeypatch):
    _open_day(monkeypatch)
    monkeypatch.setattr(
        canonical_daily,
        "get_choice_sector_coverage",
        lambda **kwargs: {
            "expected_sector_count": 0,
            "covered_sector_count": 0,
            "missing_sector_count": 0,
            "observation_by_type": {},
        },
    )

    result = canonical_daily.run_choice_sector_canonical_daily_update(as_of_date="2026-09-10")

    assert result["status"] == "blocked"
    assert result["error_code"] == "choice_catalog_missing"
    assert result["root_causes"][0]["action_id"] is None


def test_choice_canonical_dry_run_counts_confirmed_empty_as_non_metric_board(monkeypatch):
    _open_day(monkeypatch)
    monkeypatch.setattr(
        canonical_daily,
        "get_choice_sector_coverage",
        lambda **kwargs: {
            "expected_sector_count": 2,
            "covered_sector_count": 2,
            "missing_sector_count": 0,
            "observation_by_type": {
                "industry_l1": {
                    "member_observed_count": 1,
                    "usable_member_observed_count": 1,
                    "confirmed_empty_count": 1,
                },
            },
        },
    )
    monkeypatch.setattr(
        canonical_daily,
        "audit_sector_daily_recovery",
        lambda **kwargs: {
            "days": [{"trade_date": "2026-09-10", "stock_complete_sector_count": 1}],
        },
    )

    result = canonical_daily.run_choice_sector_canonical_daily_update(
        as_of_date="2026-09-10",
        write=False,
    )

    assert result["status"] == "succeeded"
    assert result["quality_status"] == "succeeded"
    assert result["summary"] == {
        "expected_sector_count": 2,
        "accounted_sector_count": 2,
        "member_board_count": 1,
        "confirmed_empty_count": 1,
        "unresolved_sector_count": 0,
        "stock_complete_sector_count": 1,
        "missing_stock_sector_count": 0,
    }


def test_choice_canonical_writes_and_reports_missing_stock(monkeypatch):
    _open_day(monkeypatch)
    monkeypatch.setattr(
        canonical_daily,
        "get_choice_sector_coverage",
        lambda **kwargs: {
            "expected_sector_count": 3,
            "covered_sector_count": 3,
            "missing_sector_count": 0,
            "observation_by_type": {
                "concept": {
                    "member_observed_count": 2,
                    "usable_member_observed_count": 2,
                    "confirmed_empty_count": 1,
                },
            },
        },
    )
    monkeypatch.setattr(
        canonical_daily,
        "audit_sector_daily_recovery",
        lambda **kwargs: {
            "days": [{"trade_date": "2026-09-10", "stock_complete_sector_count": 1}],
        },
    )
    captured = {}

    def materialize(**kwargs):
        captured.update(kwargs)
        return {
            "status": "partial",
            "written_count": 1,
            "days": [{"trade_date": "2026-09-10", "stock_complete_sector_count": 1}],
        }

    monkeypatch.setattr(canonical_daily, "materialize_sector_daily_canonical", materialize)
    result = canonical_daily.run_choice_sector_canonical_daily_update(as_of_date="2026-09-10")

    assert result["status"] == "partial"
    assert captured == {
        "start_date": "2026-09-10",
        "end_date": "2026-09-10",
        "sector_source_id": "choice/sector",
    }
    assert result["summary"]["missing_stock_sector_count"] == 1
    assert result["root_causes"][0]["action_id"] == "retry_choice_sector_canonical"


def test_canonical_updates_same_day_industry_window_with_write_flag(monkeypatch):
    _open_day(monkeypatch)
    monkeypatch.setattr(canonical_daily,'get_choice_sector_coverage',lambda **_: {
        'expected_sector_count':1,'covered_sector_count':1,'missing_sector_count':0,'observation_by_type':{},
    })
    monkeypatch.setattr(canonical_daily,'audit_sector_daily_recovery',lambda **_: {'days':[]})
    calls=[]
    def industry(**kwargs):
        calls.append(kwargs)
        return {'status':'blocked','strict_ready':False,'writes_performed':False,'reason':'population_missing'}
    monkeypatch.setattr(canonical_daily,'materialize_choice_historical_industry',industry)
    result=canonical_daily.run_choice_sector_canonical_daily_update(as_of_date='2026-09-10',write=False)
    assert calls==[{'start_date':'2026-09-10','end_date':'2026-09-10','write':False}]
    assert result['status']=='partial'
    assert result['quality_status']=='partial'
    assert result['industry_membership']['strict_ready'] is False
    assert result['root_causes'][-1]['code']=='choice_sector.industry_history_incomplete'
    assert result['root_causes'][-1]['blocking'] is False
