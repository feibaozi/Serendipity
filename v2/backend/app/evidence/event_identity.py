from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from typing import Any


def grounded_event_identity(value: Any, source_text: str) -> dict[str, str] | None:
    """Accept only literal event facts grounded in one supplied source passage."""
    if not isinstance(value, dict):
        return None
    fields = ("subject", "event_date", "material_fact")
    identity = {field: str(value.get(field) or "").strip() for field in fields}
    quote = str(value.get("quote") or "").strip()
    if not quote or len(quote) > 1000 or quote not in source_text:
        return None
    if any(not identity[field] or identity[field] not in quote for field in fields):
        return None
    parts = re.fullmatch(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?", identity["event_date"])
    if not parts:
        return None
    try:
        event_date = date(*(int(part) for part in parts.groups())).isoformat()
    except ValueError:
        return None
    # Missing years, aliases and amounts are never inferred.
    key = [" ".join(identity[field].split()) for field in fields]
    key[1] = event_date
    identity["event_key"] = hashlib.sha256(
        json.dumps(key, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    identity["quote"] = quote
    return identity
