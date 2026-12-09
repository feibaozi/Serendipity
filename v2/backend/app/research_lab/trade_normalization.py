"""Normalize one already scoped trade series under an explicit source convention."""
from decimal import Decimal, InvalidOperation


def normalize(rows, *, shares_per_volume_unit, direction_codes):
    if (type(shares_per_volume_unit) is not int or shares_per_volume_unit < 1
            or not isinstance(direction_codes, dict)
            or set(direction_codes.values()) != {"buy", "sell", "unknown"}
            or any(type(code) is not int for code in direction_codes)):
        raise ValueError("explicit source volume and direction conventions are required")
    seen = set()
    for row in rows:
        sequence, units, side = row["sequence"], row["volume"], row["direction"]
        if type(sequence) is not int or sequence < 0 or sequence in seen:
            raise ValueError("invalid or duplicate trade sequence within the scoped series")
        if type(units) is not int or units < 1 or type(side) is not int or side not in direction_codes:
            raise ValueError("invalid trade size or unrecognized source direction")
        try:
            price = Decimal(str(row["price"]))
            cents = price * 100
        except InvalidOperation as error:
            raise ValueError("invalid trade price") from error
        if not cents.is_finite() or cents <= 0 or cents != cents.to_integral_value():
            raise ValueError("trade price does not resolve to positive whole cents")
        shares = units * shares_per_volume_unit
        seen.add(sequence)
        yield dict(shares=shares, notional=int(cents) * shares, side=direction_codes[side])
