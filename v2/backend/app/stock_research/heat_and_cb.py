"""Theme Heat Crowding 4-Quadrant, Stock Logic Keywords & CB T+0 Lead-Lag Engine (Package E4 · Module D).

Design & Glass-Box Guarantees:
- Zero new database disk usage: DuckDB zero-copy read-only queries over `D:\\数据\\QDCData`.
- Zero black-box sentiment scores: exposes objective 3D/4D coordinates (`current_rank`,
  `rank_change`, `main_net_inflow_ratio`, `winner_rate`, `top_keywords`) and explicit
  `coverage_start_date` (~mid-2026 for Eastmoney theme heat).
- Strict Shanghai timezone (`UTC+8`) formatting for all intraday `1m` timestamps (`stocks_1m`
  & `cn_cb_1m`), preventing cross-timezone alignment bugs.
- Graceful empty state when a stock has no active convertible bond.
- `writes_performed=False`, `llm_calls=0`.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from pathlib import Path
import re
from typing import Any

import duckdb

from app.platform_data.sync_engine import default_qdc_root

SHANGHAI_TZ = timezone(timedelta(hours=8))
_CODE6_RE = re.compile(r"(\d{6})")

# Curated transparent mapping of liquid A-share stocks -> active QDC convertible bonds
# (Users can also override via explicit `cb_symbol` query param).
KNOWN_STOCK_TO_CB_MAP: dict[str, tuple[str, str]] = {
    "600745": ("110081.XSHG", "闻泰转债"),
    "605166": ("111012.XSHG", "福新转债"),
    "301268": ("123215.XSHE", "铭利转债"),
    "688030": ("118007.XSHG", "山石转债"),
    "688066": ("118027.XSHG", "宏图转债"),
    "002714": ("127045.XSHE", "牧原转债"),
    "601166": ("113052.XSHG", "兴业转债"),
    "601229": ("113042.XSHG", "上银转债"),
}


def _clean_float(val: Any, digits: int = 4) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _normalize_code6(raw: str) -> str:
    m = _CODE6_RE.search(str(raw or "").strip().upper())
    if not m:
        raise ValueError(f"Invalid A-share symbol: {raw!r}")
    return m.group(1)


def _code6_to_qdc_symbol(code6: str) -> str:
    if code6.startswith(("6", "9")):
        return f"{code6}.XSHG"
    if code6.startswith(("4", "8")):
        return f"{code6}.XBSE"
    return f"{code6}.XSHE"


def _normalize_cb_symbol(raw: str) -> str:
    s = str(raw or "").strip().upper()
    m = _CODE6_RE.search(s)
    if not m:
        raise ValueError(f"Invalid CB symbol: {raw!r}")
    c6 = m.group(1)
    if ".SH" in s or ".XSHG" in s or c6.startswith("11"):
        return f"{c6}.XSHG"
    if ".BJ" in s or ".XBSE" in s or c6.startswith("81"):
        return f"{c6}.XBSE"
    return f"{c6}.XSHE"


def _parquet_files(qdc_root: Path, dataset: str) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    return [p.as_posix() for p in sorted(ds_dir.rglob("*.parquet"))]


def _resolve_day_parquet(qdc_root: Path, dataset: str, target_day: str) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    exact = list(ds_dir.rglob(f"{target_day}.parquet"))
    if exact:
        return [p.as_posix() for p in exact]
    monthly = list(ds_dir.rglob(f"{target_day[:7]}.parquet"))
    if monthly:
        return [p.as_posix() for p in monthly]
    yearly = list(ds_dir.rglob(f"{target_day[:4]}.parquet"))
    if yearly:
        return [p.as_posix() for p in yearly]
    all_f = list(ds_dir.rglob("all.parquet"))
    return [p.as_posix() for p in all_f]


def _pearson_corr(xs: list[float], ys: list[float]) -> float | None:
    n = min(len(xs), len(ys))
    if n < 10:
        return None
    mx = sum(xs[:n]) / n
    my = sum(ys[:n]) / n
    num = 0.0
    dx2 = 0.0
    dy2 = 0.0
    for i in range(n):
        dx = xs[i] - mx
        dy = ys[i] - my
        num += dx * dy
        dx2 += dx * dx
        dy2 += dy * dy
    if dx2 <= 1e-18 or dy2 <= 1e-18:
        return None
    return round(num / math.sqrt(dx2 * dy2), 4)


def get_market_heat_crowding(
    *,
    trade_date: str | None = None,
    limit: int = 100,
    qdc_root: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only market heat crowding 4-quadrant points + top 15 concept board heat."""
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    cleaned_td: str | None = None
    if trade_date and str(trade_date).strip():
        cleaned_td = str(trade_date).strip()[:10]
        date.fromisoformat(cleaned_td)

    hr_files = _parquet_files(root, "cn_theme_heat/em_hot_rank")
    hu_files = _parquet_files(root, "cn_theme_heat/em_hot_up")
    kw_files = _parquet_files(root, "cn_theme_heat/em_keyword")
    cb_board_files = _parquet_files(root, "cn_theme_heat/em_concept_board")

    if not hr_files and not hu_files:
        return {
            "status": "empty",
            "trade_date": cleaned_td,
            "coverage_start_date": None,
            "points": [],
            "concept_top15": [],
            "glassbox": None,
            "writes_performed": False,
            "llm_calls": 0,
        }

    con = duckdb.connect()
    try:
        # Resolve coverage_start_date and effective snap_date
        base_files = hr_files or hu_files
        cov_row = con.execute(
            "SELECT MIN(CAST(snap_date AS VARCHAR)), MAX(CAST(snap_date AS VARCHAR)) FROM read_parquet($f, union_by_name=true)",
            {"f": base_files},
        ).fetchone()
        coverage_start = str(cov_row[0])[:10] if cov_row and cov_row[0] else None
        max_avail = str(cov_row[1])[:10] if cov_row and cov_row[1] else None

        if cleaned_td:
            eff_row = con.execute(
                """
                SELECT MAX(CAST(snap_date AS VARCHAR))
                FROM read_parquet($f, union_by_name=true)
                WHERE CAST(snap_date AS VARCHAR) <= $td
                """,
                {"f": base_files, "td": cleaned_td},
            ).fetchone()
            eff_day = str(eff_row[0])[:10] if eff_row and eff_row[0] else None
        else:
            eff_day = max_avail

        if not eff_day:
            return {
                "status": "empty",
                "trade_date": cleaned_td,
                "coverage_start_date": coverage_start,
                "points": [],
                "concept_top15": [],
                "glassbox": None,
                "writes_performed": False,
                "llm_calls": 0,
            }

        # Pull em_hot_rank + em_hot_up on eff_day
        rank_map: dict[str, dict[str, Any]] = {}
        if hr_files:
            rows = con.execute(
                """
                SELECT
                    regexp_extract(CAST(symbol AS VARCHAR), '(\\d{6})', 1) AS code6,
                    MAX(CAST(name AS VARCHAR)) AS name,
                    MIN(CAST(current_rank AS BIGINT)) AS current_rank,
                    AVG(CAST(pct_chg AS DOUBLE)) AS pct_chg,
                    AVG(CAST(last_price AS DOUBLE)) AS last_price
                FROM read_parquet($f, union_by_name=true)
                WHERE CAST(snap_date AS VARCHAR) = $td
                GROUP BY 1
                ORDER BY current_rank ASC
                LIMIT $lim
                """,
                {"f": hr_files, "td": eff_day, "lim": int(limit)},
            ).fetchall()
            for code6, name, cr, pct, px in rows:
                c6 = str(code6 or "")
                if not c6:
                    continue
                rank_map[c6] = {
                    "code6": c6,
                    "symbol": _code6_to_qdc_symbol(c6),
                    "name": str(name or c6),
                    "current_rank": int(cr) if cr is not None else None,
                    "rank_change": None,
                    "pct_chg": _clean_float(pct, 2),
                    "last_price": _clean_float(px, 3),
                }

        if hu_files:
            rows = con.execute(
                """
                SELECT
                    regexp_extract(CAST(symbol AS VARCHAR), '(\\d{6})', 1) AS code6,
                    MAX(CAST(name AS VARCHAR)) AS name,
                    MAX(CAST(rank_change AS BIGINT)) AS rank_change,
                    MIN(CAST(current_rank AS BIGINT)) AS current_rank,
                    AVG(CAST(pct_chg AS DOUBLE)) AS pct_chg,
                    AVG(CAST(last_price AS DOUBLE)) AS last_price
                FROM read_parquet($f, union_by_name=true)
                WHERE CAST(snap_date AS VARCHAR) = $td
                GROUP BY 1
                ORDER BY rank_change DESC
                LIMIT $lim
                """,
                {"f": hu_files, "td": eff_day, "lim": int(limit)},
            ).fetchall()
            for code6, name, rc, cr, pct, px in rows:
                c6 = str(code6 or "")
                if not c6:
                    continue
                if c6 in rank_map:
                    rank_map[c6]["rank_change"] = int(rc) if rc is not None else None
                elif len(rank_map) < int(limit):
                    rank_map[c6] = {
                        "code6": c6,
                        "symbol": _code6_to_qdc_symbol(c6),
                        "name": str(name or c6),
                        "current_rank": int(cr) if cr is not None else None,
                        "rank_change": int(rc) if rc is not None else None,
                        "pct_chg": _clean_float(pct, 2),
                        "last_price": _clean_float(px, 3),
                    }

        codes = sorted(rank_map.keys())

        # Join keywords on eff_day
        kw_map: dict[str, list[str]] = {}
        if kw_files and codes:
            krows = con.execute(
                """
                SELECT
                    regexp_extract(CAST(symbol AS VARCHAR), '(\\d{6})', 1) AS code6,
                    CAST(concept_name AS VARCHAR) AS cname,
                    MAX(CAST(heat AS BIGINT)) AS h
                FROM read_parquet($f, union_by_name=true)
                WHERE CAST(snap_date AS VARCHAR) = $td
                  AND regexp_extract(CAST(symbol AS VARCHAR), '(\\d{6})', 1) = ANY($codes)
                GROUP BY 1, 2
                ORDER BY 1 ASC, 3 DESC
                """,
                {"f": kw_files, "td": eff_day, "codes": codes},
            ).fetchall()
            for c6, cname, _h in krows:
                lst = kw_map.setdefault(str(c6), [])
                if cname and str(cname) not in lst and len(lst) < 4:
                    lst.append(str(cname))

        # Join mainflow on eff_day
        mf_map: dict[str, tuple[float | None, float | None]] = {}
        mf_files = _resolve_day_parquet(root, "cn_mainflow_1d", eff_day)
        if mf_files and codes:
            mrows = con.execute(
                """
                SELECT
                    substr(CAST(symbol AS VARCHAR), 1, 6) AS code6,
                    AVG(CAST(today_main_net_inflow_ratio AS DOUBLE)) AS ratio,
                    AVG(CAST(today_main_net_inflow AS DOUBLE)) AS net_amt
                FROM read_parquet($f, union_by_name=true)
                WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) = $td
                  AND substr(CAST(symbol AS VARCHAR), 1, 6) = ANY($codes)
                GROUP BY 1
                """,
                {"f": mf_files, "td": eff_day, "codes": codes},
            ).fetchall()
            for c6, ratio, net_amt in mrows:
                mf_map[str(c6)] = (_clean_float(ratio, 2), _clean_float(net_amt, 2))

        # Join winner_rate from cn_chips/cyq_perf on latest available trade_date <= eff_day
        # (cn_chips frequently lags cn_theme_heat by 1 trading day on the latest session)
        chip_map: dict[str, float | None] = {}
        chips_day: str | None = None
        chip_files = _resolve_day_parquet(root, "cn_chips/cyq_perf", eff_day)
        all_chip_files = _parquet_files(root, "cn_chips/cyq_perf")
        probe_chip_files = chip_files or all_chip_files[-2:]
        if probe_chip_files and codes:
            ch_row = con.execute(
                """
                SELECT MAX(substr(CAST(trade_date AS VARCHAR), 1, 10))
                FROM read_parquet($f, union_by_name=true)
                WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) <= $td
                """,
                {"f": probe_chip_files, "td": eff_day},
            ).fetchone()
            chips_day = str(ch_row[0])[:10] if ch_row and ch_row[0] else None
            if not chips_day and all_chip_files and all_chip_files != probe_chip_files:
                ch_row2 = con.execute(
                    """
                    SELECT MAX(substr(CAST(trade_date AS VARCHAR), 1, 10))
                    FROM read_parquet($f, union_by_name=true)
                    WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) <= $td
                    """,
                    {"f": all_chip_files[-3:], "td": eff_day},
                ).fetchone()
                chips_day = str(ch_row2[0])[:10] if ch_row2 and ch_row2[0] else None
                probe_chip_files = all_chip_files[-3:]
            if chips_day:
                day_chip_files = _resolve_day_parquet(root, "cn_chips/cyq_perf", chips_day) or probe_chip_files
                crows = con.execute(
                    """
                    SELECT
                        substr(CAST(ts_code AS VARCHAR), 1, 6) AS code6,
                        AVG(CAST(winner_rate AS DOUBLE)) AS wr
                    FROM read_parquet($f, union_by_name=true)
                    WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) = $cd
                      AND substr(CAST(ts_code AS VARCHAR), 1, 6) = ANY($codes)
                    GROUP BY 1
                    """,
                    {"f": day_chip_files, "cd": chips_day, "codes": codes},
                ).fetchall()
                for c6, wr in crows:
                    chip_map[str(c6)] = _clean_float(wr, 2)

        # Concept board Top 15 (latest snap_date <= eff_day)
        concept_top15: list[dict[str, Any]] = []
        concept_day: str | None = None
        if cb_board_files:
            cd_row = con.execute(
                """
                SELECT MAX(CAST(snap_date AS VARCHAR))
                FROM read_parquet($f, union_by_name=true)
                WHERE CAST(snap_date AS VARCHAR) <= $td
                """,
                {"f": cb_board_files, "td": eff_day},
            ).fetchone()
            concept_day = str(cd_row[0])[:10] if cd_row and cd_row[0] else None
            if concept_day:
                brows = con.execute(
                    """
                    SELECT
                        CAST(rank AS BIGINT) AS rk,
                        CAST(sector_name AS VARCHAR) AS sname,
                        CAST(sector_code AS VARCHAR) AS scode,
                        CAST(pct_chg AS DOUBLE) AS pct,
                        CAST(turnover_rate AS DOUBLE) AS tr,
                        CAST(up_count AS BIGINT) AS up_c,
                        CAST(down_count AS BIGINT) AS dn_c,
                        CAST(leading_stock AS VARCHAR) AS leader,
                        CAST(leading_stock_chg AS DOUBLE) AS leader_chg
                    FROM read_parquet($f, union_by_name=true)
                    WHERE CAST(snap_date AS VARCHAR) = $cd
                    ORDER BY rk ASC
                    LIMIT 15
                    """,
                    {"f": cb_board_files, "cd": concept_day},
                ).fetchall()
                for rk, sname, scode, pct, tr, up_c, dn_c, leader, lchg in brows:
                    concept_top15.append(
                        {
                            "rank": int(rk) if rk is not None else None,
                            "sector_name": str(sname or "--"),
                            "sector_code": str(scode or ""),
                            "pct_chg": _clean_float(pct, 2),
                            "turnover_rate": _clean_float(tr, 2),
                            "up_count": int(up_c) if up_c is not None else None,
                            "down_count": int(dn_c) if dn_c is not None else None,
                            "leading_stock": str(leader or "--"),
                            "leading_stock_chg": _clean_float(lchg, 2),
                        }
                    )
    finally:
        con.close()

    points: list[dict[str, Any]] = []
    for c6, item in rank_map.items():
        mf_ratio, mf_net = mf_map.get(c6, (None, None))
        points.append(
            {
                **item,
                "main_net_inflow_ratio": mf_ratio,
                "main_net_inflow_wan": mf_net,
                "winner_rate": chip_map.get(c6),
                "top_keywords": kw_map.get(c6, []),
            }
        )
    points.sort(key=lambda x: (x["current_rank"] if x["current_rank"] is not None else 999999))

    with_both = sum(
        1 for p in points if p["main_net_inflow_ratio"] is not None and p["winner_rate"] is not None
    )

    return {
        "status": "ready" if points else "empty",
        "trade_date": eff_day,
        "chips_trade_date": chips_day,
        "concept_trade_date": concept_day,
        "coverage_start_date": coverage_start,
        "point_count": len(points),
        "points": points,
        "concept_top15": concept_top15,
        "glassbox": {
            "formula": "X轴 = 主力净流入占比(%)；Y轴 = 筹码获利盘比例 winner_rate(%)；气泡大小 = 人气排名倒数 / 飙升位次（无黑箱情绪综合分）",
            "substitution": (
                f"观测日 {eff_day}（筹码获利盘最近可用日 {chips_day or '--'}）：共纳入东财人气/飙升 Top {len(points)} 标的，"
                f"其中 {with_both} 只同时具备主力净占比与筹码获利盘坐标；"
                f"概念热度 Top15 观测日 {concept_day or '--'}。"
            ),
            "lineage": {
                "datasets": [
                    "cn_theme_heat/em_hot_rank",
                    "cn_theme_heat/em_hot_up",
                    "cn_theme_heat/em_keyword",
                    "cn_theme_heat/em_concept_board",
                    "cn_mainflow_1d",
                    "cn_chips/cyq_perf",
                ],
                "as_of_date": eff_day,
                "availability_note": (
                    f"东财人气/热词/概念热度历史覆盖始于 {coverage_start or '2026-06-29'}（2026 年中起步）；"
                    + (
                        f"筹码获利盘数据滞后 1 日，已诚实对齐至最近可用日 {chips_day}。"
                        if chips_day and chips_day != eff_day
                        else "主力资金与筹码获利盘日期同日对齐。"
                    )
                ),
                "limitations": [
                    "四象限仅呈现客观三维坐标（主力流向 × 获利盘 × 人气），不生成黑箱情绪分或交易信号。",
                    "部分次新/停牌股缺少主力流向或筹码获利盘时按 ADR-02 保留 NULL，不补零。",
                ],
            },
        },
        "writes_performed": False,
        "llm_calls": 0,
    }


def _resolve_linked_cb(code6: str, explicit_cb: str | None = None) -> tuple[str | None, str | None, str]:
    if explicit_cb and str(explicit_cb).strip():
        cb_sym = _normalize_cb_symbol(explicit_cb)
        return cb_sym, cb_sym.split(".")[0], "explicit_param"
    known = KNOWN_STOCK_TO_CB_MAP.get(code6)
    if known:
        return known[0], known[1], "curated_active_map"
    return None, None, "none"


def get_stock_heat_and_cb(
    symbol: str,
    *,
    trade_date: str | None = None,
    cb_symbol: str | None = None,
    qdc_root: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only stock Eastmoney logic keywords + optional convertible bond 1m T+0 lead-lag."""
    code6 = _normalize_code6(symbol)
    qdc_sym = _code6_to_qdc_symbol(code6)
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()

    cleaned_td: str | None = None
    if trade_date and str(trade_date).strip():
        cleaned_td = str(trade_date).strip()[:10]
        date.fromisoformat(cleaned_td)

    kw_files = _parquet_files(root, "cn_theme_heat/em_keyword")
    cb_sym, cb_name, cb_source = _resolve_linked_cb(code6, explicit_cb=cb_symbol)

    coverage_start: str | None = None
    latest_kw_date: str | None = None
    latest_keywords: list[dict[str, Any]] = []
    heat_trajectory: list[dict[str, Any]] = []

    con = duckdb.connect()
    try:
        # 1. Stock logic keywords & heat trajectory
        if kw_files:
            cov_r = con.execute(
                "SELECT MIN(CAST(snap_date AS VARCHAR)), MAX(CAST(snap_date AS VARCHAR)) FROM read_parquet($f, union_by_name=true)",
                {"f": kw_files},
            ).fetchone()
            coverage_start = str(cov_r[0])[:10] if cov_r and cov_r[0] else None
            upper_d = cleaned_td or (str(cov_r[1])[:10] if cov_r and cov_r[1] else "9999-12-31")

            krows = con.execute(
                """
                SELECT
                    CAST(snap_date AS VARCHAR) AS sd,
                    CAST(concept_name AS VARCHAR) AS cname,
                    CAST(concept_code AS VARCHAR) AS ccode,
                    MAX(CAST(heat AS BIGINT)) AS h
                FROM read_parquet($f, union_by_name=true)
                WHERE regexp_extract(CAST(symbol AS VARCHAR), '(\\d{6})', 1) = $code6
                  AND CAST(snap_date AS VARCHAR) <= $upper_d
                GROUP BY 1, 2, 3
                ORDER BY sd DESC, h DESC
                LIMIT 120
                """,
                {"f": kw_files, "code6": code6, "upper_d": upper_d},
            ).fetchall()

            by_day: dict[str, list[dict[str, Any]]] = {}
            for sd, cname, ccode, h in krows:
                sd_s = str(sd)[:10]
                by_day.setdefault(sd_s, []).append(
                    {
                        "concept_name": str(cname or "--"),
                        "concept_code": str(ccode or ""),
                        "heat": int(h) if h is not None else 0,
                    }
                )
            if by_day:
                sorted_days = sorted(by_day.keys())
                latest_kw_date = sorted_days[-1]
                latest_keywords = by_day[latest_kw_date][:12]
                for d in sorted_days[-15:]:
                    items = by_day[d]
                    heat_trajectory.append(
                        {
                            "snap_date": d,
                            "total_heat": sum(x["heat"] for x in items),
                            "top_concept": items[0]["concept_name"] if items else "--",
                            "keyword_count": len(items),
                        }
                    )

        # 2. Convertible bond 1m T+0 lead-lag (if linked CB exists)
        cb_linkage: dict[str, Any] = {
            "has_cb": False,
            "cb_symbol": cb_sym,
            "cb_name": cb_name,
            "cb_match_source": cb_source,
            "trade_date": cleaned_td,
            "reason": "no_active_cb_linked" if not cb_sym else "no_intraday_1m_data",
            "series": [],
            "lead_lag": [],
            "tick_summary": None,
        }

        if cb_sym:
            # Resolve target day for 1m comparison (fall back to latest available cn_cb_1m <= cleaned_td)
            cb_1m_dir = root / "cn_cb_1m"
            dated_cb_days = (
                [p.stem for p in sorted(cb_1m_dir.rglob("*.parquet")) if len(p.stem) == 10]
                if cb_1m_dir.exists()
                else []
            )
            intraday_day = cleaned_td
            if intraday_day:
                if not _resolve_day_parquet(root, "cn_cb_1m", intraday_day) and dated_cb_days:
                    prior = [d for d in dated_cb_days if d <= intraday_day]
                    if prior:
                        intraday_day = prior[-1]
            elif dated_cb_days:
                intraday_day = dated_cb_days[-1]
            if intraday_day:
                cb_1m_files = _resolve_day_parquet(root, "cn_cb_1m", intraday_day)
                st_1m_files = _resolve_day_parquet(root, "stocks_1m", intraday_day)
                if cb_1m_files and st_1m_files:
                    cb_rows = con.execute(
                        """
                        SELECT CAST(ts AS BIGINT) AS ts, CAST(open AS DOUBLE) AS o, CAST(close AS DOUBLE) AS c, CAST(amount AS DOUBLE) AS amt
                        FROM read_parquet($f, union_by_name=true)
                        WHERE CAST(symbol AS VARCHAR) = $sym
                        ORDER BY ts ASC
                        """,
                        {"f": cb_1m_files, "sym": cb_sym},
                    ).fetchall()
                    st_rows = con.execute(
                        """
                        SELECT CAST(ts AS BIGINT) AS ts, CAST(open AS DOUBLE) AS o, CAST(close AS DOUBLE) AS c, CAST(amount AS DOUBLE) AS amt
                        FROM read_parquet($f, union_by_name=true)
                        WHERE CAST(symbol AS VARCHAR) = $sym
                        ORDER BY ts ASC
                        """,
                        {"f": st_1m_files, "sym": qdc_sym},
                    ).fetchall()

                    # Strict SHANGHAI_TZ (UTC+8) minute alignment
                    cb_by_min: dict[str, tuple[float, float]] = {}
                    for ts_ms, o, c, amt in cb_rows:
                        if ts_ms is None or c is None or float(c) <= 0:
                            continue
                        dt_sh = datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=SHANGHAI_TZ)
                        if dt_sh.strftime("%Y-%m-%d") != intraday_day:
                            continue
                        cb_by_min[dt_sh.strftime("%H:%M")] = (float(o or c), float(c))

                    st_by_min: dict[str, tuple[float, float]] = {}
                    for ts_ms, o, c, amt in st_rows:
                        if ts_ms is None or c is None or float(c) <= 0:
                            continue
                        dt_sh = datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=SHANGHAI_TZ)
                        if dt_sh.strftime("%Y-%m-%d") != intraday_day:
                            continue
                        st_by_min[dt_sh.strftime("%H:%M")] = (float(o or c), float(c))

                    common_mins = sorted(set(cb_by_min.keys()) & set(st_by_min.keys()))
                    if len(common_mins) >= 15:
                        cb_base = cb_by_min[common_mins[0]][0]
                        st_base = st_by_min[common_mins[0]][0]
                        series: list[dict[str, Any]] = []
                        cb_rets: list[float] = []
                        st_rets: list[float] = []
                        prev_cb_c: float | None = None
                        prev_st_c: float | None = None
                        for hhmm in common_mins:
                            _, cb_c = cb_by_min[hhmm]
                            _, st_c = st_by_min[hhmm]
                            cb_pct = (cb_c / cb_base - 1.0) * 100.0 if cb_base > 0 else 0.0
                            st_pct = (st_c / st_base - 1.0) * 100.0 if st_base > 0 else 0.0
                            series.append(
                                {
                                    "time": hhmm,
                                    "stock_close": round(st_c, 3),
                                    "cb_close": round(cb_c, 3),
                                    "stock_pct": round(st_pct, 3),
                                    "cb_pct": round(cb_pct, 3),
                                    "spread_pct": round(cb_pct - st_pct, 3),
                                }
                            )
                            if prev_cb_c is not None and prev_st_c is not None and prev_cb_c > 0 and prev_st_c > 0:
                                cb_rets.append(cb_c / prev_cb_c - 1.0)
                                st_rets.append(st_c / prev_st_c - 1.0)
                            prev_cb_c = cb_c
                            prev_st_c = st_c

                        # Compute lead-lag correlations ρ(Δr_cb(t-k), Δr_stock(t)) for k in (0, 1, 2, 3, 5)
                        lead_lag: list[dict[str, Any]] = []
                        for k in (0, 1, 2, 3, 5):
                            if k == 0:
                                corr = _pearson_corr(cb_rets, st_rets)
                                label = "同步 (k=0m)"
                            else:
                                corr = _pearson_corr(cb_rets[:-k], st_rets[k:])
                                label = f"转债领先 {k} 分钟 (k={k}m)"
                            lead_lag.append(
                                {
                                    "lag_minutes": k,
                                    "label": label,
                                    "correlation": corr,
                                    "sample_bars": max(0, len(cb_rets) - k),
                                }
                            )

                        # Optional cn_cb_tick active buy/sell summary
                        # Verified against cn_cb_1m.amount on both SH & SZ: volume is in 手 (1 手 = 10 张), price is per 张.
                        tick_summary: dict[str, Any] | None = None
                        cb_tick_files = _resolve_day_parquet(root, "cn_cb_tick", intraday_day)
                        if cb_tick_files:
                            cb_code6 = cb_sym.split(".")[0]
                            trow = con.execute(
                                """
                                SELECT
                                    COUNT(*) AS ticks,
                                    SUM(CASE WHEN bs = 0 THEN CAST(price AS DOUBLE) * CAST(volume AS DOUBLE) * 10.0 ELSE 0 END) AS buy_amt,
                                    SUM(CASE WHEN bs = 1 THEN CAST(price AS DOUBLE) * CAST(volume AS DOUBLE) * 10.0 ELSE 0 END) AS sell_amt
                                FROM read_parquet($f, union_by_name=true)
                                WHERE CAST(code AS VARCHAR) = $c6
                                  AND substr(CAST(trade_date AS VARCHAR), 1, 10) = $td
                                  AND bs <> 8
                                """,
                                {"f": cb_tick_files, "c6": cb_code6, "td": intraday_day},
                            ).fetchone()
                            if trow and int(trow[0] or 0) > 0:
                                b_amt = float(trow[1] or 0.0)
                                s_amt = float(trow[2] or 0.0)
                                tick_summary = {
                                    "tick_count": int(trow[0]),
                                    "active_buy_amt": round(b_amt, 2),
                                    "active_sell_amt": round(s_amt, 2),
                                    "net_active_amt": round(b_amt - s_amt, 2),
                                    "volume_unit_note": "1手=10张 (price×volume×10)",
                                }

                        cb_linkage = {
                            "has_cb": True,
                            "cb_symbol": cb_sym,
                            "cb_name": cb_name,
                            "cb_match_source": cb_source,
                            "trade_date": intraday_day,
                            "reason": None,
                            "bar_count": len(series),
                            "series": series,
                            "lead_lag": lead_lag,
                            "tick_summary": tick_summary,
                        }
    finally:
        con.close()

    lead_sub = "无关联存续可转债或当日无 1m 分时数据（优雅空态）"
    if cb_linkage["has_cb"]:
        parts = [
            f"k={item['lag_minutes']}m: {item['correlation'] if item['correlation'] is not None else 'NULL'}"
            for item in cb_linkage["lead_lag"]
        ]
        lead_sub = (
            f"基准日 {cb_linkage['trade_date']}（上海时区 UTC+8 对齐 {cb_linkage.get('bar_count', 0)} 根 1m K 线），"
            f"关联转债 {cb_linkage['cb_name']}({cb_linkage['cb_symbol']})：" + " · ".join(parts)
        )

    return {
        "symbol": qdc_sym,
        "code6": code6,
        "keywords": {
            "coverage_start_date": coverage_start,
            "latest_date": latest_kw_date,
            "items": latest_keywords,
            "trajectory": heat_trajectory,
        },
        "cb_linkage": cb_linkage,
        "glassbox": {
            "formula": "分时涨跌幅 = (close_t / open_09:30 - 1)×100%；领先滞后相关系数 ρ(k) = Corr(Δr_cb(t-k), Δr_stock(t))，k ∈ {0,1,2,3,5} 分钟",
            "substitution": lead_sub,
            "lineage": {
                "datasets": [
                    "cn_theme_heat/em_keyword",
                    "cn_cb_1m",
                    "stocks_1m",
                    "cn_cb_tick",
                ],
                "as_of_date": cb_linkage.get("trade_date") or latest_kw_date or cleaned_td,
                "availability_note": f"东财热词始于 {coverage_start or '2026-06-29'}；1m 分时时间戳严格按上海时区（UTC+8）对齐。",
                "limitations": [
                    "领先滞后相关系数仅反映当日分钟级统计关联，不代表稳定套利信号。",
                    "无关联存续可转债的个股优雅降级，不报错、不伪造数据。",
                ],
            },
        },
        "writes_performed": False,
        "llm_calls": 0,
    }
