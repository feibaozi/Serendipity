"""Direction-aware turnover from normalized, already bounded trade observations."""


def summarize(observations, *, minimum_notional, minimum_direction_coverage, denominator):
    """Amounts are positive integers in an explicitly normalized minor currency unit."""
    if (type(minimum_notional) is not int or minimum_notional < 1
            or type(minimum_direction_coverage) not in (int, float)
            or not 0 < minimum_direction_coverage <= 1
            or denominator not in ("all_valid_notional", "known_direction_notional")):
        raise ValueError("invalid trade notional policy")
    total = known = bought = sold = count = 0
    for row in observations:
        amount, side = row["notional"], row["side"]
        if type(amount) is not int or amount <= 0 or side not in ("buy", "sell", "unknown"):
            raise ValueError("invalid normalized trade observation")
        count += 1
        total += amount
        if side == "unknown":
            continue
        known += amount
        if amount >= minimum_notional:
            bought += amount if side == "buy" else 0
            sold += amount if side == "sell" else 0

    coverage = known / total if total else None
    base = total if denominator == "all_valid_notional" else known
    status = ("empty" if not total else "insufficient_direction"
              if coverage < minimum_direction_coverage else "available")
    return dict(status=status, observations=count, total_notional=total, known_direction_notional=known,
                unknown_direction_notional=total - known, direction_coverage=coverage,
                qualified_buy_notional=bought, qualified_sell_notional=sold,
                denominator=denominator, denominator_notional=base,
                net_share=(bought - sold) / base if status == "available" else None)
