"""Pure same-window price description; no selection, I/O, or execution permission."""
from math import isfinite
from statistics import median


MINUTE_MS = 60_000


def describe_window(rows, *, anchor, peers, start_ms, end_ms, minimum_coverage):
    """Compare published closes on one inclusive endpoint grid without filling missing values."""
    peers = tuple(peers)
    if (not peers or len(peers) > 63 or len(set(peers)) != len(peers) or anchor in peers
            or type(start_ms) is not int or type(end_ms) is not int
            or start_ms % MINUTE_MS or end_ms % MINUTE_MS
            or not 0 < end_ms - start_ms <= 59 * MINUTE_MS
            or not 0 < minimum_coverage <= 1):
        raise ValueError("invalid paired window or coverage rule")
    symbols = (anchor, *peers)
    grid = range(start_ms, end_ms + MINUTE_MS, MINUTE_MS)
    prices = {symbol: {} for symbol in symbols}
    for row in rows:
        symbol, ts, close = row["symbol"], row["ts"], row["close"]
        if symbol not in prices or ts not in grid:
            raise ValueError("row outside approved paired window")
        series = prices[symbol]
        if ts in series:
            raise ValueError("duplicate price observation")
        series[ts] = float(close) if type(close) in (int, float) and isfinite(close) and close > 0 else None

    def measure(symbol, common):
        series = prices[symbol]
        n = len(common)
        result = dict(symbol=symbol, expected=len(grid), valid=n, coverage=n / len(grid),
                      return_pct=None, reason=None)
        if start_ms not in common or end_ms not in common:
            result["reason"] = "missing_common_endpoint"
        elif result["coverage"] < minimum_coverage:
            result["reason"] = "insufficient_common_coverage"
        else:
            result["return_pct"] = (series[end_ms] / series[start_ms] - 1) * 100
        return result

    def valid(symbol):
        return {ts for ts, price in prices[symbol].items() if price is not None}

    anchor_minutes = valid(anchor)
    anchor_result = measure(anchor, anchor_minutes)
    peer_results = [measure(symbol, anchor_minutes & valid(symbol)) for symbol in peers]
    comparable = [p["return_pct"] for p in peer_results if p["return_pct"] is not None]
    return dict(anchor=anchor_result, peers=peer_results, valid_pairs=len(comparable), requested_pairs=len(peers),
                falling_peers=sum(r < 0 for r in comparable),
                falling_share=sum(r < 0 for r in comparable) / len(comparable) if comparable else None,
                peer_median_return_pct=median(comparable) if comparable else None)
