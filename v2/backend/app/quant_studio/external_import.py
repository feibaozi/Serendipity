"""External pre-computed Parquet/CSV factor importer (paid vendor libraries & academic papers)."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

import polars as pl

from app.quant_studio.config import normalize_instrument_id
from app.quant_studio.data_provider import QdcDuckDbPanelProvider


def _detect_column(columns: list[str], candidates: tuple[str, ...]) -> str | None:
    lower_map = {c.lower(): c for c in columns}
    for cand in candidates:
        if cand in lower_map:
            return lower_map[cand]
    return None


def import_external_factor_file(
    file_path: str | Path,
    provider: QdcDuckDbPanelProvider,
    *,
    factor_id: str,
    version: str = "v1",
    date_col: str | None = None,
    symbol_col: str | None = None,
    value_col: str | None = None,
    persist_to_lake: bool = True,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Validate, normalize, calendar-align, and optionally lock an external Parquet/CSV factor."""
    src = Path(file_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"External factor file not found: {src}")

    suffix = src.suffix.lower()
    if suffix == ".parquet":
        raw_df = pl.read_parquet(src)
    elif suffix in {".csv", ".tsv"}:
        raw_df = pl.read_csv(src, separator="\t" if suffix == ".tsv" else ",")
    else:
        raise ValueError(f"Unsupported external factor file format '{suffix}' (expected .parquet or .csv)")

    if raw_df.is_empty():
        raise ValueError("External factor file contains 0 rows")

    d_col = date_col or _detect_column(raw_df.columns, ("trade_day", "trade_date", "date", "dt", "day"))
    s_col = symbol_col or _detect_column(
        raw_df.columns, ("instrument_id", "symbol", "ts_code", "stock_code", "code", "ticker")
    )
    v_col = value_col or _detect_column(
        raw_df.columns, ("raw_value", "factor_value", "value", "alpha", "score", "signal")
    )
    if not d_col or not s_col or not v_col:
        raise ValueError(
            f"Unable to identify required columns (date={d_col}, symbol={s_col}, value={v_col}) "
            f"from {raw_df.columns}"
        )

    raw_rows = raw_df.height
    dates_raw = raw_df[d_col].cast(pl.Utf8).to_list()
    syms_raw = raw_df[s_col].cast(pl.Utf8).to_list()
    vals_raw = raw_df[v_col].cast(pl.Float64, strict=False).to_list()

    norm_dates: list[str] = []
    norm_syms: list[str] = []
    norm_vals: list[float | None] = []
    dropped_non_a_share = 0
    dropped_bad_date = 0

    for d_val, s_val, v_val in zip(dates_raw, syms_raw, vals_raw):
        d_str = str(d_val or "").strip()[:10]
        if len(d_str) == 8 and d_str.isdigit():
            d_str = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}"
        if len(d_str) != 10 or d_str[4] != "-" or d_str[7] != "-":
            dropped_bad_date += 1
            continue
        norm_sym = normalize_instrument_id(s_val, a_share_only=True)
        if norm_sym is None:
            dropped_non_a_share += 1
            continue
        clean_v = float(v_val) if (v_val is not None and v_val == v_val and abs(float(v_val)) < 1e300) else None
        norm_dates.append(d_str)
        norm_syms.append(norm_sym)
        norm_vals.append(clean_v)

    if not norm_dates:
        raise ValueError("No valid A-share factor observations remained after code/date normalization")

    df = (
        pl.DataFrame(
            {
                "trade_day": norm_dates,
                "instrument_id": norm_syms,
                "raw_value": norm_vals,
            },
            schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "raw_value": pl.Float64},
        )
        .unique(subset=["trade_day", "instrument_id"], keep="last")
        .sort(["trade_day", "instrument_id"])
    )

    # Align to PIT trading calendar when PIT panels exist
    pit_days_set: set[str] = set()
    pit_obs_count = 0
    dropped_non_trade_days = 0
    try:
        pit_days = provider.get_trade_days()
        pit_days_set = set(pit_days)
        if pit_days_set:
            before_cal = df.height
            df = df.filter(pl.col("trade_day").is_in(list(pit_days_set)))
            dropped_non_trade_days = before_cal - df.height
            if not df.is_empty():
                min_d = str(df["trade_day"].min())
                max_d = str(df["trade_day"].max())
                pit_panel = provider.get_panel(
                    start_date=min_d,
                    end_date=max_d,
                    columns=["trade_day", "instrument_id", "is_tradable"],
                )
                pit_obs_count = int(pit_panel.filter(pl.col("is_tradable") == 1).height)
    except FileNotFoundError:
        pass

    valid_obs = int(df["raw_value"].is_not_null().sum())
    file_sha256 = hashlib.sha256(src.read_bytes()).hexdigest()

    parquet_rel_path: str | None = None
    if persist_to_lake:
        provider.config.ensure_lake_dirs()
        fdir = provider.config.factors_dir / factor_id
        fdir.mkdir(parents=True, exist_ok=True)
        out_path = fdir / f"{version}.parquet"
        tmp_path = fdir / f".{version}.parquet.tmp"
        df.write_parquet(tmp_path, compression="zstd")
        os.replace(tmp_path, out_path)
        parquet_rel_path = str(out_path.relative_to(provider.config.quant_lake_root).as_posix())

    report = {
        "source_file": str(src),
        "source_sha256": file_sha256,
        "raw_rows": raw_rows,
        "aligned_rows": df.height,
        "valid_observations": valid_obs,
        "null_rate": round(1.0 - (valid_obs / df.height), 6) if df.height > 0 else 1.0,
        "coverage_vs_tradable_pit": round(valid_obs / pit_obs_count, 6) if pit_obs_count > 0 else None,
        "dropped_non_a_share": dropped_non_a_share,
        "dropped_bad_date": dropped_bad_date,
        "dropped_non_trade_days": dropped_non_trade_days,
        "trading_days": int(df["trade_day"].n_unique()) if not df.is_empty() else 0,
        "instrument_count": int(df["instrument_id"].n_unique()) if not df.is_empty() else 0,
        "min_trade_day": str(df["trade_day"].min()) if not df.is_empty() else None,
        "max_trade_day": str(df["trade_day"].max()) if not df.is_empty() else None,
        "parquet_rel_path": parquet_rel_path,
    }
    return df, report
