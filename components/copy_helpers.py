"""UI copy helpers for consistent user-facing wording."""

from __future__ import annotations

from typing import Iterable


def empty_state(message: str) -> str:
    """Return a stable empty-state message for UI display."""
    return message


def temporary_unavailable(subject: str, detail: str | None = None) -> str:
    """Build a short temporary-unavailable message."""
    base = f"{subject}\u6682\u65f6\u4e0d\u53ef\u7528\u3002"
    return f"{base} \u8be6\u60c5\uff1a{detail}" if detail else base


def source_label(value: str, *, prefix: str = "\u6765\u6e90") -> str:
    """Format a visible source label with a full-width colon."""
    return f"{prefix}\uff1a{value}"


def join_summary(parts: Iterable[str], *, sep: str = " | ") -> str:
    """Join non-empty summary parts for captions and compact metadata rows."""
    cleaned = [str(part).strip() for part in parts if str(part).strip()]
    return sep.join(cleaned)
