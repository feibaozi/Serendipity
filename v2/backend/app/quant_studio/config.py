"""Configuration, path isolation guards, and A-share instrument normalization for Quant Studio."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
from typing import Any

from app.db import connection as db_connection

DEFAULT_QDC_ROOT = Path("D:/数据/QDCData")
DEFAULT_QUANT_LAKE_ROOT = Path("D:/数据/SerendipityDATAbase/quant_lake")
FORBIDDEN_PERSONAL_VAULT_ROOT = Path("D:/个人知识库")

# 9 broad-based A-share indices present in QDCData/cn_index_cons
# code -> (universe_alias, zh_name, pit_weight_col)
BROAD_INDEX_SPECS: dict[str, tuple[str, str, str]] = {
    "000300": ("HS300", "沪深300", "w_000300"),
    "000905": ("ZZ500", "中证500", "w_000905"),
    "000906": ("ZZ800", "中证800", "w_000906"),
    "000852": ("ZZ1000", "中证1000", "w_000852"),
    "932000": ("ZZ2000", "中证2000", "w_932000"),
    "000510": ("ZZA500", "中证A500", "w_000510"),
    "000016": ("SZ50", "上证50", "w_000016"),
    "000010": ("SH180", "上证180", "w_000010"),
    "000688": ("KC50", "科创50", "w_000688"),
}

ALIAS_TO_INDEX_CODE: dict[str, str] = {
    alias.upper(): code for code, (alias, _, _) in BROAD_INDEX_SPECS.items()
}
# Common English index aliases (e.g. CSI500 <-> ZZ500, CSI300 <-> HS300)
ALIAS_TO_INDEX_CODE.update(
    {
        "CSI300": "000300",
        "CSI500": "000905",
        "CSI800": "000906",
        "CSI1000": "000852",
        "CSI2000": "932000",
        "CSIA500": "000510",
        "SSE50": "000016",
        "SSE180": "000010",
        "STAR50": "000688",
    }
)
for _code in BROAD_INDEX_SPECS:
    ALIAS_TO_INDEX_CODE[_code] = _code
    ALIAS_TO_INDEX_CODE[f"{_code}.XSHG"] = _code
    ALIAS_TO_INDEX_CODE[f"{_code}.SH"] = _code
    ALIAS_TO_INDEX_CODE[f"{_code}.CSI"] = _code

_MARKET_MAP: dict[str, str] = {
    "SH": "XSHG",
    "SS": "XSHG",
    "XSHG": "XSHG",
    "SSE": "XSHG",
    "上海证券交易所": "XSHG",
    "SZ": "XSHE",
    "XSHE": "XSHE",
    "SZSE": "XSHE",
    "深圳证券交易所": "XSHE",
    "BJ": "XBSE",
    "XBSE": "XBSE",
    "BSE": "XBSE",
    "北京证券交易所": "XBSE",
}

_PREFIX_CODE_RE = re.compile(r"^(SH|SZ|BJ)(\d{6})$")


def utc_now_iso() -> str:
    """Return current UTC ISO-8601 timestamp (strictly avoids deprecated datetime.utcnow())."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_same_or_subpath(candidate: Path, parent: Path) -> bool:
    try:
        cand_res = candidate.resolve()
        parent_res = parent.resolve()
        return cand_res == parent_res or cand_res.is_relative_to(parent_res)
    except OSError:
        return False


def is_a_share_instrument(instrument_id: str) -> bool:
    """Return True iff canonical instrument_id is an A-share (excludes B-shares & .NQ)."""
    if not instrument_id or "." not in instrument_id:
        return False
    code6, exch = instrument_id.split(".", 1)
    if len(code6) != 6 or not code6.isdigit():
        return False
    if exch == "XSHG":
        # Exclude 900xxx SSE B-shares; allow 60xxxx/68xxxx A-shares
        return code6.startswith("6")
    if exch == "XSHE":
        # Exclude 200xxx SZSE B-shares; allow 00xxxx/30xxxx A-shares
        return code6.startswith(("0", "3"))
    if exch == "XBSE":
        # Beijing Stock Exchange A-shares (8xxxxx / 4xxxxx / 92xxxx)
        return code6.startswith(("4", "8", "92"))
    return False


def normalize_instrument_id(
    raw: Any,
    *,
    exchange_hint: str | None = None,
    a_share_only: bool = True,
) -> str | None:
    """Normalize security codes into canonical ``<6-digit>.<XSHG|XSHE|XBSE>``.

    Rejects NEEQ (``.NQ``) and non-A-share codes (e.g. B-shares 900xxx/200xxx) when
    ``a_share_only=True``.
    """
    if raw is None:
        return None
    text = str(raw).strip().upper()
    if not text:
        return None
    if text.endswith(".NQ") or text.startswith("NQ."):
        return None

    code6: str | None = None
    exch: str | None = None

    if "." in text:
        left, right = text.split(".", 1)
        if left.isdigit() and len(left) == 6 and right in _MARKET_MAP:
            code6, exch = left, _MARKET_MAP[right]
        elif right.isdigit() and len(right) == 6 and left in _MARKET_MAP:
            code6, exch = right, _MARKET_MAP[left]
        else:
            return None
    else:
        m = _PREFIX_CODE_RE.match(text)
        if m:
            exch = _MARKET_MAP[m.group(1)]
            code6 = m.group(2)
        elif text.isdigit() and len(text) == 6:
            code6 = text
            hint_key = str(exchange_hint or "").strip()
            exch = _MARKET_MAP.get(hint_key) or _MARKET_MAP.get(hint_key.upper())
            if exch is None:
                if code6.startswith(("6", "90")):
                    exch = "XSHG"
                elif code6.startswith(("0", "20", "3")):
                    exch = "XSHE"
                elif code6.startswith(("4", "8", "92")):
                    exch = "XBSE"
        else:
            return None

    if not code6 or not exch:
        return None
    canonical = f"{code6}.{exch}"
    if a_share_only and not is_a_share_instrument(canonical):
        return None
    return canonical


@dataclass(frozen=True)
class QuantStudioConfig:
    """Resolved paths for Quant Studio with strict read-only / isolation guards."""

    qdc_root: Path
    quant_lake_root: Path
    market_db_path: Path | None
    app_db_path: Path

    def __post_init__(self) -> None:
        if _is_same_or_subpath(self.quant_lake_root, self.qdc_root):
            raise ValueError(
                f"SERENDIPITY_QUANT_LAKE_ROOT ({self.quant_lake_root}) must not point inside "
                f"read-only SERENDIPITY_QDC_ROOT ({self.qdc_root})"
            )
        if _is_same_or_subpath(self.quant_lake_root, FORBIDDEN_PERSONAL_VAULT_ROOT):
            raise ValueError(
                f"SERENDIPITY_QUANT_LAKE_ROOT ({self.quant_lake_root}) must not point inside "
                f"personal Obsidian vault ({FORBIDDEN_PERSONAL_VAULT_ROOT})"
            )

    @property
    def pit_panels_dir(self) -> Path:
        return self.quant_lake_root / "pit_panels"

    @property
    def factors_dir(self) -> Path:
        return self.quant_lake_root / "factors"

    @property
    def runs_dir(self) -> Path:
        return self.quant_lake_root / "runs"

    @property
    def models_dir(self) -> Path:
        return self.quant_lake_root / "models"

    @property
    def risk_models_dir(self) -> Path:
        return self.quant_lake_root / "risk_models"

    def ensure_lake_dirs(self) -> None:
        for directory in (
            self.quant_lake_root,
            self.pit_panels_dir,
            self.factors_dir,
            self.runs_dir,
            self.models_dir,
            self.risk_models_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def get_quant_config(
    *,
    qdc_root: str | Path | None = None,
    quant_lake_root: str | Path | None = None,
    market_db_path: str | Path | None = None,
    app_db_path: str | Path | None = None,
) -> QuantStudioConfig:
    """Build a validated QuantStudioConfig from explicit overrides or environment variables."""
    resolved_qdc = Path(
        str(qdc_root)
        if qdc_root is not None
        else ((os.environ.get("SERENDIPITY_QDC_ROOT") or "").strip() or str(DEFAULT_QDC_ROOT))
    ).resolve()
    resolved_lake = Path(
        str(quant_lake_root)
        if quant_lake_root is not None
        else (
            (os.environ.get("SERENDIPITY_QUANT_LAKE_ROOT") or "").strip()
            or str(DEFAULT_QUANT_LAKE_ROOT)
        )
    ).resolve()
    resolved_market = (
        Path(market_db_path).resolve()
        if market_db_path is not None
        else db_connection.get_market_db_path(configured_only=False)
    )
    resolved_app = (
        Path(app_db_path).resolve()
        if app_db_path is not None
        else db_connection.get_v2_db_path().resolve()
    )
    return QuantStudioConfig(
        qdc_root=resolved_qdc,
        quant_lake_root=resolved_lake,
        market_db_path=resolved_market,
        app_db_path=resolved_app,
    )
