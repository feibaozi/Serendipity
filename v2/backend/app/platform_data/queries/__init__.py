"""Modular read-only query subpackage over qdc_market.sqlite."""
from app.platform_data.queries.boards import (
    get_board_daily_history,
    get_board_date_range,
    get_board_member_observations,
    get_board_observations,
)
from app.platform_data.queries.common import (
    DOMAIN_LABELS,
    normalize_qdc_index_code,
    resolve_instrument,
    search_instruments,
)
from app.platform_data.queries.financial_and_overseas import (
    get_financial_current,
    get_overseas_daily,
)
from app.platform_data.queries.market_cross_section import (
    get_index_daily,
    get_market_breadth_series,
    get_market_cross_section,
    get_tradable_universe,
)
from app.platform_data.queries.market_pulse import (
    CORE_BROAD_INDICES,
    OVERSEAS_GLOBAL_INDICES,
    OVERSEAS_US_FUTURES,
    get_market_pulse,
)
from app.platform_data.queries.stock_series import (
    get_backtest_price_grid,
    get_stock_daily,
    get_stock_qdc_five_domains,
)
from app.platform_data.queries.watermarks import (
    get_latest_market_trade_day,
    get_latest_open_trade_day,
    get_open_trade_days,
    get_qdc_watermarks_overview,
    get_source_observed_days,
    get_trading_calendar,
    get_watermarks,
)
