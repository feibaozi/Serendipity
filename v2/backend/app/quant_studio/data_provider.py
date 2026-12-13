"""QdcDuckDbPanelProvider: fast Polars/DuckDB PIT panel reader + read-only Serendipity bridges.

Strictly read-only against ``D:/数据/QDCData``, ``qdc_market.sqlite``, and
``serendipity_app.sqlite`` (opened with ``?mode=ro``). Never triggers external network
fetches or paid LLM calls.
"""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Any, Sequence

import duckdb
import polars as pl

from app.domains.catalog import _chain_file_from_ref, list_domains, load_domain_config
from app.quant_studio.config import (
    ALIAS_TO_INDEX_CODE,
    BROAD_INDEX_SPECS,
    QuantStudioConfig,
    get_quant_config,
    normalize_instrument_id,
)
from app.quant_studio.contracts import (
    AssetClass,
    DataFreq,
    classify_sample_adequacy,
)
from app.quant_studio.pit_builder import _is_a_share_sql, _norm_symbol_sql, _sql_quote
from app.scoring.market_environment import compute_market_environment_score


def _connect_sqlite_ro(path: Path | None) -> sqlite3.Connection | None:
    if path is None or not path.is_file():
        return None
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def _extract_domain_node_stocks(domain_id: str) -> dict[str, list[str]]:
    """Map domain node_id -> canonical A-share instrument_ids from domain YAML configs."""
    try:
        cfg = load_domain_config(domain_id)
    except Exception:
        return {}
    node_map: dict[str, list[str]] = {}

    def _collect(obj: Any, bucket: list[str]) -> None:
        if isinstance(obj, str):
            norm = normalize_instrument_id(obj)
            if norm and norm not in bucket:
                bucket.append(norm)
        elif isinstance(obj, dict):
            for k in ("stock_code", "code", "symbol", "ts_code", "instrument_id"):
                if k in obj and isinstance(obj[k], str):
                    norm = normalize_instrument_id(obj[k])
                    if norm and norm not in bucket:
                        bucket.append(norm)
            for k in ("stocks", "core_stocks", "representative_stocks", "members", "tickers", "a_share_tickers"):
                if k in obj:
                    _collect(obj[k], bucket)
        elif isinstance(obj, list):
            for item in obj:
                _collect(item, bucket)

    def _walk_nodes(nodes: Any) -> None:
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            nid = str(node.get("node_id") or node.get("id") or "").strip()
            if not nid:
                continue
            bucket = node_map.setdefault(nid, [])
            _collect(node, bucket)

    chain = cfg.get("chain") or {}
    if isinstance(chain, dict):
        _walk_nodes(chain.get("nodes"))
        for layer in chain.get("layers") or []:
            if isinstance(layer, dict):
                _walk_nodes(layer.get("nodes"))

    for ref in cfg.get("chains") or []:
        chain_obj: Any = None
        if isinstance(ref, str):
            cpath = _chain_file_from_ref(ref)
            if cpath.is_file():
                try:
                    chain_obj = json.loads(cpath.read_text(encoding="utf-8"))
                except Exception:
                    chain_obj = None
        elif isinstance(ref, dict):
            if "file" in ref:
                cpath = _chain_file_from_ref(str(ref["file"]))
                if cpath.is_file():
                    try:
                        chain_obj = json.loads(cpath.read_text(encoding="utf-8"))
                    except Exception:
                        chain_obj = None
            else:
                chain_obj = ref
        if isinstance(chain_obj, dict):
            _walk_nodes(chain_obj.get("nodes"))
            for layer in chain_obj.get("layers") or []:
                if isinstance(layer, dict):
                    _walk_nodes(layer.get("nodes"))
    themes = cfg.get("themes") or []
    if isinstance(themes, list):
        for theme in themes:
            if not isinstance(theme, dict):
                continue
            tid = str(theme.get("theme_id") or theme.get("id") or "").strip()
            if tid:
                bucket = node_map.setdefault(tid, [])
                _collect(theme, bucket)
    return node_map


class QdcDuckDbPanelProvider:
    """Contract #1 implementation backed by ``quant_lake/pit_panels/`` + QDCData + SQLite RO bridges."""

    def __init__(self, config: QuantStudioConfig | None = None) -> None:
        self.config = config or get_quant_config()

    def _pit_panel_files(self) -> list[Path]:
        if not self.config.pit_panels_dir.is_dir():
            return []
        return sorted(
            p
            for p in self.config.pit_panels_dir.glob("*.parquet")
            if not p.name.startswith(".")
        )

    def _scan_pit(self) -> pl.LazyFrame:
        files = self._pit_panel_files()
        if not files:
            raise FileNotFoundError(
                f"No PIT panel parquet files found under {self.config.pit_panels_dir}. "
                "Run pit_builder.build_all_available_pit_panels() first."
            )
        return pl.scan_parquet([str(p) for p in files])

    def get_status(self) -> dict[str, Any]:
        """Return PIT lake readiness, date range, row counts, and Sample-Adequacy Guard level."""
        files = self._pit_panel_files()
        if not files:
            return {
                "ready": False,
                "quant_lake_root": str(self.config.quant_lake_root),
                "qdc_root": str(self.config.qdc_root),
                "panel_files": [],
                "years": [],
                "row_count": 0,
                "instrument_count": 0,
                "trading_days": 0,
                "min_trade_day": None,
                "max_trade_day": None,
                "index_cons_mode": "month_end_ffill",
                "sample_adequacy": classify_sample_adequacy(0),
            }
        lf = self._scan_pit()
        stats = lf.select(
            pl.len().alias("row_count"),
            pl.col("instrument_id").n_unique().alias("instrument_count"),
            pl.col("trade_day").n_unique().alias("trading_days"),
            pl.col("trade_day").min().alias("min_trade_day"),
            pl.col("trade_day").max().alias("max_trade_day"),
        ).collect()
        row_count = int(stats["row_count"][0] or 0)
        inst_count = int(stats["instrument_count"][0] or 0)
        trading_days = int(stats["trading_days"][0] or 0)
        years = sorted(int(p.stem) for p in files if p.stem.isdigit())
        return {
            "ready": row_count > 0,
            "quant_lake_root": str(self.config.quant_lake_root),
            "qdc_root": str(self.config.qdc_root),
            "panel_files": [p.name for p in files],
            "years": years,
            "row_count": row_count,
            "instrument_count": inst_count,
            "trading_days": trading_days,
            "min_trade_day": stats["min_trade_day"][0],
            "max_trade_day": stats["max_trade_day"][0],
            "index_cons_mode": "month_end_ffill",
            "sample_adequacy": classify_sample_adequacy(trading_days),
        }

    def get_trade_days(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[str]:
        lf = self._scan_pit().select("trade_day").unique()
        if start_date:
            lf = lf.filter(pl.col("trade_day") >= str(start_date)[:10])
        if end_date:
            lf = lf.filter(pl.col("trade_day") <= str(end_date)[:10])
        return lf.sort("trade_day").collect()["trade_day"].to_list()

    def _resolve_custom_universe_symbols(self, universe_id: str) -> list[str] | None:
        conn = _connect_sqlite_ro(self.config.app_db_path)
        if conn is None:
            return None
        try:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_universe_v1'"
            ).fetchone()
            if not exists:
                return None
            row = conn.execute(
                "SELECT symbols_json FROM quant_universe_v1 WHERE universe_id = ?",
                (universe_id,),
            ).fetchone()
            if not row:
                return None
            raw_list = json.loads(row["symbols_json"] or "[]")
            out: list[str] = []
            for item in raw_list:
                norm = normalize_instrument_id(item)
                if norm:
                    out.append(norm)
            return sorted(set(out))
        finally:
            conn.close()

    def get_panel(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        columns: Sequence[str] | None = None,
        universe: str | None = None,
        instruments: Sequence[str] | None = None,
        asset_class: AssetClass = AssetClass.CN_STOCK,
        freq: DataFreq = DataFreq.D1,
    ) -> pl.DataFrame:
        """Read PIT daily panel with predicate & projection pushdown (<1s for full A-share year)."""
        if asset_class != AssetClass.CN_STOCK or freq != DataFreq.D1:
            raise NotImplementedError(
                f"Only asset_class=cn_stock and freq=1d are materialized in Q1 (got {asset_class}, {freq})"
            )
        lf = self._scan_pit()
        if start_date:
            lf = lf.filter(pl.col("trade_day") >= str(start_date)[:10])
        if end_date:
            lf = lf.filter(pl.col("trade_day") <= str(end_date)[:10])

        if universe:
            u_key = str(universe).strip().upper()
            if u_key not in {"ALL", "ALL_A", "CN_ALL_A"}:
                idx_code = ALIAS_TO_INDEX_CODE.get(u_key)
                if idx_code is not None:
                    _, _, wcol = BROAD_INDEX_SPECS[idx_code]
                    lf = lf.filter(pl.col(wcol).is_not_null())
                else:
                    custom_syms = self._resolve_custom_universe_symbols(universe)
                    if custom_syms is None:
                        raise ValueError(f"Unknown universe_id: {universe}")
                    lf = lf.filter(pl.col("instrument_id").is_in(custom_syms))

        if instruments:
            norm_list = [
                n for item in instruments if (n := normalize_instrument_id(item)) is not None
            ]
            lf = lf.filter(pl.col("instrument_id").is_in(norm_list))

        if columns is not None:
            schema_names = set(lf.collect_schema().names())
            req_cols = ["trade_day", "instrument_id"]
            for c in columns:
                if c not in req_cols and c in schema_names:
                    req_cols.append(c)
            lf = lf.select(req_cols)

        return lf.collect()

    def get_universe_mask(
        self,
        universe_id: str,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pl.DataFrame:
        """Return ``(trade_day, instrument_id, in_universe, weight, index_cons_mode)``."""
        u_key = str(universe_id).strip().upper()
        lf = self._scan_pit()
        if start_date:
            lf = lf.filter(pl.col("trade_day") >= str(start_date)[:10])
        if end_date:
            lf = lf.filter(pl.col("trade_day") <= str(end_date)[:10])

        if u_key in {"ALL", "ALL_A", "CN_ALL_A"}:
            return lf.select(
                "trade_day",
                "instrument_id",
                pl.lit(True).alias("in_universe"),
                pl.lit(None, dtype=pl.Float64).alias("weight"),
                pl.col("index_cons_mode"),
            ).collect()

        idx_code = ALIAS_TO_INDEX_CODE.get(u_key)
        if idx_code is not None:
            _, _, wcol = BROAD_INDEX_SPECS[idx_code]
            return lf.select(
                "trade_day",
                "instrument_id",
                pl.col(wcol).is_not_null().alias("in_universe"),
                pl.col(wcol).alias("weight"),
                pl.col("index_cons_mode"),
            ).collect()

        custom_syms = self._resolve_custom_universe_symbols(universe_id)
        if custom_syms is None:
            raise ValueError(f"Unknown universe_id: {universe_id}")
        return lf.select(
            "trade_day",
            "instrument_id",
            pl.col("instrument_id").is_in(custom_syms).alias("in_universe"),
            pl.lit(None, dtype=pl.Float64).alias("weight"),
            pl.lit("custom_universe").alias("index_cons_mode"),
        ).collect()

    def get_pit_financials(
        self,
        as_of_date: str,
        *,
        instruments: Sequence[str] | None = None,
    ) -> pl.DataFrame:
        """Strictly query PIT financials visible on ``as_of_date`` (``notice_date <= as_of_date``)."""
        as_of = str(as_of_date)[:10]
        fin_dir = self.config.qdc_root / "cn_financial_indicator" / "full"
        files = sorted(fin_dir.glob("*.parquet")) if fin_dir.is_dir() else []
        if not files:
            return pl.DataFrame(
                schema={
                    "instrument_id": pl.Utf8,
                    "notice_date": pl.Utf8,
                    "report_date": pl.Utf8,
                    "roe_jq": pl.Float64,
                    "eps_jb": pl.Float64,
                    "bps": pl.Float64,
                    "rev_yoy": pl.Float64,
                    "np_yoy": pl.Float64,
                }
            )
        con = duckdb.connect(":memory:")
        try:
            paths_sql = "[" + ", ".join(_sql_quote(p.resolve().as_posix()) for p in files) + "]"
            cols = {
                r[0]
                for r in con.execute(
                    f"DESCRIBE SELECT * FROM read_parquet({_sql_quote(files[0].resolve().as_posix())})"
                ).fetchall()
            }
            code_col = "SECUCODE" if "SECUCODE" in cols else "symbol"
            notice_col = "NOTICE_DATE" if "NOTICE_DATE" in cols else "notice_date"
            report_col = "REPORT_DATE" if "REPORT_DATE" in cols else "report_date"
            inst_filter = ""
            if instruments:
                norms = [n for x in instruments if (n := normalize_instrument_id(x)) is not None]
                if norms:
                    in_list = ", ".join(_sql_quote(n) for n in norms)
                    inst_filter = f"AND instrument_id IN ({in_list})"

            def _opt(name: str, alias: str) -> str:
                return f"CAST({name} AS DOUBLE) AS {alias}" if name in cols else f"NULL::DOUBLE AS {alias}"

            arrow_tbl = con.sql(
                f"""
                WITH parsed AS (
                    SELECT
                        {_norm_symbol_sql(code_col)} AS instrument_id,
                        TRY_CAST(LEFT(CAST({notice_col} AS VARCHAR), 10) AS DATE) AS notice_d,
                        TRY_CAST(LEFT(CAST({report_col} AS VARCHAR), 10) AS DATE) AS report_d,
                        {_opt('ROEJQ', 'roe_jq')},
                        {_opt('EPSJB', 'eps_jb')},
                        {_opt('BPS', 'bps')},
                        {_opt('TOTALOPERATEREVETZ', 'rev_yoy')},
                        {_opt('PARENTNETPROFITTZ', 'np_yoy')}
                    FROM read_parquet({paths_sql}, union_by_name=true)
                )
                SELECT
                    instrument_id,
                    STRFTIME(notice_d, '%Y-%m-%d') AS notice_date,
                    STRFTIME(report_d, '%Y-%m-%d') AS report_date,
                    roe_jq, eps_jb, bps, rev_yoy, np_yoy
                FROM parsed
                WHERE {_is_a_share_sql('instrument_id')}
                  AND notice_d IS NOT NULL
                  AND notice_d <= DATE {_sql_quote(as_of)}
                  {inst_filter}
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY instrument_id
                    ORDER BY notice_d DESC, report_d DESC NULLS LAST
                ) = 1
                ORDER BY instrument_id
                """
            ).to_arrow_table()
            return pl.from_arrow(arrow_tbl)
        finally:
            con.close()

    def get_pit_estimates(
        self,
        as_of_date: str,
        *,
        instruments: Sequence[str] | None = None,
    ) -> pl.DataFrame:
        """Strictly query PIT analyst EPS events visible on ``as_of_date`` (``visible_from <= as_of_date``)."""
        as_of = str(as_of_date)[:10]
        est_dir = self.config.qdc_root / "cn_estimates" / "eps_pit_events" / "full"
        files = sorted(est_dir.glob("*.parquet")) if est_dir.is_dir() else []
        if not files:
            return pl.DataFrame(
                schema={
                    "instrument_id": pl.Utf8,
                    "visible_from": pl.Utf8,
                    "eps": pl.Float64,
                    "prev_eps": pl.Float64,
                    "broker_count": pl.Int64,
                }
            )
        con = duckdb.connect(":memory:")
        try:
            paths_sql = "[" + ", ".join(_sql_quote(p.resolve().as_posix()) for p in files) + "]"
            inst_filter = ""
            if instruments:
                norms = [n for x in instruments if (n := normalize_instrument_id(x)) is not None]
                if norms:
                    in_list = ", ".join(_sql_quote(n) for n in norms)
                    inst_filter = f"AND instrument_id IN ({in_list})"

            arrow_tbl = con.sql(
                f"""
                WITH parsed AS (
                    SELECT
                        {_norm_symbol_sql('symbol')} AS instrument_id,
                        CAST(visible_from AS DATE) AS vis_d,
                        CAST(eps AS DOUBLE) AS eps,
                        CAST(prev_eps AS DOUBLE) AS prev_eps
                    FROM read_parquet({paths_sql}, union_by_name=true)
                ),
                latest_vis AS (
                    SELECT
                        instrument_id,
                        vis_d,
                        AVG(eps) AS eps,
                        AVG(prev_eps) AS prev_eps,
                        COUNT(*)::BIGINT AS broker_count
                    FROM parsed
                    WHERE {_is_a_share_sql('instrument_id')}
                      AND vis_d IS NOT NULL
                      AND vis_d <= DATE {_sql_quote(as_of)}
                      {inst_filter}
                    GROUP BY instrument_id, vis_d
                )
                SELECT
                    instrument_id,
                    STRFTIME(vis_d, '%Y-%m-%d') AS visible_from,
                    eps,
                    prev_eps,
                    broker_count
                FROM latest_vis
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY vis_d DESC) = 1
                ORDER BY instrument_id
                """
            ).to_arrow_table()
            return pl.from_arrow(arrow_tbl)
        finally:
            con.close()

    def get_index_returns(
        self,
        index_code: str = "000300.XSHG",
        *,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pl.DataFrame:
        """Read daily benchmark index closes & returns from QDCData ``cn_index_1d`` (or SQLite fallback)."""
        norm_idx = index_code.strip().upper()
        if "." not in norm_idx:
            norm_idx = f"{norm_idx}.XSHG"
        elif norm_idx.endswith(".SH"):
            norm_idx = norm_idx[:-3] + ".XSHG"
        elif norm_idx.endswith(".SZ"):
            norm_idx = norm_idx[:-3] + ".XSHE"

        idx_dir = self.config.qdc_root / "cn_index_1d" / "full"
        files = sorted(idx_dir.glob("*.parquet")) if idx_dir.is_dir() else []
        if files:
            con = duckdb.connect(":memory:")
            try:
                paths_sql = "[" + ", ".join(_sql_quote(p.resolve().as_posix()) for p in files) + "]"
                cols = {
                    r[0]
                    for r in con.execute(
                        f"DESCRIBE SELECT * FROM read_parquet({_sql_quote(files[0].resolve().as_posix())})"
                    ).fetchall()
                }
                day_expr = (
                    "STRFTIME(epoch_ms(ts) + INTERVAL 8 HOUR, '%Y-%m-%d')"
                    if "ts" in cols
                    else "CAST(trade_date AS VARCHAR)"
                )
                where = [f"UPPER(TRIM(CAST(symbol AS VARCHAR))) = {_sql_quote(norm_idx)}"]
                if start_date:
                    where.append(f"trade_day >= {_sql_quote(str(start_date)[:10])}")
                if end_date:
                    where.append(f"trade_day <= {_sql_quote(str(end_date)[:10])}")
                arrow_tbl = con.sql(
                    f"""
                    WITH raw AS (
                        SELECT
                            {day_expr} AS trade_day,
                            CAST(close AS DOUBLE) AS close
                        FROM read_parquet({paths_sql}, union_by_name=true)
                        WHERE {where[0]}
                    ),
                    dedup AS (
                        SELECT trade_day, MAX(close) AS close
                        FROM raw
                        GROUP BY trade_day
                    ),
                    with_ret AS (
                        SELECT
                            trade_day,
                            close,
                            CASE
                                WHEN LAG(close) OVER (ORDER BY trade_day) > 0
                                THEN (close / LAG(close) OVER (ORDER BY trade_day)) - 1.0
                                ELSE NULL
                            END AS index_ret
                        FROM dedup
                    )
                    SELECT * FROM with_ret
                    WHERE {' AND '.join(where[1:]) if len(where) > 1 else '1=1'}
                    ORDER BY trade_day
                    """
                ).to_arrow_table()
                return pl.from_arrow(arrow_tbl)
            finally:
                con.close()

        # Fallback: read-only qdc_market.sqlite index_daily
        conn = _connect_sqlite_ro(self.config.market_db_path)
        if conn is None:
            return pl.DataFrame(schema={"trade_day": pl.Utf8, "close": pl.Float64, "index_ret": pl.Float64})
        try:
            rows = conn.execute(
                """
                SELECT trade_day, close FROM (
                    SELECT trade_day, close,
                           ROW_NUMBER() OVER (PARTITION BY trade_day ORDER BY publication_id DESC) AS rn
                    FROM index_daily
                    WHERE index_code = ?
                ) WHERE rn = 1 ORDER BY trade_day
                """,
                (norm_idx,),
            ).fetchall()
            if not rows:
                return pl.DataFrame(schema={"trade_day": pl.Utf8, "close": pl.Float64, "index_ret": pl.Float64})
            df = pl.DataFrame(
                {"trade_day": [r["trade_day"] for r in rows], "close": [float(r["close"]) for r in rows]}
            ).with_columns((pl.col("close") / pl.col("close").shift(1) - 1.0).alias("index_ret"))
            if start_date:
                df = df.filter(pl.col("trade_day") >= str(start_date)[:10])
            if end_date:
                df = df.filter(pl.col("trade_day") <= str(end_date)[:10])
            return df
        finally:
            conn.close()

    def get_market_regime_series(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pl.DataFrame:
        """Compute daily Serendipity market environment thermometer series (0-100 + 5 regimes).

        Uses strictly PIT daily breadth aggregated from ``pit_panels/`` + CSI300 daily returns,
        reusing ``app.scoring.market_environment.compute_market_environment_score``.
        """
        lf = self._scan_pit()
        breadth_df = (
            lf.group_by("trade_day")
            .agg(
                (pl.col("ret_1d") > 0).sum().alias("up_count"),
                (pl.col("ret_1d") < 0).sum().alias("down_count"),
                pl.col("is_limit_up").sum().alias("limit_up_count"),
                pl.col("is_limit_down").sum().alias("limit_down_count"),
                pl.col("amount_yuan").sum().alias("amount"),
                pl.len().alias("total_stock_count"),
            )
            .sort("trade_day")
            .collect()
        )
        if breadth_df.is_empty():
            return pl.DataFrame(
                schema={
                    "trade_day": pl.Utf8,
                    "regime_score": pl.Float64,
                    "regime_label": pl.Utf8,
                    "quality_status": pl.Utf8,
                }
            )

        idx_df = self.get_index_returns("000300.XSHG")
        idx_map: dict[str, float | None] = {}
        if not idx_df.is_empty():
            for d, r in zip(idx_df["trade_day"].to_list(), idx_df["index_ret"].to_list()):
                idx_map[str(d)] = float(r) * 100.0 if r is not None else None

        rows_list = breadth_df.to_dicts()
        breadth_history: list[dict[str, Any]] = []
        idx_hist: list[float] = []
        out_records: list[dict[str, Any]] = []
        for item in rows_list:
            td = str(item["trade_day"])
            row_dict = {
                "trade_date": td,
                "up_count": int(item["up_count"] or 0),
                "down_count": int(item["down_count"] or 0),
                "limit_up_count": int(item["limit_up_count"] or 0),
                "limit_down_count": int(item["limit_down_count"] or 0),
                "amount": float(item["amount"] or 0.0),
                "source_id": "qdc_pit_panel",
                "quality_status": "passed",
            }
            breadth_history.append(row_dict)
            ir = idx_map.get(td)
            if ir is not None:
                idx_hist.append(ir)
            window = breadth_history[-20:]
            res = compute_market_environment_score(
                window,
                index_return=ir,
                index_history=idx_hist[-10:] if idx_hist else None,
            )
            out_records.append(
                {
                    "trade_day": td,
                    "regime_score": float(res["total_score"]),
                    "regime_label": str(res["regime_label"]),
                    "quality_status": str(res["quality_status"]),
                }
            )

        out_df = pl.DataFrame(out_records)
        if start_date:
            out_df = out_df.filter(pl.col("trade_day") >= str(start_date)[:10])
        if end_date:
            out_df = out_df.filter(pl.col("trade_day") <= str(end_date)[:10])
        return out_df

    def get_graph_adjacency(self) -> pl.DataFrame:
        """Read-only bridge to Serendipity supply-chain graph adjacency mapped to A-share stocks.

        Reads ``matching_network_snapshot_v2`` + ``domain_node_binding_v2`` from
        ``serendipity_app.sqlite`` (``?mode=ro``) and domain YAML stock bindings to emit
        ``(upstream_instrument_id, downstream_instrument_id, relation_type, weight)``.
        """
        schema = {
            "upstream_instrument_id": pl.Utf8,
            "downstream_instrument_id": pl.Utf8,
            "relation_type": pl.Utf8,
            "weight": pl.Float64,
        }
        conn = _connect_sqlite_ro(self.config.app_db_path)
        if conn is None:
            return pl.DataFrame(schema=schema)
        try:
            has_net = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='matching_network_snapshot_v2'"
            ).fetchone()
            if not has_net:
                return pl.DataFrame(schema=schema)
            snap = conn.execute(
                "SELECT payload_json FROM matching_network_snapshot_v2 ORDER BY revision DESC LIMIT 1"
            ).fetchone()
            if not snap:
                return pl.DataFrame(schema=schema)
            payload = json.loads(snap["payload_json"] or "{}")
            edges = (payload.get("graph") or {}).get("edges") or []
            bindings = payload.get("bindings") or []

            # Map object_id -> set of A-share stocks via domain YAML node bindings
            domain_node_stocks: dict[tuple[str, str], list[str]] = {}
            for dom in list_domains():
                dom_id = str(dom.get("domain_id") or dom.get("id") or "")
                if not dom_id:
                    continue
                for nid, syms in _extract_domain_node_stocks(dom_id).items():
                    domain_node_stocks[(dom_id, nid)] = syms

            obj_stocks: dict[str, set[str]] = {}
            for b in bindings:
                oid = str(b.get("object_id") or "")
                did = str(b.get("domain_id") or "")
                nid = str(b.get("node_id") or "")
                if oid and (did, nid) in domain_node_stocks:
                    obj_stocks.setdefault(oid, set()).update(domain_node_stocks[(did, nid)])

            # Also check standard_object_v2 identity_json for explicit stock codes
            has_so = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='standard_object_v2'"
            ).fetchone()
            if has_so:
                for r in conn.execute("SELECT object_id, identity_json FROM standard_object_v2").fetchall():
                    try:
                        ident = json.loads(r["identity_json"] or "{}")
                    except json.JSONDecodeError:
                        continue
                    for key in ("instrument_id", "stock_code", "symbol", "ts_code"):
                        if key in ident:
                            norm = normalize_instrument_id(ident[key])
                            if norm:
                                obj_stocks.setdefault(str(r["object_id"]), set()).add(norm)

            out_rows: list[dict[str, Any]] = []
            seen_pairs: set[tuple[str, str, str]] = set()
            for edge in edges:
                src_obj = str(edge.get("source_object_id") or edge.get("from_object_id") or edge.get("source") or "")
                dst_obj = str(edge.get("target_object_id") or edge.get("to_object_id") or edge.get("target") or "")
                rel = str(edge.get("relation_type") or edge.get("kind") or "supply_chain")
                wt = float(edge.get("weight") or 1.0)
                src_syms = obj_stocks.get(src_obj, set())
                dst_syms = obj_stocks.get(dst_obj, set())
                for s_sym in src_syms:
                    for d_sym in dst_syms:
                        if s_sym == d_sym:
                            continue
                        key = (s_sym, d_sym, rel)
                        if key not in seen_pairs:
                            seen_pairs.add(key)
                            out_rows.append(
                                {
                                    "upstream_instrument_id": s_sym,
                                    "downstream_instrument_id": d_sym,
                                    "relation_type": rel,
                                    "weight": wt,
                                }
                            )
            return pl.DataFrame(out_rows, schema=schema) if out_rows else pl.DataFrame(schema=schema)
        finally:
            conn.close()

    def get_frozen_news_signals(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        mode: str = "eod_research",
        intraday_strict: bool = False,
    ) -> pl.DataFrame:
        """Read-only bridge to frozen news signals strictly honoring ADR-14.

        - When ``intraday_strict=True``, day-level/unknown-tz news rows are hard-blocked
          (excluded / rejected with ``intraday_usable=False``).
        - In ``mode='eod_research'``, day-level signals are exposed strictly keyed by
          ``available_date`` with ``intraday_usable=False`` explicitly marked.
        """
        schema = {
            "available_date": pl.Utf8,
            "instrument_id": pl.Utf8,
            "news_count": pl.Int64,
            "positive_count": pl.Int64,
            "negative_count": pl.Int64,
            "source_kind": pl.Utf8,
            "intraday_usable": pl.Boolean,
        }
        if intraday_strict and mode != "intraday":
            # ADR-14 hard block: day-level news is never permitted in strict intraday mode
            return pl.DataFrame(schema=schema)

        records: list[dict[str, Any]] = []

        # 1. Read frozen news from serendipity_app.sqlite (news_policy_raw_v2 + news_navigation_job_v2)
        conn = _connect_sqlite_ro(self.config.app_db_path)
        if conn is not None:
            try:
                has_raw = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='news_policy_raw_v2'"
                ).fetchone()
                if has_raw:
                    rows = conn.execute(
                        """
                        SELECT news_id, published_at, event_date, stock_code, raw_json
                        FROM news_policy_raw_v2
                        WHERE stock_code IS NOT NULL AND TRIM(stock_code) <> ''
                        """
                    ).fetchall()
                    for r in rows:
                        pub_raw = str(r["published_at"] or "").strip()
                        ev_raw = str(r["event_date"] or "").strip()
                        has_intraday_ts = len(pub_raw) >= 16 and ":" in pub_raw
                        if intraday_strict and not has_intraday_ts:
                            continue
                        avail_day = (pub_raw[:10] if len(pub_raw) >= 10 else ev_raw[:10]).strip()
                        if not avail_day or len(avail_day) != 10:
                            continue
                        if start_date and avail_day < str(start_date)[:10]:
                            continue
                        if end_date and avail_day > str(end_date)[:10]:
                            continue
                        norm = normalize_instrument_id(r["stock_code"])
                        if not norm:
                            continue
                        records.append(
                            {
                                "available_date": avail_day,
                                "instrument_id": norm,
                                "news_count": 1,
                                "positive_count": 1,
                                "negative_count": 0,
                                "source_kind": "serendipity_frozen_news",
                                "intraday_usable": bool(has_intraday_ts),
                            }
                        )
            finally:
                conn.close()

        # 2. Supplement from QDCData imai_infolayer/panel_news_symbol_daily (day-level -> intraday_usable=False)
        info_path = self.config.qdc_root / "imai_infolayer" / "panel_news_symbol_daily" / "full" / "all.parquet"
        if not intraday_strict and info_path.is_file():
            lf = pl.scan_parquet(str(info_path))
            if start_date:
                lf = lf.filter(pl.col("trade_date") >= str(start_date)[:10])
            if end_date:
                lf = lf.filter(pl.col("trade_date") <= str(end_date)[:10])
            info_df = lf.select(
                pl.col("trade_date").cast(pl.Utf8).alias("available_date"),
                pl.col("symbol").cast(pl.Utf8).alias("instrument_id"),
                pl.col("news_cnt").cast(pl.Int64).alias("news_count"),
                (pl.col("novel_cnt") + pl.col("policy_cnt")).cast(pl.Int64).alias("positive_count"),
                pl.col("risk_cnt").cast(pl.Int64).alias("negative_count"),
                pl.lit("qdc_imai_infolayer").alias("source_kind"),
                pl.lit(False).alias("intraday_usable"),
            ).collect()
            if not info_df.is_empty():
                if records:
                    app_df = pl.DataFrame(records, schema=schema)
                    combined = pl.concat([app_df, info_df], how="vertical")
                else:
                    combined = info_df
                return (
                    combined.group_by(["available_date", "instrument_id"])
                    .agg(
                        pl.col("news_count").sum().alias("news_count"),
                        pl.col("positive_count").sum().alias("positive_count"),
                        pl.col("negative_count").sum().alias("negative_count"),
                        pl.col("source_kind").first().alias("source_kind"),
                        pl.col("intraday_usable").all().alias("intraday_usable"),
                    )
                    .sort(["available_date", "instrument_id"])
                )

        if not records:
            return pl.DataFrame(schema=schema)
        return (
            pl.DataFrame(records, schema=schema)
            .group_by(["available_date", "instrument_id"])
            .agg(
                pl.col("news_count").sum().alias("news_count"),
                pl.col("positive_count").sum().alias("positive_count"),
                pl.col("negative_count").sum().alias("negative_count"),
                pl.col("source_kind").first().alias("source_kind"),
                pl.col("intraday_usable").all().alias("intraday_usable"),
            )
            .sort(["available_date", "instrument_id"])
        )

    def get_eastmoney_board_members(self, trade_day: str | None = None) -> pl.DataFrame:
        """Read-only bridge to Eastmoney board membership from ``qdc_market.sqlite``."""
        schema = {
            "trade_day": pl.Utf8,
            "board_code": pl.Utf8,
            "instrument_id": pl.Utf8,
        }
        conn = _connect_sqlite_ro(self.config.market_db_path)
        if conn is None:
            return pl.DataFrame(schema=schema)
        try:
            has_bms = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='board_member_set'"
            ).fetchone()
            if not has_bms:
                return pl.DataFrame(schema=schema)
            if trade_day:
                day_row = conn.execute(
                    "SELECT MAX(trade_day) FROM board_member_set WHERE system='eastmoney' AND trade_day <= ?",
                    (str(trade_day)[:10],),
                ).fetchone()
            else:
                day_row = conn.execute(
                    "SELECT MAX(trade_day) FROM board_member_set WHERE system='eastmoney'"
                ).fetchone()
            eff_day = str(day_row[0]) if day_row and day_row[0] else None
            if not eff_day:
                return pl.DataFrame(schema=schema)
            rows = conn.execute(
                """
                WITH latest_sets AS (
                    SELECT board_code, trade_day, member_set_hash,
                           ROW_NUMBER() OVER (PARTITION BY board_code ORDER BY publication_id DESC) AS rn
                    FROM board_member_set
                    WHERE system = 'eastmoney' AND trade_day = ?
                )
                SELECT s.trade_day, s.board_code, m.member_code
                FROM latest_sets s
                JOIN board_member m ON m.member_set_hash = s.member_set_hash
                WHERE s.rn = 1
                """,
                (eff_day,),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                norm = normalize_instrument_id(r["member_code"])
                if norm:
                    out.append(
                        {
                            "trade_day": str(r["trade_day"]),
                            "board_code": str(r["board_code"]),
                            "instrument_id": norm,
                        }
                    )
            return pl.DataFrame(out, schema=schema) if out else pl.DataFrame(schema=schema)
        finally:
            conn.close()
