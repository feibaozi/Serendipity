from app.data_sources.audit import recommended_config, run_audit
from app.data_sources.models import AuditCategory
from app.data_sources.probes import placeholder_probe


def test_run_audit_filters_by_category():
    result = run_audit(categories=[AuditCategory.stock_daily], probe_fn=placeholder_probe)

    assert result.overall_status == "skipped"
    assert result.summary["item_count"] == 4
    assert result.summary["by_category"] == {"stock_daily": 4}


def test_recommended_config_contains_manual_review_entries():
    result = run_audit(categories=[AuditCategory.stock_daily], probe_fn=placeholder_probe)
    config = recommended_config(result)

    assert "stock_daily" in config
    assert config["stock_daily"]["manual_review"] == [
        "tushare/daily",
        "choice_excel/daily_ohlcv",
        "akshare_eastmoney/stock_zh_a_hist",
        "baostock/query_history_k_data_plus",
    ]



def test_run_audit_fast_mode_uses_low_latency_subset():
    result = run_audit(mode="fast", probe_fn=placeholder_probe)

    assert result.summary["mode"] == "fast"
    assert result.summary["item_count"] == 9
    assert result.summary["by_category"] == {
        "stock_basic": 1,
        "stock_daily": 1,
        "financial": 1,
        "realtime_quote": 2,
        "sector_daily": 2,
        "market_breadth": 1,
        "commodity_overseas": 1,
    }
