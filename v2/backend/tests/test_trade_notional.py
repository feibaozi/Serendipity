import pytest

from app.research_lab.trade_notional import summarize
from app.research_lab.trade_normalization import normalize


def test_explicit_denominators_use_same_qualified_buys_and_sells():
    rows = [dict(notional=n, side=s) for n, s in [(50, "buy"), (40, "sell"), (10, "sell"), (20, "unknown")]]
    scope = dict(minimum_notional=40, minimum_direction_coverage=.8)
    all_valid = summarize(rows, **scope, denominator="all_valid_notional")
    known = summarize(rows, **scope, denominator="known_direction_notional")
    assert all_valid["net_share"] == pytest.approx(10 / 120)
    assert known["net_share"] == pytest.approx(10 / 100)
    assert known["unknown_direction_notional"] == 20
    assert known["qualified_sell_notional"] == 40


def test_unknown_and_empty_are_not_observed_flat_flow():
    options = dict(minimum_notional=40, minimum_direction_coverage=.9, denominator="all_valid_notional")
    empty = summarize([], **options)
    unknown = summarize([dict(notional=50, side="unknown")], **options)
    balanced = summarize([dict(notional=40, side=s) for s in ("buy", "sell")], **options)
    assert (empty["status"], empty["net_share"], empty["direction_coverage"]) == ("empty", None, None)
    assert (unknown["status"], unknown["net_share"], unknown["direction_coverage"]) == (
        "insufficient_direction", None, 0)
    assert (balanced["status"], balanced["net_share"]) == ("available", 0)
    with pytest.raises(ValueError, match="normalized"):
        summarize([dict(notional=1, side="unrecognized")], **options)


def test_source_normalization_is_explicit_and_reconciles_amounts():
    options = dict(shares_per_volume_unit=100, direction_codes={0: "buy", 1: "sell", 2: "unknown"})
    rows = [dict(sequence=i, volume=v, direction=d, price=p)
            for i, v, d, p in [(1, 1, 0, 10.01), (2, 2, 1, 9.99), (3, 1, 2, 10)]]
    normalized = list(normalize(rows, **options))
    assert sum(row["shares"] for row in normalized) == 400
    result = summarize(normalized, minimum_notional=1, minimum_direction_coverage=.7,
                       denominator="all_valid_notional")
    assert result["total_notional"] == 399900
    assert result["net_share"] == pytest.approx((100100 - 199800) / 399900)
    with pytest.raises(ValueError, match="duplicate"):
        list(normalize([rows[0]] * 2, **options))
    with pytest.raises(ValueError, match="unrecognized"):
        list(normalize([rows[0] | {"direction": 9}], **options))
    with pytest.raises(ValueError, match="whole cents"):
        list(normalize([rows[0] | {"price": 0.001}], **options))
