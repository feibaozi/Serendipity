"""Immutable identity shared by stock-score snapshots and their evidence links."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo


def analysis_cutoff_for_date(trade_date: str, as_of: str | None = None) -> str:
    """One aware daily observation boundary; never move a requested target day."""
    day = date.fromisoformat(trade_date)
    zone = ZoneInfo("Asia/Shanghai")
    now = datetime.now(timezone.utc)
    if day > now.astimezone(zone).date():
        raise ValueError("analysis target date cannot be in the future")
    cutoff = datetime.fromisoformat(as_of.replace("Z", "+00:00")) if as_of else min(
        now, datetime.combine(day, time(23, 59, 59), tzinfo=zone))
    if cutoff.tzinfo is None or cutoff > now or cutoff.astimezone(zone).date() != day:
        raise ValueError("analysis cutoff must be aware and within the target date")
    return cutoff.astimezone(timezone.utc).isoformat()


def text_observation_for_date(trade_date: str, as_of: str | None = None) -> str:
    """Text visibility may advance after the market day, never into the future."""
    day = date.fromisoformat(trade_date)
    now = datetime.now(timezone.utc)
    cutoff = datetime.fromisoformat(as_of.replace("Z", "+00:00")) if as_of else now
    if (cutoff.tzinfo is None or cutoff > now
            or cutoff.astimezone(ZoneInfo("Asia/Shanghai")).date() < day):
        raise ValueError("text observation must be aware, not future, and on or after the target date")
    return cutoff.astimezone(timezone.utc).isoformat()


@dataclass(frozen=True)
class StockEvaluationContext:
    stock_code: str
    score_kind: str
    score_version: str
    analysis_cutoff: str
    trade_date: str
    universe_snapshot_id: str
    domain_id: str = ""
    chain_node_id: str = ""
    config_hash: str = ""

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            value = getattr(self, name)
            if not isinstance(value, str):
                raise ValueError(f"{name} must be a string")
            object.__setattr__(self, name, value.strip())
        code = self.stock_code.upper()
        if not re.fullmatch(r"\d{6}(?:\.(?:SH|SZ|BJ))?", code):
            raise ValueError("stock_code must be an explicit six-digit security code")
        object.__setattr__(self, "stock_code", code.split(".")[0])
        try:
            cutoff = datetime.fromisoformat(self.analysis_cutoff.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("analysis_cutoff requires an ISO timestamp with timezone") from exc
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError("analysis_cutoff requires an explicit timezone")
        object.__setattr__(self, "analysis_cutoff", cutoff.astimezone(timezone.utc).replace(microsecond=0).isoformat())
        try:
            trade_day = date.fromisoformat(self.trade_date)
        except ValueError as exc:
            raise ValueError("trade_date must be YYYY-MM-DD") from exc
        if trade_day.isoformat() != self.trade_date or trade_day > cutoff.astimezone(ZoneInfo("Asia/Shanghai")).date():
            raise ValueError("trade_date must not exceed the observation date")
        if not self.score_version:
            raise ValueError("score_version is required")
        if not self.universe_snapshot_id:
            raise ValueError("universe_snapshot_id is required")
        if self.score_kind not in {"fact", "research_fit"}:
            raise ValueError("score_kind must be fact or research_fit")
        research = (self.domain_id, self.chain_node_id, self.config_hash)
        if self.score_kind == "fact" and any(research):
            raise ValueError("fact context must not contain research scope")
        if self.score_kind == "research_fit" and not all(research):
            raise ValueError("research context requires domain_id, chain_node_id and config_hash")

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    def validate_score(self, stock_code: str, score: dict) -> None:
        if stock_code.strip().upper().split(".")[0] != self.stock_code:
            raise ValueError("stock_code does not match evaluation context")
        if score.get("score_version") != self.score_version:
            raise ValueError("score_version does not match evaluation context")
        if score.get("evaluation_context") is not None and score["evaluation_context"] != self.to_dict():
            raise ValueError("score payload does not match evaluation context")

    @property
    def record_key(self) -> str:
        payload = json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return "stock_score:" + self.score_kind + ":" + hashlib.sha256(payload.encode("utf-8")).hexdigest()
