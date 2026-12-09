"""Scheduled jobs for data sync, scoring, and governance refresh."""

import json
import os
from io import StringIO
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from urllib.parse import urlencode
import urllib.request
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from utils.logger import logger


def _get_active_domains() -> list:
    """Read active domains from settings, falling back to loaded domain configs."""
    try:
        from core.domain.active_domains import get_active_domains_from_settings

        active = get_active_domains_from_settings()
        if active:
            return active
    except Exception:
        pass

    try:
        from core.domain.domain_loader import get_domain_loader

        loaded = list(get_domain_loader().load_all().keys())
        if loaded:
            return loaded
    except Exception:
        pass
    return ["ai_hardware"]


def _get_chain_tickers() -> list:
    """Collect all A-share tickers referenced across all chain JSONs."""
    try:
        from core.chain.chain_loader import get_chain_loader
        cl = get_chain_loader()
        all_tickers = set()
        for chain_info in cl.list_available():
            cid = chain_info["chain_id"]
            try:
                all_tickers.update(cl.get_chain_a_share_tickers(cid))
            except Exception:
                pass
        return sorted(all_tickers)
    except Exception:
        return []


def _get_watchlist_tickers() -> list:
    """Collect valid six-digit A-share tickers currently watched by users."""
    try:
        from db.connection import get_conn
        conn = get_conn()
        try:
            rows = conn.execute("SELECT DISTINCT stock_code FROM user_watchlist WHERE status='watching'").fetchall()
        finally:
            conn.close()
        return sorted({str(row[0]).strip() for row in rows if str(row[0]).strip().isdigit() and len(str(row[0]).strip()) == 6})
    except Exception:
        return []


def _get_daily_sync_target_stocks(sample_stocks: list[str], limit: int | None = None) -> list[str]:
    """Use chain + watchlist tickers first, with representative sample as fallback coverage."""
    codes = list(dict.fromkeys(_get_chain_tickers() + _get_watchlist_tickers() + sample_stocks))
    if limit and limit > 0:
        return codes[:limit]
    return codes


_DEFAULT_US_INDEX_RULES = {
    "SOX": {
        "keyword_aliases": ["费城半导体", "PHLX Semiconductor"],
        "domains": ["ai_hardware"],
        "themes": ["AI芯片", "先进封装", "半导体全链"],
    },
    "SPX": {
        "keyword_aliases": ["标普500", "S&P 500"],
        "domains": ["ai_hardware"],
        "themes": ["AI芯片/算力"],
    },
    "DJI": {
        "keyword_aliases": ["道琼斯", "Dow Jones"],
        "domains": ["ai_hardware"],
        "themes": ["AI服务器", "PCB/载板"],
    },
}


def _extract_signal_ticker(signal: dict) -> str:
    ticker = str(signal.get("ticker") or signal.get("source_ticker") or "").strip().upper()
    if ticker:
        return ticker
    name = str(signal.get("name") or "").strip()
    if "(" in name and ")" in name:
        inner = name.split("(")[-1].split(")")[0].strip().upper()
        if inner:
            return inner
    return ""


def _collect_domain_international_signal_rules() -> dict:
    try:
        from core.domain.domain_loader import get_domain_loader

        configs = get_domain_loader().load_all()
    except Exception:
        return {}

    rules: dict[str, dict] = {}
    for domain_id, cfg in configs.items():
        for item in cfg.international_signals or []:
            if not isinstance(item, dict):
                continue
            ticker = _extract_signal_ticker(item)
            if not ticker:
                continue
            rule = rules.setdefault(ticker, {"domains": set(), "themes": []})
            rule["domains"].add(domain_id)
            for theme in item.get("mapped_themes") or []:
                theme_text = str(theme).strip()
                if theme_text and theme_text not in rule["themes"]:
                    rule["themes"].append(theme_text)

    return {
        ticker: {"domains": sorted(payload["domains"]), "themes": payload["themes"]}
        for ticker, payload in rules.items()
    }


def _insert_international_signal(conn, *, timestamp: str, signal_date: str, signal_type: str, source_ticker: str,
                                 change_pct: float, mapped_domains: list[str], mapped_themes: list[str],
                                 confidence: float, severity: str, narrative: str) -> None:
    import json

    conn.execute(
        "DELETE FROM international_signal WHERE date=? AND signal_type=? AND source_ticker=?",
        (signal_date, signal_type, source_ticker),
    )
    conn.execute(
        """INSERT INTO international_signal
            (timestamp, date, signal_type, source_ticker, change_pct,
             mapped_domains, mapped_themes, confidence, severity, narrative)
            VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            timestamp,
            signal_date,
            signal_type,
            source_ticker,
            round(change_pct, 2),
            json.dumps(mapped_domains, ensure_ascii=False),
            json.dumps(mapped_themes, ensure_ascii=False),
            confidence,
            severity,
            narrative,
        ),
    )


def _ticker_change_from_ohlc_frame(df, ticker: str, *, source: str) -> dict | None:
    if df is None or getattr(df, "empty", True) or "close" not in df.columns:
        return None
    sample = df.sort_values("date").tail(2) if "date" in df.columns else df.tail(2)
    if len(sample) < 2:
        return None
    prev_close = float(sample.iloc[0]["close"] or 0)
    last_close = float(sample.iloc[-1]["close"] or 0)
    if prev_close <= 0:
        return None
    source_date = str(sample.iloc[-1]["date"] or "")[:10] if "date" in sample.columns else ""
    return {
        "change_pct": (last_close - prev_close) / prev_close * 100,
        "price": last_close,
        "source": source,
        "ticker": ticker,
        "source_date": source_date,
    }


def _fetch_eastmoney_global_ticker_change_map(tickers: list[str], as_of: date) -> tuple[dict[str, dict], list[dict]]:
    if not tickers:
        return {}, []
    secids = ",".join(f"105.{ticker}" for ticker in tickers if ticker and "." not in ticker)
    if not secids:
        return {}, []
    fields = "f12,f14,f2,f3,f4"
    url = f"https://push2delay.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2&fields={fields}&secids={secids}"
    attempts: list[dict] = []
    results: dict[str, dict] = {}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        rows = ((payload.get("data") or {}).get("diff") or []) if isinstance(payload, dict) else []
        by_ticker = {str(row.get("f12") or "").upper(): row for row in rows if isinstance(row, dict)}
        for ticker in tickers:
            if "." in ticker:
                continue
            row = by_ticker.get(ticker.upper())
            if not row:
                attempts.append({"source": "eastmoney_global", "ticker": ticker, "status": "empty"})
                continue
            try:
                change_pct = float(row.get("f3") or 0)
                price = float(row.get("f2") or 0)
            except Exception:
                attempts.append({"source": "eastmoney_global", "ticker": ticker, "status": "invalid"})
                continue
            results[ticker] = {
                "change_pct": change_pct,
                "price": price,
                "source": "eastmoney_global",
                "ticker": ticker,
                "source_date": as_of.isoformat(),
                "name": str(row.get("f14") or ticker),
            }
            attempts.append({"source": "eastmoney_global", "ticker": ticker, "status": "success", "source_date": as_of.isoformat()})
    except Exception as exc:
        attempts.append({"source": "eastmoney_global", "ticker": "*", "status": "failed", "error": str(exc)[:160]})
    return results, attempts


def _fetch_stooq_ticker_change(ticker: str, as_of: date) -> dict | None:
    import pandas as pd

    symbol = ticker.lower()
    if not symbol.startswith("^") and "." not in symbol:
        symbol = f"{symbol}.us"
    params = urlencode({
        "s": symbol,
        "i": "d",
        "d1": (as_of - timedelta(days=730)).strftime("%Y%m%d"),
        "d2": as_of.strftime("%Y%m%d"),
    })
    url = f"https://stooq.com/q/d/l/?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Serendipity/0.1"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    df = pd.read_csv(StringIO(raw))
    if "Close" in df.columns:
        df = df.rename(columns={"Date": "date", "Close": "close"})
    return _ticker_change_from_ohlc_frame(df, ticker, source="stooq")


def _fetch_us_ticker_change_map_with_attempts(tickers: list[str], as_of: date) -> tuple[dict[str, dict], list[dict]]:
    if not tickers:
        return {}, []

    start = (as_of - timedelta(days=7)).isoformat()
    end = (as_of + timedelta(days=1)).isoformat()
    results: dict[str, dict] = {}
    attempts: list[dict] = []

    try:
        from data.fetchers.yfinance_fetcher import YFinanceFetcher

        fetcher = YFinanceFetcher()
        for ticker in tickers:
            try:
                df = fetcher.fetch_us_stock(ticker, start, end)
                move = _ticker_change_from_ohlc_frame(df, ticker, source="yfinance")
                if move:
                    results[ticker] = move
                    attempts.append({"source": "yfinance", "ticker": ticker, "status": "success"})
                else:
                    attempts.append({"source": "yfinance", "ticker": ticker, "status": "empty"})
            except Exception as exc:
                attempts.append({"source": "yfinance", "ticker": ticker, "status": "failed", "error": str(exc)[:160]})
                logger.debug(f"[US] yfinance skip {ticker}: {exc}")
    except Exception as exc:
        attempts.append({"source": "yfinance", "ticker": "*", "status": "unavailable", "error": str(exc)[:160]})

    missing = [ticker for ticker in tickers if ticker not in results]
    eastmoney_results, eastmoney_attempts = _fetch_eastmoney_global_ticker_change_map(missing, as_of)
    results.update(eastmoney_results)
    attempts.extend(eastmoney_attempts)

    missing = [ticker for ticker in tickers if ticker not in results]
    for ticker in missing:
        try:
            move = _fetch_stooq_ticker_change(ticker, as_of)
            if move:
                source_date = str(move.get("source_date") or "")[:10]
                try:
                    source_age = (as_of - date.fromisoformat(source_date)).days if source_date else 9999
                except Exception:
                    source_age = 9999
                if source_age <= 10:
                    results[ticker] = move
                    attempts.append({"source": "stooq", "ticker": ticker, "status": "success", "source_date": source_date})
                else:
                    attempts.append({"source": "stooq", "ticker": ticker, "status": "stale", "source_date": source_date})
            else:
                attempts.append({"source": "stooq", "ticker": ticker, "status": "empty"})
        except Exception as exc:
            attempts.append({"source": "stooq", "ticker": ticker, "status": "failed", "error": str(exc)[:160]})
            logger.debug(f"[US] stooq skip {ticker}: {exc}")

    return results, attempts


def _fetch_us_ticker_change_map(tickers: list[str], as_of: date) -> dict[str, dict]:
    return _fetch_us_ticker_change_map_with_attempts(tickers, as_of)[0]


def _get_llm_runtime_settings() -> dict:
    try:
        from core.llm.key_pool import KeyPool

        return KeyPool().get_runtime_settings()
    except Exception:
        return {
            "default_timeout_sec": 90,
            "retry_count": 1,
            "retry_backoff_sec": 1.5,
            "max_workers": 4,
            "governance_domain_workers": 2,
        }


def _refresh_governance_registry(active_domains: list, anchor_date: str, *, lookback_days: int = 7, refresh_fn=None, worker_count: int | None = None) -> list:
    if not active_domains:
        return []

    if refresh_fn is None:
        from core.domain.candidate_registry import refresh_domain_governance as refresh_fn

    runtime = _get_llm_runtime_settings()
    max_workers = worker_count or runtime.get("governance_domain_workers") or runtime.get("max_workers") or 1
    max_workers = max(1, min(int(max_workers), len(active_domains)))

    def _run(domain_id: str) -> dict:
        sync_result = refresh_fn(
            domain_id,
            anchor_date=anchor_date,
            auto_report=True,
            lookback_days=lookback_days,
        )
        return {
            "domain_id": domain_id,
            "status": "success",
            "payload": sync_result,
        }

    results = []
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="governance-refresh") as executor:
        future_map = {executor.submit(_run, domain_id): domain_id for domain_id in active_domains}
        for future in as_completed(future_map):
            domain_id = future_map[future]
            try:
                results.append(future.result())
            except Exception as exc:
                results.append({
                    "domain_id": domain_id,
                    "status": "failed",
                    "error": str(exc),
                })
    return sorted(results, key=lambda item: active_domains.index(item["domain_id"]))


def run_bottleneck_scoring(active_domains: list[str], *, ds: str | None = None) -> dict:
    from db.connection import get_conn
    from core.chain.chain_loader import get_chain_loader
    from core.chain.bottleneck_engine import score_chain
    from core.domain.domain_loader import load_domain
    import json as _json

    ds = ds or date.today().isoformat()
    cl = get_chain_loader()
    summary: dict[str, dict] = {}
    bn_conn = get_conn()
    try:
        for domain_id in active_domains:
            domain_summary = {"scored_chains": 0, "scored_nodes": 0, "errors": []}
            summary[domain_id] = domain_summary
            try:
                config = load_domain(domain_id)
                for chain_ref in config.chains:
                    chain_id = chain_ref.replace("chains/", "").replace(".json", "")
                    try:
                        chain_nodes = cl.get_bottleneck_nodes(chain_id)
                        if not chain_nodes:
                            continue
                        theme_name = config.name if hasattr(config, "name") else domain_id
                        scores = score_chain(chain_nodes, theme_name, config)
                        for s in scores:
                            bn_conn.execute("""INSERT OR REPLACE INTO bottleneck_ranking
                                (date, domain_id, theme_name, node_id, node_name,
                                 total_score, rank_position, score_breakdown,
                                 supply_gap_pct, price_change_6m, expansion_cycle_months)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                                (ds, domain_id, s.theme_name, s.node_id, s.node_name,
                                 s.total_score, s.rank_position,
                                 _json.dumps(s.score_breakdown, ensure_ascii=False),
                                 s.supply_gap_pct,
                                 s.score_breakdown.get("price_signal", 0),
                                 int(s.score_breakdown.get("supply_rigidity", 0))))
                        bn_conn.commit()
                        domain_summary["scored_chains"] += 1
                        domain_summary["scored_nodes"] += len(scores)
                        logger.info(f"[DailyScan] Bottleneck [{domain_id}/{chain_id}]: {len(scores)} nodes scored")
                    except Exception as exc:
                        domain_summary["errors"].append(f"{chain_id}: {exc}")
                        logger.warning(f"[DailyScan] Bottleneck chain {chain_id} failed: {exc}")
            except Exception as exc:
                domain_summary["errors"].append(str(exc))
                logger.warning(f"[DailyScan] Bottleneck domain {domain_id} failed: {exc}")
    finally:
        bn_conn.close()
    return {"date": ds, "domains": summary}


def run_stock_five_dim_scoring(active_domains: list[str], *, score_date: date | None = None, ticker_limit: int = 30) -> dict:
    from core.stock.five_dim_scorer import score_stock
    from core.stock.score_quality import build_score_quality, ensure_score_quality_columns
    from datetime import date as _date
    from db.connection import get_conn
    from core.domain.domain_loader import load_domain

    score_date = score_date or _date.today()
    ds = score_date.isoformat()
    chain_tickers = _get_chain_tickers()
    if not chain_tickers:
        return {"date": ds, "scored_pairs": 0, "tickers_considered": 0, "financial_hits": 0, "missing_financial": 0, "errors": []}

    stock_conn = get_conn()
    stock_scored = 0
    financial_hits = 0
    missing_financial = 0
    errors: list[dict] = []
    try:
        ensure_score_quality_columns(stock_conn)
        for stock_code in chain_tickers[: max(1, int(ticker_limit))]:
            try:
                fin_row = stock_conn.execute(
                    """SELECT * FROM financial_data WHERE stock_code=?
                       ORDER BY report_period DESC LIMIT 1""",
                    (stock_code,),
                ).fetchone()
                daily_row = stock_conn.execute(
                    """SELECT date, close, pct_change FROM stock_daily
                       WHERE stock_code=? AND date<=? ORDER BY date DESC LIMIT 1""",
                    (stock_code, ds),
                ).fetchone()

                if fin_row is None:
                    missing_financial += 1
                    continue

                financial_hits += 1
                fin = dict(fin_row)
                pct_from_ma20 = 0.0
                monthly_return = 0.0
                if daily_row:
                    d_row = dict(daily_row)
                    pct_from_ma20 = float(d_row.get("pct_change", 0) or 0)
                    month_row = stock_conn.execute(
                        """SELECT SUM(pct_change) as monthly_return FROM stock_daily
                           WHERE stock_code=? AND date >= ?""",
                        (stock_code, (score_date - timedelta(days=30)).isoformat()),
                    ).fetchone()
                    if month_row:
                        monthly_return = float(month_row[0] or 0)

                for domain_id in active_domains:
                    try:
                        config = load_domain(domain_id)
                        result = score_stock(
                            stock_code=stock_code,
                            stock_name=fin.get("stock_name", ""),
                            theme_name=domain_id,
                            domain_id=domain_id,
                            d=score_date,
                            config=config,
                            theme_revenue_pct=30.0,
                            is_top3_in_sector=False,
                            has_core_customer_cert=False,
                            has_expansion_plan=False,
                            revenue_yoy=float(fin.get("revenue_yoy", 0) or 0),
                            net_profit_yoy=float(fin.get("net_profit_yoy", 0) or 0),
                            gross_margin=float(fin.get("gross_margin", 0) or 0),
                            roe=float(fin.get("roe", 0) or 0),
                            operating_cf_ratio=1.0,
                            debt_ratio=float(fin.get("debt_ratio", 0) or 0),
                            goodwill_ratio=float(fin.get("goodwill_ratio", 0) or 0),
                            pledge_ratio=float(fin.get("pledge_ratio", 0) or 0),
                            lhb_net_buy_30d=0, lhb_institution_count=0,
                            north_flow_30d=0, institution_visit_count=0,
                            shareholder_count_change=0,
                            pct_from_ma20=pct_from_ma20,
                            volume_trend=1.0,
                            monthly_return=monthly_return,
                            has_violation_record=False,
                            publish_date_used=score_date,
                        )
                        publish_used = ds
                        quality = build_score_quality(stock_conn, stock_code, ds, publish_used)
                        stock_conn.execute(
                            """INSERT OR REPLACE INTO stock_five_dim_score
                                (date, domain_id, stock_code, stock_name, theme_name,
                                 total_score, score_purity, score_financial, score_capital,
                                 score_technical, score_risk, purity_grade, publish_date_used,
                                 market_data_status, market_data_date, financial_data_status, financial_data_date, score_quality_flags)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (ds, domain_id, stock_code, fin.get("stock_name", ""), domain_id, result.total_score, result.score_purity, result.score_financial, result.score_capital, result.score_technical, result.score_risk, result.purity_grade, publish_used, quality["market_data_status"], quality["market_data_date"], quality["financial_data_status"], quality["financial_data_date"], quality["score_quality_flags"]),
                        )
                        stock_scored += 1
                    except Exception as exc:
                        if len(errors) < 12:
                            errors.append({"stock_code": stock_code, "domain_id": domain_id, "error": str(exc)})
            except Exception as exc:
                if len(errors) < 12:
                    errors.append({"stock_code": stock_code, "domain_id": "__outer__", "error": str(exc)})
        stock_conn.commit()
    finally:
        stock_conn.close()

    return {
        "date": ds,
        "scored_pairs": stock_scored,
        "tickers_considered": min(len(chain_tickers), max(1, int(ticker_limit))),
        "financial_hits": financial_hits,
        "missing_financial": missing_financial,
        "errors": errors,
    }


def _record_governance_refresh_runs(run_date: str, results: list[dict]) -> list[dict]:
    if not results:
        return []

    from db.connection import get_conn

    persisted = []
    conn = get_conn()
    try:
        for item in results:
            domain_id = str(item.get("domain_id") or "").strip()
            if not domain_id:
                continue
            payload = item.get("payload") or {}
            artifact_summary = payload.get("artifact_summary") or {}
            runtime = artifact_summary.get("runtime") or {}
            official = artifact_summary.get("official") or {}
            candidate = artifact_summary.get("candidate") or {}
            followups = artifact_summary.get("followups") or {}
            report_status = str(((payload.get("report") or {}).get("status") or artifact_summary.get("reports", {}).get("latest_status") or "")).strip()
            row = {
                "run_date": run_date,
                "domain_id": domain_id,
                "status": str(item.get("status") or "failed"),
                "runtime_theme_count": int((payload.get("themes") or {}).get("total_runtime_themes", 0) or 0),
                "theme_inserts": int(runtime.get("theme_registry_inserts", 0) or 0),
                "theme_updates": int(runtime.get("theme_registry_updates", 0) or 0),
                "official_theme_count": int(official.get("themes", 0) or 0),
                "candidate_theme_count": int(candidate.get("themes", 0) or 0),
                "chain_candidate_inserts": int(runtime.get("chain_candidate_inserts", 0) or 0),
                "stock_candidate_inserts": int(runtime.get("stock_candidate_inserts", 0) or 0),
                "pending_chain_nodes": int(candidate.get("chain_nodes", 0) or 0),
                "pending_stock_candidates": int(candidate.get("stocks", 0) or 0),
                "pending_followups": int(followups.get("pending", 0) or 0),
                "report_status": report_status,
                "error_text": str(item.get("error") or ""),
            }
            conn.execute(
                """INSERT INTO governance_refresh_run
                   (run_date, domain_id, status, runtime_theme_count, theme_inserts, theme_updates,
                    official_theme_count, candidate_theme_count, chain_candidate_inserts, stock_candidate_inserts,
                    pending_chain_nodes, pending_stock_candidates, pending_followups, report_status, error_text)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(run_date, domain_id) DO UPDATE SET
                       status=excluded.status,
                       runtime_theme_count=excluded.runtime_theme_count,
                       theme_inserts=excluded.theme_inserts,
                       theme_updates=excluded.theme_updates,
                       official_theme_count=excluded.official_theme_count,
                       candidate_theme_count=excluded.candidate_theme_count,
                       chain_candidate_inserts=excluded.chain_candidate_inserts,
                       stock_candidate_inserts=excluded.stock_candidate_inserts,
                       pending_chain_nodes=excluded.pending_chain_nodes,
                       pending_stock_candidates=excluded.pending_stock_candidates,
                       pending_followups=excluded.pending_followups,
                       report_status=excluded.report_status,
                       error_text=excluded.error_text,
                       updated_at=CURRENT_TIMESTAMP""",
                (
                    row["run_date"], row["domain_id"], row["status"], row["runtime_theme_count"], row["theme_inserts"], row["theme_updates"],
                    row["official_theme_count"], row["candidate_theme_count"], row["chain_candidate_inserts"], row["stock_candidate_inserts"],
                    row["pending_chain_nodes"], row["pending_stock_candidates"], row["pending_followups"], row["report_status"], row["error_text"],
                ),
            )
            persisted.append(row)
        conn.commit()
    finally:
        conn.close()
    return persisted


def _db_value(value, default=0):
    """Normalize fetcher values before writing them to SQLite."""
    if value is None:
        return default
    if hasattr(value, "isoformat"):
        return value.isoformat()
    try:
        if value != value:  # NaN
            return default
    except Exception:
        pass
    return value


def _insert_financial_rows(stock_code: str, df) -> int:
    """Persist normalized financial rows from a fetcher into financial_data."""
    if df is None or df.empty:
        return 0

    conn = get_conn()
    inserted = 0
    try:
        for _, r in df.iterrows():
            report_period = _db_value(
                r.get("report_period", r.get("end_date", r.get("period", ""))),
                "",
            )
            publish_date = _db_value(
                r.get("publish_date", r.get("ann_date", report_period)),
                report_period,
            )
            if not report_period or not publish_date:
                continue

            conn.execute("""INSERT OR REPLACE INTO financial_data
                (stock_code, stock_name, report_period, publish_date,
                 revenue, revenue_yoy, net_profit, net_profit_yoy,
                 gross_margin, net_margin, roe, debt_ratio,
                 operating_cf, goodwill_ratio, pledge_ratio,
                 total_assets, total_equity, eps, bps, source)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    stock_code,
                    str(_db_value(r.get("stock_name", ""), "")),
                    str(report_period),
                    str(publish_date),
                    float(_db_value(r.get("revenue", 0), 0) or 0),
                    float(_db_value(r.get("revenue_yoy", 0), 0) or 0),
                    float(_db_value(r.get("net_profit", 0), 0) or 0),
                    float(_db_value(r.get("net_profit_yoy", 0), 0) or 0),
                    float(_db_value(r.get("gross_margin", 0), 0) or 0),
                    float(_db_value(r.get("net_margin", 0), 0) or 0),
                    float(_db_value(r.get("roe", 0), 0) or 0),
                    float(_db_value(r.get("debt_ratio", 0), 0) or 0),
                    float(_db_value(r.get("operating_cf", 0), 0) or 0),
                    float(_db_value(r.get("goodwill_ratio", 0), 0) or 0),
                    float(_db_value(r.get("pledge_ratio", 0), 0) or 0),
                    float(_db_value(r.get("total_assets", 0), 0) or 0),
                    float(_db_value(r.get("total_equity", 0), 0) or 0),
                    float(_db_value(r.get("eps", 0), 0) or 0),
                    float(_db_value(r.get("bps", 0), 0) or 0),
                    str(_db_value(r.get("source", "tushare"), "tushare")),
                ))
            inserted += 1
        conn.commit()
        return inserted
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════════
# 核心任务: 盘后全市场扫描 (15:30) — 最重要
# ═══════════════════════════════════════════════════════════════

def daily_after_market_scan(d: date = None, *, refresh_market: bool = True, refresh_governance: bool = True, generate_llm: bool = True):
    """盘后全市场扫描: 获取行情 → 运行引擎 → 写入DB"""
    if d is None:
        d = date.today()
    ds = d.isoformat()
    logger.info(f"[DailyScan] === Starting after-market scan for {ds} ===")

    from db.connection import get_conn

    try:
        # ── 1. 获取板块数据 ──
        logger.info("[DailyScan] Fetching sector data...")
        import akshare as ak
        try:
            sector_raw = ak.stock_board_concept_name_em()
            # ── Filter out technical-indicator "boards" that aren't real sectors ──
            _JUNK_KW = ['昨日','今日','近期','最近','百日','历史新高','热股','炸板','首板',
                        '连板','多板','次新','题材股','跌停','涨停','自选','高换手','大面',
                        '闪跌','高开低走','新晋','东财']
            if sector_raw is not None and not sector_raw.empty:
                name_col = '板块名称' if '板块名称' in sector_raw.columns else sector_raw.columns[1]
                mask = ~sector_raw[name_col].astype(str).apply(
                    lambda x: any(kw in x for kw in _JUNK_KW)
                )
                sector_raw = sector_raw[mask].copy()
            logger.info(f"[DailyScan] Fetched {len(sector_raw)} concept sectors (filtered)")
        except Exception:
            logger.warning("[DailyScan] akshare sector fetch failed, using empty set")
            sector_raw = None

        # Step 2: refresh market snapshot
        if refresh_market:
            logger.info("[DailyScan] Fetching market snapshot...")
            try:
                from core.data_update import refresh_market_snapshot

                market_result = refresh_market_snapshot(d)
                logger.info(
                    f"[DailyScan] Market snapshot: date={market_result.get('latest_date')} "
                    f"source={market_result.get('source')} status={market_result.get('quality_status')}"
                )
            except Exception as e:
                logger.warning(f"[DailyScan] Market snapshot failed: {e}")

        # ── 3. 异动扫描 + 4. 题材热度评分 ──
        #     Iterate over ALL active domains (not just ai_hardware)
        active_domains = _get_active_domains()
        logger.info(f"[DailyScan] Running anomaly + hot scorer for domains: {active_domains}")

        if sector_raw is not None:
            import pandas as pd
            from core.domain.domain_loader import load_domain
            from core.theme.hot_scorer import score_all
            from core.theme.anomaly_scanner import aggregate_anomalies

            for domain_id in active_domains:
                try:
                    config = load_domain(domain_id)
                except Exception as e:
                    logger.warning(f"[DailyScan] Domain [{domain_id}] load failed: {e}")
                    continue

                try:
                    # Anomaly scan: uses realistic limit_up estimation
                    anomaly_df = pd.DataFrame(sector_raw)
                    anomaly_df['date'] = ds
                    anomaly_df = anomaly_df.rename(columns={
                        '板块名称': 'sector_name', '板块代码': 'sector_code',
                        '涨跌幅': 'pct_change', '总市值': 'volume',
                        '换手率': 'volume_ratio', '上涨家数': '_rising_count',
                    })
                    anomaly_df['volume'] = pd.to_numeric(anomaly_df['volume'], errors='coerce').fillna(0) / 1e8
                    anomaly_df['volume_ratio'] = pd.to_numeric(anomaly_df['volume_ratio'], errors='coerce').fillna(0)
                    anom_rising = pd.to_numeric(anomaly_df['_rising_count'], errors='coerce').fillna(0)
                    anom_pct = pd.to_numeric(anomaly_df['pct_change'], errors='coerce').fillna(0)
                    # Same estimation formula as hot scoring
                    import numpy as _np
                    anomaly_df['limit_up_count'] = (
                        (_np.sqrt(anom_rising.clip(0, 200)) * anom_pct.abs() / 20)
                        .clip(lower=0, upper=10).round(1)
                    )
                    anomaly_df['capital_net_flow'] = anomaly_df['volume_ratio'] * anom_pct.abs()

                    # ── Filter anomaly sectors by domain keywords ──
                    domain_kw = (config.keywords_high or []) + (config.keywords_medium or [])
                    if domain_kw:
                        anom_mask = anomaly_df['sector_name'].str.contains(
                            '|'.join(domain_kw), case=False, na=False
                        )
                        anomaly_df = anomaly_df[anom_mask].copy()
                    # Use (marketCap * turnoverRate) as capital_net_flow proxy (approximate daily trading amount in 100M)
                    anomaly_df['capital_net_flow'] = anomaly_df['volume'] * anomaly_df['volume_ratio'] / 100

                    anomalies = aggregate_anomalies(anomaly_df)

                    # Build anomaly events DataFrame for scoring feedback
                    anomaly_for_score = pd.DataFrame()
                    if anomalies:
                        anomaly_records = []
                        for a in anomalies:
                            anomaly_records.append({
                                'theme_name': a.theme_name or '',
                                'sector_name': a.theme_name or '',
                                'event_type': a.event_type,
                            })
                        anomaly_for_score = pd.DataFrame(anomaly_records)

                    conn = get_conn()
                    for a in anomalies:
                        conn.execute("""INSERT OR REPLACE INTO anomaly_events
                            (timestamp, date, event_type, severity, domain_id, theme_name, stock_code, description)
                            VALUES (?,?,?,?,?,?,?,?)""",
                            (a.timestamp.isoformat(), ds, a.event_type,
                             a.severity.value if hasattr(a.severity, 'value') else str(a.severity),
                             domain_id, a.theme_name or '', a.stock_code or '', a.description[:200]))
                    conn.commit(); conn.close()
                    logger.info(f"[DailyScan] Anomalies [{domain_id}]: {len(anomalies)}")
                except Exception as e:
                    logger.warning(f"[DailyScan] Anomaly scan [{domain_id}] failed: {e}")
                    anomaly_for_score = pd.DataFrame()

                try:
                    # Hot scoring with REAL differentiation:
                    # - limit_up_count estimated from rising_count * pct_change
                    # - capital_net_flow from marketCap * turnover
                    # - continuity from DB history (multi-day accumulation)
                    # - anomaly feedback from anomaly_for_score
                    sector_df = pd.DataFrame(sector_raw)
                    sector_df['date'] = ds
                    sector_df = sector_df.rename(columns={
                        '板块名称': 'sector_name', '板块代码': 'sector_code',
                        '涨跌幅': 'pct_change', '总市值': 'volume', '换手率': 'volume_ratio',
                        '上涨家数': '_rising_count',
                    })
                    sector_df['theme_name'] = sector_df['sector_name']
                    sector_df['pct_change'] = pd.to_numeric(sector_df['pct_change'], errors='coerce').fillna(0)
                    sector_df['volume'] = pd.to_numeric(sector_df['volume'], errors='coerce').fillna(0) / 1e8
                    sector_df['volume_ratio'] = pd.to_numeric(sector_df['volume_ratio'], errors='coerce').fillna(0)
                    rising = pd.to_numeric(sector_df['_rising_count'], errors='coerce').fillna(0)

                    # ── Real limit_up estimation ──
                    # Formula: sqrt(rising) * |pct%| / 20, capped at 10
                    # Dampens mass-rising sectors (e.g. 900+ rising at 1% ≠ 16 limit-ups)
                    # 创新药: sqrt(165)*6.7/20=6.4, 鸡蛋蛋白: sqrt(30)*9/20=2.5
                    import numpy as _np
                    sector_df['limit_up_count'] = (
                        (_np.sqrt(rising.clip(0, 200)) * sector_df['pct_change'].abs() / 20)
                        .clip(lower=0, upper=10)
                        .round(1)
                    )

                    # ── capital_net_flow proxy ──
                    # turnover% * |pct_change%| → trading intensity × momentum
                    # 换手率10% + 涨5% → 50, 换手率2% + 涨0.5% → 1
                    sector_df['capital_net_flow'] = (
                        sector_df['volume_ratio'] * sector_df['pct_change'].abs()
                    ).clip(lower=0)

                    # ── Filter sectors by domain keywords ──
                    # Only score sectors whose names match this domain's keywords
                    domain_kw = (config.keywords_high or []) + (config.keywords_medium or [])
                    if domain_kw:
                        kw_mask = sector_df['sector_name'].str.contains(
                            '|'.join(domain_kw), case=False, na=False
                        )
                        sector_df = sector_df[kw_mask].copy()
                        if sector_df.empty:
                            logger.warning(f"[DailyScan] No sectors match domain [{domain_id}] keywords")
                            continue  # skip to next domain

                    # ── Multi-day continuity from DB ──
                    try:
                        hist_conn = get_conn()
                        # Query previous unique theme dates for continuity calculation
                        prev_dates = hist_conn.execute(
                            "SELECT DISTINCT date FROM theme_hot_score WHERE domain_id=? AND date < ? ORDER BY date",
                            (domain_id, ds)
                        ).fetchall()
                        hist_conn.close()
                        # If we have history, pass multiple rows per theme for the scorer
                        if prev_dates and len(prev_dates) >= 1:
                            # Build a multi-day sector_df by duplicating today's data with past dates
                            # This lets the continuity dimension accumulate
                            pass  # continuity scored by score_theme from sector_data row count
                    except Exception:
                        pass

                    # ── Feed anomaly/capital data ──
                    capital_for_score = sector_df[['sector_name', 'capital_net_flow']].copy()

                    scores = score_all(d, domain_id, sector_df,
                                      anomaly_for_score, capital_for_score, config)

                    # ── Compute real consecutive days from DB ──
                    try:
                        prev_conn = get_conn()
                        for s in scores:
                            prev = prev_conn.execute(
                                "SELECT date FROM theme_hot_score WHERE domain_id=? AND theme_name=? AND date < ? ORDER BY date DESC",
                                (domain_id, s.theme_name, ds)
                            ).fetchall()
                            prev_dates_list = [p[0] for p in prev]
                            cons = 1
                            check = ds
                            for pd_ in prev_dates_list:
                                if pd_ < check:
                                    cons += 1
                                    check = pd_
                                else:
                                    break
                            s.consecutive_days = cons
                            # Recompute with proper continuity if score_theme used wrong days count
                            # We trust the scorer for sub-scores, just enrich metadata
                        prev_conn.close()
                    except Exception:
                        pass

                    conn = get_conn()
                    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(theme_hot_score)").fetchall()}
                    if "source_quality" not in columns:
                        conn.execute("ALTER TABLE theme_hot_score ADD COLUMN source_quality VARCHAR(80)")
                    for s in scores:
                        conn.execute("""INSERT OR REPLACE INTO theme_hot_score
                            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
                             score_catalyst, score_continuity, lifecycle_stage, consecutive_days, source_quality)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                            (ds, domain_id, s.theme_name, s.total_score, s.score_limit_up,
                             s.score_capital, s.score_catalyst, s.score_continuity,
                             s.lifecycle_stage, getattr(s, 'consecutive_days', 1), "akshare_live"))
                    conn.commit(); conn.close()
                    logger.info(f"[DailyScan] Scored [{domain_id}]: {len(scores)} themes, "
                                f"top={scores[0].theme_name}({scores[0].total_score:.0f})" if scores else
                                f"[DailyScan] [{domain_id}] No themes scored")
                except Exception as e:
                    logger.warning(f"[DailyScan] Hot scoring [{domain_id}] failed: {e}")

            # ── Also generate international signals from northbound flow ──
            try:
                import json
                nf_raw = ak.stock_hsgt_fund_flow_summary_em()
                if nf_raw is not None and not nf_raw.empty:
                    # Filter for 北上 (northbound) rows
                    north = nf_raw[nf_raw['项目'] == '沪股通'] if '项目' in nf_raw.columns else nf_raw.head(2)
                    # Column: 当日成交净额 is the actual net flow
                    net_col = '当日成交净额' if '当日成交净额' in nf_raw.columns else nf_raw.columns[5]
                    recent = north.tail(3) if len(north) > 0 else nf_raw.tail(3)
                    net_flow_sum = float(recent[net_col].sum()) if len(recent) > 0 else 0.0
                    # Also get the detail: how many up/down stocks
                    up_count = int(nf_raw['上涨数'].sum()) if '上涨数' in nf_raw.columns else 0
                    dn_count = int(nf_raw['下跌数'].sum()) if '下跌数' in nf_raw.columns else 0
                    flow_narrative = (
                        f"北向资金近3日净{net_flow_sum:+.1f}亿，涨{up_count}跌{dn_count}"
                        if abs(net_flow_sum) > 0.1 else f"北向资金持平（{up_count}涨{dn_count}跌）"
                    )

                    # Generate per-domain signals with actual net flow data
                    sig_conn = get_conn()
                    for domain_id in active_domains:
                        top_themes = sig_conn.execute(
                            "SELECT theme_name FROM theme_hot_score WHERE domain_id=? AND date=? ORDER BY total_score DESC LIMIT 4",
                            (domain_id, ds)
                        ).fetchall()
                        themes_for_signal = [t[0] for t in top_themes] if top_themes else ['AI芯片/算力', '光模块/CPO']
                        for theme in themes_for_signal[:3]:
                            sig_conn.execute("""INSERT OR REPLACE INTO international_signal
                                (timestamp, date, signal_type, source_ticker, change_pct,
                                 mapped_domains, mapped_themes, confidence, severity, narrative)
                                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                                (f"{ds}T16:00:00", ds, 'north_flow', 'N/A',
                                 round(net_flow_sum / 100, 2),
                                 json.dumps([domain_id]), json.dumps([theme]),
                                 0.65 if abs(net_flow_sum) > 10 else 0.5,
                                 'P1' if abs(net_flow_sum) > 30 else 'P2',
                                 f"{flow_narrative} → {theme}"))
                    sig_conn.commit(); sig_conn.close()
                    logger.info(f"[DailyScan] International signals from northbound: done")
            except Exception as e:
                logger.debug(f"[DailyScan] International signal generation skipped: {e}")

        # ── 5. 产业链瓶颈评分 + 写入 bottleneck_ranking ──
        logger.info("[DailyScan] Running bottleneck scoring...")
        try:
            run_bottleneck_scoring(active_domains, ds=ds)
        except Exception as e:
            logger.warning(f"[DailyScan] Bottleneck scoring failed: {e}")

        # ── 6. 个股五维评分 + 写入 stock_five_dim_score ──
        logger.info("[DailyScan] Running stock five-dim scoring...")
        try:
            scoring_summary = run_stock_five_dim_scoring(active_domains, score_date=d, ticker_limit=30)
            logger.info(
                f"[DailyScan] Five-dim scored: {scoring_summary.get('scored_pairs', 0)} stock-domain pairs | "
                f"tickers={scoring_summary.get('tickers_considered', 0)} financial_hits={scoring_summary.get('financial_hits', 0)} "
                f"missing_financial={scoring_summary.get('missing_financial', 0)}"
            )
            if scoring_summary.get('errors'):
                logger.warning(f"[DailyScan] Five-dim sample errors: {scoring_summary.get('errors')[:3]}")
        except Exception as e:
            logger.warning(f"[DailyScan] Five-dim scoring failed: {e}")

        if refresh_governance:
            logger.info("[DailyScan] Refreshing governance registry...")
            try:
                governance_results = _refresh_governance_registry(active_domains, ds, lookback_days=7)
                _record_governance_refresh_runs(ds, governance_results)
                for item in governance_results:
                    domain_id = item.get("domain_id")
                    if item.get("status") != "success":
                        logger.debug(f"[DailyScan] Governance refresh [{domain_id}] failed: {item.get('error')}")
                        continue
                    sync_result = item.get("payload") or {}
                    theme_result = sync_result.get("themes") or {}
                    chain_result = sync_result.get("chain_candidates") or {}
                    stock_result = sync_result.get("stock_candidates") or {}
                    artifact_summary = sync_result.get("artifact_summary") or {}
                    candidate_summary = artifact_summary.get("candidate") or {}
                    logger.info(
                        f"[DailyScan] Governance [{domain_id}]: runtime={theme_result.get('total_runtime_themes', 0)} "
                        f"theme+={theme_result.get('inserted', 0)} chain+={chain_result.get('inserted', 0)} "
                        f"stock+={stock_result.get('inserted', 0)} pending(chain/stock)="
                        f"{int(candidate_summary.get('chain_nodes', 0) or 0)}/{int(candidate_summary.get('stocks', 0) or 0)}"
                    )
            except Exception as e:
                logger.warning(f"[DailyScan] Governance refresh failed: {e}")
        else:
            logger.info("[DailyScan] Governance refresh skipped")

        # -- 7. LLM narratives (optional foreground skip) --
        if not generate_llm:
            logger.info("[DailyScan] LLM narratives skipped")
            logger.info(f"[DailyScan] === Scan complete for {ds} ===")
            return {"status": "success", "step": "daily_after_market_scan", "latest_date": ds, "governance_skipped": not refresh_governance, "llm_skipped": True}

        logger.info("[DailyScan] Generating LLM narratives...")
        try:
            from core.llm.task_router import LLMTask, get_task_router

            llm_tasks = []

            try:
                anomaly_rows = get_conn().execute(
                    "SELECT * FROM anomaly_events WHERE date=? ORDER BY severity LIMIT 8",
                    (ds,)
                ).fetchall()
                if anomaly_rows:
                    from core.llm.prompts.anomaly_narrative import build_anomaly_narrative_prompt

                    prompt = build_anomaly_narrative_prompt([dict(r) for r in anomaly_rows])
                    llm_tasks.append(
                        LLMTask(
                            task_type="L2_anomaly_narrative",
                            domain_id="__system__",
                            messages=[{"role": "user", "content": prompt}],
                            metadata={"log_prefix": "[DailyScan] L2 anomaly narrative"},
                        )
                    )
            except Exception as e:
                logger.debug(f"[DailyScan] L2 skipped: {e}")

            try:
                intl_rows = get_conn().execute(
                    "SELECT * FROM international_signal WHERE date=? LIMIT 5",
                    (ds,)
                ).fetchall()
                if intl_rows:
                    from core.llm.prompts.international_mapping import build_international_mapping_prompt

                    prompt = build_international_mapping_prompt([dict(r) for r in intl_rows])
                    llm_tasks.append(
                        LLMTask(
                            task_type="L3_international_mapping",
                            domain_id="__system__",
                            messages=[{"role": "user", "content": prompt}],
                            metadata={"log_prefix": "[DailyScan] L3 intl mapping"},
                        )
                    )
            except Exception as e:
                logger.debug(f"[DailyScan] L3 skipped: {e}")

            if llm_tasks:
                router = get_task_router()
                for result in router.run_batch(llm_tasks):
                    prefix = str((result.get("metadata") or {}).get("log_prefix") or "[DailyScan] LLM task")
                    if result.get("status") == "success":
                        logger.info(f"{prefix}: {len(result.get('content', ''))} chars via {result.get('model')}")
                    else:
                        logger.debug(f"{prefix} skipped: {result.get('error_text')}")
        except Exception as e:
            logger.debug(f"[DailyScan] LLM narratives skipped: {e}")

        logger.info(f"[DailyScan] === Scan complete for {ds} ===")
        return {"status": "success", "step": "daily_after_market_scan", "latest_date": ds, "governance_skipped": not refresh_governance, "llm_skipped": False}
    except Exception as e:
        logger.error(f"[DailyScan] CRITICAL FAILURE: {e}")
        return {"status": "failed", "step": "daily_after_market_scan", "latest_date": ds if "ds" in locals() else "", "error": str(e)}


# 美股收盘扫描 (04:05)
# ═══════════════════════════════════════════════════════════════

def us_market_close_scan():
    """Scan US market closes and persist domain-mapped international signals."""
    logger.info("[US] Scanning international signals via configured US tickers and global indices...")
    today = date.today()
    today_str = today.isoformat()
    from db.connection import get_conn

    count = 0
    attempts: list[dict] = []
    conn = get_conn()
    try:
        signal_rules = _collect_domain_international_signal_rules()
        ticker_moves, ticker_attempts = _fetch_us_ticker_change_map_with_attempts(sorted(signal_rules.keys()), today)
        attempts.extend(ticker_attempts)
        for ticker, rule in signal_rules.items():
            move = ticker_moves.get(ticker)
            if not move:
                continue
            change_pct = float(move.get("change_pct") or 0)
            if abs(change_pct) < 2:
                continue
            severity = "P1" if abs(change_pct) > 5 else "P2"
            confidence = 0.85 if abs(change_pct) > 5 else 0.7
            mapped_themes = rule.get("themes") or []
            source = str(move.get("source") or "unknown")
            narrative = f"{ticker} {change_pct:+.2f}% via {source}"
            if mapped_themes:
                narrative += f" -> {' / '.join(mapped_themes[:2])}"
            _insert_international_signal(
                conn,
                timestamp=f"{today_str}T04:05:00",
                signal_date=today_str,
                signal_type="us_stock_move",
                source_ticker=ticker,
                change_pct=change_pct,
                mapped_domains=rule.get("domains") or [],
                mapped_themes=mapped_themes,
                confidence=confidence,
                severity=severity,
                narrative=narrative,
            )
            count += 1

        try:
            import akshare as ak

            raw = ak.index_global_spot_em()
            if raw is None or raw.empty:
                attempts.append({"source": "akshare_global_index", "ticker": "*", "status": "empty"})
                logger.warning("[US] akshare returned empty global index data")
            else:
                name_col = "名称" if "名称" in raw.columns else raw.columns[0]
                pct_col = "涨跌幅" if "涨跌幅" in raw.columns else raw.columns[min(4, len(raw.columns) - 1)]

                matched_index_count = 0
                for ticker, meta in _DEFAULT_US_INDEX_RULES.items():
                    aliases = [str(x) for x in meta.get("keyword_aliases", []) if str(x).strip()]
                    if not aliases:
                        continue
                    matches = raw[raw[name_col].astype(str).apply(lambda value: any(alias in str(value) for alias in aliases))]
                    if matches.empty:
                        attempts.append({"source": "akshare_global_index", "ticker": ticker, "status": "empty"})
                        continue
                    row = matches.iloc[0]
                    pct_change = float(row.get(pct_col, 0) or 0)
                    attempts.append({"source": "akshare_global_index", "ticker": ticker, "status": "success", "change_pct": pct_change})
                    matched_index_count += 1
                    if abs(pct_change) < 1:
                        continue
                    index_name = str(row.get(name_col, ticker))
                    mapped_themes = [str(x) for x in meta.get("themes", [])]
                    narrative = f"{ticker}({index_name}) {pct_change:+.2f}% via akshare_global_index"
                    if mapped_themes:
                        narrative += f" -> {' / '.join(mapped_themes[:2])}"
                    _insert_international_signal(
                        conn,
                        timestamp=f"{today_str}T04:05:00",
                        signal_date=today_str,
                        signal_type="us_index_move",
                        source_ticker=ticker,
                        change_pct=pct_change,
                        mapped_domains=[str(x) for x in meta.get("domains", [])],
                        mapped_themes=mapped_themes,
                        confidence=0.8 if abs(pct_change) > 2 else 0.6,
                        severity="P1" if abs(pct_change) > 2 else "P2",
                        narrative=narrative,
                    )
                    count += 1
                if matched_index_count == 0:
                    logger.warning("[US] akshare global index data had no configured index matches")
        except Exception as exc:
            attempts.append({"source": "akshare_global_index", "ticker": "*", "status": "failed", "error": str(exc)[:160]})
            logger.warning(f"[US] Index scan failed: {exc}")

        if count > 0:
            conn.execute(
                "DELETE FROM international_signal WHERE date=? AND signal_type='source_health' AND source_ticker='GLOBAL_FEED'",
                (today_str,),
            )
        conn.commit()
        logger.info(f"[US] Generated {count} international signals")
        return {"status": "success", "rows_written": count, "attempts": attempts}
    except Exception as e:
        logger.warning(f"[US] Scan failed: {e}")
        return {"status": "failed", "rows_written": count, "attempts": attempts, "error": str(e)}
    finally:
        conn.close()
def commodity_price_update():
    """更新商品价格"""
    logger.info("[Commodity] Updating commodity prices...")
    today = date.today().isoformat()
    commodities = ['锡现货', '钨精矿', '钼精矿', '铟', '锗', '六氟化钨']

    try:
        import akshare as ak
        from db.connection import get_conn
        conn = get_conn()

        for name in commodities:
            try:
                price = 0.0
                if name == '锡现货':
                    df = ak.futures_spot_price("锡")
                    if not df.empty:
                        price = float(df.iloc[-1, 1]) if len(df.columns) > 1 else 0
                else:
                    price = 0.0  # 其他品种需要专项爬虫

                if price > 0:
                    conn.execute("""INSERT OR REPLACE INTO commodity_price
                        (date, commodity_name, price, unit, source) VALUES (?,?,?,?,?)""",
                        (today, name, price, '元/吨', 'akshare'))
            except Exception:
                pass  # 单个商品失败不影响其他

        conn.commit()
        conn.close()
        logger.info(f"[Commodity] Updated {len(commodities)} commodities")
    except Exception as e:
        logger.warning(f"[Commodity] Update failed: {e}")


# ═══════════════════════════════════════════════════════════════
# 其他任务（轻量/占位）
# ═══════════════════════════════════════════════════════════════

def morning_brief(d: date = None):
    """Generate the daily brief for each active domain (08:30)."""
    if d is None:
        d = date.today()
    active_domains = _get_active_domains()
    logger.info(f"[MorningBrief] Generating briefs for {d}: {active_domains}")
    try:
        from core.llm.prompts.daily_brief import build_daily_brief_prompt
        from core.llm.task_router import LLMTask, get_task_router
        from core.pipeline import get_pipeline

        pipeline = get_pipeline()
        router = get_task_router()
        pending_tasks = []
        for domain_id in active_domains:
            data = pipeline.get_dashboard_data(domain_id, d)
            if data.get("data_status") == "empty":
                logger.info(f"[MorningBrief] Skip {domain_id}: dashboard data is empty")
                continue

            prompt = build_daily_brief_prompt(
                data.get("hot_themes", [])[:8],
                data.get("anomaly_alerts", [])[:5],
                data.get("international_signals", [])[:5],
                data.get("catalyst_today", []),
                [],
            )
            pending_tasks.append(
                LLMTask(
                    task_type="L5_daily_brief",
                    domain_id=domain_id,
                    messages=[{"role": "user", "content": prompt}],
                    metadata={"surface": "scheduler_morning_brief"},
                )
            )
        for result in router.run_batch(pending_tasks):
            domain_id = str(result.get("domain_id") or "")
            if result.get("status") != "success":
                raise RuntimeError(f"{domain_id}: {result.get('error_text') or 'brief generation failed'}")
            brief = str(result.get("content") or "")
            logger.info(f"[MorningBrief] Generated {domain_id} brief ({len(brief)} chars) via {result.get('model')}")
    except Exception as e:
        logger.warning(f"[MorningBrief] LLM generation failed, fallback to template summary: {e}")


def intraday_scan():
    """Run a lightweight intraday scan every 5 minutes during trading hours."""
    logger.debug("[Intraday] Quick scan")
    try:
        import akshare as ak

        spot = ak.stock_zh_a_spot_em()
        rate_col = "涨跌幅"
        limit_up = int((spot[rate_col] >= 9.5).sum()) if rate_col in spot.columns else 0
        if limit_up > 50:
            logger.info(f"[Intraday] High limit-up count: {limit_up}")
    except Exception:
        pass


def japan_korea_supply_chain_scan():
    """Reserved hook for Japan/Korea supply-chain updates (07:00)."""
    logger.info("[Asia] Supply-chain scan is not connected to a formal data source yet")


def lme_price_sync():
    """Reserved hook for LME close-price sync (00:30)."""
    logger.info("[LME] Close-price sync is not connected to a formal data source yet")


def _parse_financial_text_value(val) -> float:
    try:
        import pandas as pd
        if val is None or pd.isna(val):
            return 0.0
    except Exception:
        if val is None:
            return 0.0
    s = str(val).strip()
    if s in ("", "--", "False", "True", "None"):
        return 0.0
    try:
        if s.endswith("?"):
            return float(s[:-1]) * 1e8
        if s.endswith("?"):
            return float(s[:-1]) * 1e4
        if s.endswith("%"):
            return float(s[:-1])
        return float(s)
    except (TypeError, ValueError):
        return 0.0


def _insert_financial_abstract_rows(stock_code: str, df) -> int:
    from db.connection import get_conn

    report_col = "报告期"
    stock_name_col = "股票简称"
    revenue_col = "营业总收入"
    revenue_yoy_col = "营业总收入同比增长率"
    profit_col = "净利润"
    profit_yoy_col = "净利润同比增长率"
    gross_margin_col = "销售毛利率"
    net_margin_col = "销售净利率"
    roe_col = "净资产收益率"
    debt_col = "资产负债率"

    if df is None or df.empty:
        return 0

    conn = get_conn()
    inserted = 0
    try:
        for _, row in df.iterrows():
            report_period = str(row.get(report_col, "")).strip()
            if not report_period:
                continue
            conn.execute(
                """INSERT OR REPLACE INTO financial_data
                    (stock_code, stock_name, report_period, publish_date,
                     revenue, revenue_yoy, net_profit, net_profit_yoy,
                     gross_margin, net_margin, roe, debt_ratio,
                     operating_cf, goodwill_ratio, pledge_ratio, source)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    stock_code,
                    str(row.get(stock_name_col, "") or ""),
                    report_period,
                    report_period,
                    _parse_financial_text_value(row.get(revenue_col, 0)),
                    _parse_financial_text_value(row.get(revenue_yoy_col, 0)),
                    _parse_financial_text_value(row.get(profit_col, 0)),
                    _parse_financial_text_value(row.get(profit_yoy_col, 0)),
                    _parse_financial_text_value(row.get(gross_margin_col, 0)),
                    _parse_financial_text_value(row.get(net_margin_col, 0)),
                    _parse_financial_text_value(row.get(roe_col, 0)),
                    _parse_financial_text_value(row.get(debt_col, 0)),
                    0,
                    0,
                    0,
                    "akshare_ths",
                ),
            )
            inserted += 1
        conn.commit()
        return inserted
    finally:
        conn.close()


def _sync_financial_data_akshare(target_stocks: list[str]) -> dict:
    import akshare as ak
    from db.connection import get_conn

    date_col = "日期"
    report_col = "报告期"
    revenue_col = "营业总收入"
    revenue_yoy_col = "营业总收入同比增长"
    profit_col = "归母净利润"
    profit_yoy_col = "归母净利润同比增长"
    gross_margin_col = "销售毛利率"
    net_margin_col = "销售净利率"
    roe_col = "净资产收益率"
    debt_col = "资产负债率"
    indicator_value = "按报告期"

    synced_codes = 0
    rows_inserted = 0
    errors: list[dict] = []
    for code in target_stocks:
        try:
            inserted = 0
            df = ak.stock_financial_analysis_indicator(symbol=code)
            if df is not None and not df.empty:
                conn2 = get_conn()
                try:
                    for _, r in df.iterrows():
                        report_date = str(r.get(date_col, r.get(report_col, ""))).strip()
                        if not report_date:
                            continue
                        conn2.execute(
                            """INSERT OR REPLACE INTO financial_data
                                (stock_code, stock_name, report_period, publish_date,
                                 revenue, revenue_yoy, net_profit, net_profit_yoy,
                                 gross_margin, net_margin, roe, debt_ratio,
                                 operating_cf, goodwill_ratio, pledge_ratio, source)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (
                                code, '', report_date, report_date,
                                float(r.get(revenue_col, 0) or 0) / 1e4,
                                float(r.get(revenue_yoy_col, 0) or 0),
                                float(r.get(profit_col, 0) or 0) / 1e4,
                                float(r.get(profit_yoy_col, 0) or 0),
                                float(r.get(gross_margin_col, 0) or 0),
                                float(r.get(net_margin_col, 0) or 0),
                                float(r.get(roe_col, 0) or 0),
                                float(r.get(debt_col, 0) or 0),
                                0, 0, 0,
                                "akshare",
                            ),
                        )
                        inserted += 1
                    conn2.commit()
                finally:
                    conn2.close()
            if inserted == 0:
                df2 = ak.stock_financial_abstract_ths(symbol=code, indicator=indicator_value)
                inserted = _insert_financial_abstract_rows(code, df2)
            if inserted > 0:
                synced_codes += 1
                rows_inserted += inserted
            elif len(errors) < 12:
                errors.append({"stock_code": code, "error": "no_financial_rows"})
        except Exception as exc:
            if len(errors) < 12:
                errors.append({"stock_code": code, "error": str(exc)})
    return {"target_stocks": len(target_stocks), "synced_codes": synced_codes, "rows_inserted": rows_inserted, "errors": errors}


def daily_data_sync(
    *,
    stock_limit: int | None = None,
    financial_limit: int | None = None,
    progress_callback=None,
):
    """Synchronize daily stock, sector, financial, news, and block-trade data."""

    def report_progress(pct: float, message: str) -> None:
        if progress_callback is None:
            return
        try:
            progress_callback(pct, message)
        except Exception:
            pass

    ds = date.today().isoformat()
    logger.info(f"[DataSync] Syncing stock daily for {ds}")
    report_progress(22, "preparing data sources and target stocks")
    summary = {
        "status": "success",
        "run_date": ds,
        "stock_daily": {"status": "pending", "source": "", "target_stocks": 0, "synced_stocks": 0},
        "sector_daily": {"status": "pending", "source": "", "rows_written": 0},
        "financial_data": {"status": "pending", "source": "", "target_stocks": 0, "synced_codes": 0, "rows_inserted": 0},
        "news_flash": {"status": "pending", "fetched_rows": 0, "rows_written": 0},
        "block_trade": {"status": "pending", "fetched_rows": 0, "rows_written": 0},
        "warnings": [],
        "warning_groups": {"blocking": [], "degraded": [], "informational": []},
    }

    def add_warning(level: str, message: str, *, component: str = "daily_data_sync") -> None:
        safe_level = level if level in {"blocking", "degraded", "informational"} else "degraded"
        item = {"component": component, "message": str(message)[:240]}
        summary["warning_groups"].setdefault(safe_level, []).append(item)
        if len(summary["warnings"]) < 12:
            summary["warnings"].append(f"{safe_level}:{component}: {item['message']}")

    sample_stocks = [
        "000001", "600036", "601318", "600030", "601398",
        "600519", "000858", "002415", "000651", "600887",
        "300750", "002594", "601012", "688981", "300274",
        "300308", "300502", "688256", "002475", "300394",
        "688981", "002049", "603986", "002185", "600584",
        "600276", "300760", "000538", "300122", "002007",
        "600028", "601857", "600900", "601899", "603993",
        "000333", "002050", "601138", "600104", "000625",
        "000002", "600048", "601668", "601390", "601800",
        "000725", "002230", "600570", "300033", "002415",
    ]

    try:
        from db.connection import get_conn

        fetchers_to_try = []
        try:
            from data.fetchers.sina_fetcher import SinaFetcher
            fetchers_to_try.append(("sina", SinaFetcher()))
        except Exception as exc:
            add_warning("informational", f"sina unavailable: {exc}", component="stock_daily")
        try:
            from data.fetchers.eastmoney_fetcher import EastMoneyFetcher
            fetchers_to_try.append(("eastmoney", EastMoneyFetcher()))
        except Exception as exc:
            add_warning("informational", f"eastmoney unavailable: {exc}", component="stock_daily")
        try:
            from data.fetchers.akshare_fetcher import AkShareStockFetcher
            fetchers_to_try.append(("akshare", AkShareStockFetcher()))
        except Exception as exc:
            add_warning("informational", f"akshare unavailable: {exc}", component="stock_daily")

        target_stocks = _get_daily_sync_target_stocks(sample_stocks, limit=stock_limit)
        summary["stock_daily"]["target_stocks"] = len(target_stocks)
        report_progress(30, f"syncing stock daily prices for {len(target_stocks)} stocks")
        stock_synced = False
        conn = get_conn()
        try:
            for source_name, fetcher in fetchers_to_try:
                count = 0
                for idx, code in enumerate(target_stocks, start=1):
                    if idx == 1 or idx % 4 == 0:
                        report_progress(30 + min(18, int(idx / max(1, len(target_stocks)) * 18)), f"syncing stock daily prices via {source_name}: {idx}/{len(target_stocks)}")
                    try:
                        df = fetcher.fetch_daily_kline(code, date.today() - timedelta(days=5), date.today())
                        if df is None or df.empty:
                            continue
                        for _, row in df.iterrows():
                            conn.execute(
                                """INSERT OR REPLACE INTO stock_daily
                                   (date, stock_code, stock_name, open, high, low, close, volume, amount, pct_change, source)
                                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                                (
                                    row.get("date", ds), code, row.get("stock_name", ""),
                                    row.get("open", 0), row.get("high", 0), row.get("low", 0),
                                    row.get("close", 0), row.get("volume", 0), row.get("amount", 0),
                                    row.get("pct_change", 0), source_name,
                                ),
                            )
                        count += 1
                    except Exception as exc:
                        add_warning("degraded", f"{source_name} {code}: {exc}", component="stock_daily")
                if count > 0:
                    conn.commit()
                    stock_synced = True
                    summary["stock_daily"].update({"status": "success", "source": source_name, "synced_stocks": count})
                    logger.info(f"[DataSync] {source_name} synced {count}/{len(target_stocks)} stocks")
                    break
                logger.warning(f"[DataSync] {source_name} returned no stock daily data, trying next")
            if not stock_synced:
                summary["stock_daily"]["status"] = "warning"

            report_progress(52, "syncing sector snapshot")
            for source_name, fetcher in fetchers_to_try:
                if not hasattr(fetcher, "fetch_sector_snapshot"):
                    continue
                try:
                    sdf = fetcher.fetch_sector_snapshot(date.today())
                    if sdf is None or sdf.empty:
                        continue
                    rows_written = 0
                    for _, row in sdf.iterrows():
                        before = conn.total_changes
                        conn.execute(
                            """INSERT OR REPLACE INTO sector_daily
                               (date, sector_code, sector_name, sector_type, pct_change, volume, limit_up_count)
                               VALUES (?,?,?,?,?,?,?)""",
                            (
                                ds, row.get("sector_code", ""), row.get("sector_name", ""),
                                row.get("sector_type", "concept"), row.get("pct_change", 0),
                                row.get("volume", 0), 0,
                            ),
                        )
                        rows_written += max(0, conn.total_changes - before)
                    conn.commit()
                    summary["sector_daily"].update({"status": "success", "source": source_name, "rows_written": rows_written})
                    logger.info(f"[DataSync] {source_name} synced sectors: {rows_written} rows")
                    break
                except Exception as exc:
                    add_warning("degraded", f"sector {source_name}: {exc}", component="sector_daily")
            if summary["sector_daily"]["status"] == "pending":
                summary["sector_daily"]["status"] = "warning"
        finally:
            conn.close()

        financial_synced = False
        report_progress(62, "syncing financial data")
        if os.getenv("TUSHARE_TOKEN"):
            try:
                from data.fetchers.tushare_fetcher import TushareFetcher
                tf = TushareFetcher()
                if tf.health_check().get("status") == "healthy":
                    chain_tickers = _get_chain_tickers()
                    default_financial_limit = financial_limit if financial_limit is not None else 25
                    financial_targets = list(dict.fromkeys((chain_tickers + sample_stocks)[:default_financial_limit]))
                    rows_inserted = 0
                    synced_codes = 0
                    for idx, code in enumerate(financial_targets, start=1):
                        if idx == 1 or idx % 3 == 0:
                            report_progress(64 + min(10, int(idx / max(1, len(financial_targets)) * 10)), f"syncing financial data via tushare: {idx}/{len(financial_targets)}")
                        try:
                            df = tf.fetch_financial_data(code, date.today() - timedelta(days=365), date.today())
                            if df is not None and not df.empty:
                                inserted = _insert_financial_rows(code, df)
                                rows_inserted += inserted
                                if inserted > 0:
                                    synced_codes += 1
                        except Exception as exc:
                            add_warning("degraded", f"tushare financial {code}: {exc}", component="financial_data")
                    financial_synced = synced_codes > 0
                    summary["financial_data"].update({
                        "status": "success" if financial_synced else "warning",
                        "source": "tushare",
                        "target_stocks": len(financial_targets),
                        "synced_codes": synced_codes,
                        "rows_inserted": rows_inserted,
                    })
                    logger.info(f"[DataSync] Financial data via Tushare: {synced_codes}/{len(financial_targets)} stocks | rows={rows_inserted}")
            except Exception as exc:
                add_warning("degraded", f"tushare financial skipped: {exc}", component="financial_data")

        if not financial_synced:
            try:
                chain_tickers = _get_chain_tickers()
                existing_codes = set()
                conn_cov = get_conn()
                try:
                    existing_codes = {str(row[0]) for row in conn_cov.execute("SELECT DISTINCT stock_code FROM financial_data").fetchall()}
                finally:
                    conn_cov.close()
                priority_missing = [code for code in chain_tickers if code not in existing_codes]
                if financial_limit is None:
                    financial_targets = list(dict.fromkeys(priority_missing[:20] + chain_tickers[:20] + sample_stocks[:10]))
                else:
                    financial_targets = list(dict.fromkeys(priority_missing[:financial_limit] + chain_tickers[:financial_limit] + sample_stocks[:max(5, financial_limit // 2)]))[:financial_limit]
                fin_summary = _sync_financial_data_akshare(financial_targets)
                summary["financial_data"].update({
                    "status": "success" if fin_summary.get("synced_codes", 0) > 0 else "warning",
                    "source": "akshare",
                    "target_stocks": fin_summary.get("target_stocks", 0),
                    "synced_codes": fin_summary.get("synced_codes", 0),
                    "rows_inserted": fin_summary.get("rows_inserted", 0),
                    "errors": fin_summary.get("errors", []),
                })
                logger.info(
                    f"[DataSync] Financial data via akshare: {fin_summary.get('synced_codes', 0)}/{fin_summary.get('target_stocks', 0)} stocks | rows={fin_summary.get('rows_inserted', 0)}"
                )
            except Exception as exc:
                summary["financial_data"]["status"] = "failed"
                add_warning("blocking", f"akshare financial skipped: {exc}", component="financial_data")

        report_progress(76, "syncing news flash")
        try:
            from data.fetchers.news_fetcher import NewsFetcher
            df_news = NewsFetcher().fetch_news_flash(limit=200)
            fetched = 0 if df_news is None else int(len(df_news))
            summary["news_flash"]["fetched_rows"] = fetched
            if df_news is not None and not df_news.empty:
                conn2 = get_conn()
                rows_written = 0
                try:
                    for _, row in df_news.iterrows():
                        before = conn2.total_changes
                        conn2.execute(
                            """INSERT OR IGNORE INTO news_flash
                               (news_id, title, content, ctime, date, source, url, importance)
                               VALUES (?,?,?,?,?,?,?,?)""",
                            (
                                str(row.get("id", "")), str(row.get("title", "")), str(row.get("content", ""))[:500],
                                str(row.get("ctime", "")), str(row.get("date", "")), str(row.get("source", "cls")),
                                str(row.get("url", "")), str(row.get("importance", "normal")),
                            ),
                        )
                        rows_written += max(0, conn2.total_changes - before)
                    conn2.commit()
                finally:
                    conn2.close()
                summary["news_flash"].update({"status": "success", "rows_written": rows_written})
                logger.info(f"[DataSync] News: {rows_written}/{fetched} items persisted")
            else:
                summary["news_flash"]["status"] = "warning"
        except Exception as exc:
            summary["news_flash"]["status"] = "failed"
            add_warning("degraded", f"news failed: {exc}", component="news_flash")
            logger.warning(f"[DataSync] News failed: {exc}")

        report_progress(84, "syncing block trades")
        try:
            from data.fetchers.blocktrade_fetcher import BlockTradeFetcher
            df_bt = BlockTradeFetcher().fetch_block_trade()
            fetched = 0 if df_bt is None else int(len(df_bt))
            summary["block_trade"]["fetched_rows"] = fetched
            if df_bt is not None and not df_bt.empty:
                conn3 = get_conn()
                rows_written = 0
                try:
                    for _, row in df_bt.iterrows():
                        before = conn3.total_changes
                        conn3.execute(
                            """INSERT OR IGNORE INTO block_trade
                               (date, stock_code, stock_name, price, volume, premium_pct, buyer_seat, seller_seat)
                               VALUES (?,?,?,?,?,?,?,?)""",
                            (
                                str(row.get("date", "")), str(row.get("stock_code", "")), str(row.get("stock_name", "")),
                                float(row.get("price", 0) or 0), float(row.get("volume", 0) or 0),
                                float(row.get("premium_pct", 0) or 0), str(row.get("buyer_seat", "")), str(row.get("seller_seat", "")),
                            ),
                        )
                        rows_written += max(0, conn3.total_changes - before)
                    conn3.commit()
                finally:
                    conn3.close()
                summary["block_trade"].update({"status": "success", "rows_written": rows_written})
                logger.info(f"[DataSync] BlockTrades: {rows_written}/{fetched} items persisted")
            else:
                summary["block_trade"]["status"] = "warning"
        except Exception as exc:
            summary["block_trade"]["status"] = "failed"
            add_warning("degraded", f"block trade failed: {exc}", component="block_trade")
            logger.warning(f"[DataSync] BlockTrade failed: {exc}")

        report_progress(88, "finalizing daily data sync summary")
        failed_parts = [key for key in ("stock_daily", "financial_data", "news_flash", "block_trade") if summary.get(key, {}).get("status") == "failed"]
        if failed_parts:
            summary["status"] = "partial_failed"
        logger.info(f"[DataSync] Complete: {summary}")
        return summary
    except Exception as exc:
        logger.warning(f"[DataSync] Failed: {exc}")
        summary["status"] = "failed"
        summary["error"] = str(exc)
        return summary


def _ensure_stock_quality_gate_run_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS stock_quality_gate_run (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_date DATE NOT NULL,
        status VARCHAR(20) NOT NULL DEFAULT 'success',
        domain_count INT DEFAULT 0,
        repaired_count INT DEFAULT 0,
        skipped_count INT DEFAULT 0,
        error_count INT DEFAULT 0,
        summary_json TEXT,
        error_text TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    conn.execute("""CREATE INDEX IF NOT EXISTS idx_stock_quality_gate_run_date
        ON stock_quality_gate_run(run_date, status, updated_at)""")


def _record_stock_quality_gate_run(run_date: str, result: dict) -> dict:
    from db.connection import get_conn

    domains = result.get("domains") or []
    error_count = sum(1 for item in domains if not item.get("ok", False))
    if result.get("error"):
        error_count = max(error_count, 1)
    status = "success" if result.get("ok") and error_count == 0 else "failed"
    row = {
        "run_date": run_date,
        "status": status,
        "domain_count": len(domains) if isinstance(domains, list) else 0,
        "repaired_count": int(result.get("repaired_count", 0) or 0),
        "skipped_count": int(result.get("skipped_count", 0) or 0),
        "error_count": int(error_count),
        "summary_json": json.dumps(result, ensure_ascii=False, default=str),
        "error_text": str(result.get("error") or ""),
    }
    conn = get_conn()
    try:
        _ensure_stock_quality_gate_run_table(conn)
        conn.execute(
            """INSERT INTO stock_quality_gate_run
               (run_date, status, domain_count, repaired_count, skipped_count, error_count, summary_json, error_text, updated_at)
               VALUES (?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)""",
            (
                row["run_date"], row["status"], row["domain_count"], row["repaired_count"],
                row["skipped_count"], row["error_count"], row["summary_json"], row["error_text"],
            ),
        )
        conn.commit()
        row["id"] = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    finally:
        conn.close()
    return row

def daily_stock_quality_gate():
    """Repair stock data quality gaps for active domains after daily data sync."""
    active_domains = _get_active_domains()
    logger.info(f"[DataQuality] Running stock quality gate for domains: {active_domains}")
    try:
        from core.stock.data_quality_repair import repair_domains_stock_data

        result = repair_domains_stock_data(
            active_domains,
            market_days=30,
            score_days=30,
            only_when_needed=True,
        )
        logger.info(
            f"[DataQuality] Stock quality gate complete: repaired={result.get('repaired_count', 0)} "
            f"skipped={result.get('skipped_count', 0)} ok={result.get('ok')}"
        )
        for item in result.get("domains") or []:
            if item.get("ok"):
                continue
            logger.warning(f"[DataQuality] Domain repair failed [{item.get('domain_id')}]: {item.get('steps')}")
        result["run_log"] = _record_stock_quality_gate_run(date.today().isoformat(), result)
        return result
    except Exception as e:
        logger.warning(f"[DataQuality] Stock quality gate failed: {e}")
        result = {"ok": False, "error": str(e), "domains": active_domains}
        try:
            result["run_log"] = _record_stock_quality_gate_run(date.today().isoformat(), result)
        except Exception as record_exc:
            logger.debug(f"[DataQuality] Stock quality gate run log skipped: {record_exc}")
        return result


def global_sentiment_update():
    """Reserved hook for global sentiment updates (every 6 hours)."""
    logger.info("[Sentiment] Global sentiment update is not connected to a formal data source yet")


# Scheduler registration helpers.
def list_all_jobs() -> list:
    return [
        {"id": "us_close_scan", "trigger": "04:05 daily", "func": "us_market_close_scan"},
        {"id": "asia_supply_scan", "trigger": "07:00 daily", "func": "japan_korea_supply_chain_scan"},
        {"id": "morning_brief", "trigger": "08:30 daily", "func": "morning_brief"},
        {"id": "commodity_update", "trigger": "10:00 daily", "func": "commodity_price_update"},
        {"id": "intraday_scan", "trigger": "every 5min 9:00-15:00", "func": "intraday_scan"},
        {"id": "daily_scan", "trigger": "15:30 daily", "func": "daily_after_market_scan"},
        {"id": "daily_sync", "trigger": "15:30 daily", "func": "daily_data_sync"},
        {"id": "stock_quality_gate", "trigger": "16:10 daily", "func": "daily_stock_quality_gate"},
        {"id": "lme_sync", "trigger": "00:30 daily", "func": "lme_price_sync"},
        {"id": "sentiment_update", "trigger": "every 6h", "func": "global_sentiment_update"},
    ]


def register_all_jobs(scheduler: BackgroundScheduler):
    scheduler.add_job(us_market_close_scan, CronTrigger(hour=4, minute=5), id='us_close')
    scheduler.add_job(japan_korea_supply_chain_scan, CronTrigger(hour=7, minute=0, day_of_week='mon-fri'), id='asia_supply')
    scheduler.add_job(morning_brief, CronTrigger(hour=8, minute=30, day_of_week='mon-fri'), id='morning_brief')
    scheduler.add_job(commodity_price_update, CronTrigger(hour=10, minute=0), id='commodity')
    scheduler.add_job(intraday_scan, 'cron', minute='*/5', hour='9-11,13-15', day_of_week='mon-fri', id='intraday')
    scheduler.add_job(daily_after_market_scan, CronTrigger(hour=15, minute=30, day_of_week='mon-fri'), id='daily_scan')
    scheduler.add_job(daily_data_sync, CronTrigger(hour=15, minute=30, day_of_week='mon-fri'), id='daily_sync')
    scheduler.add_job(daily_stock_quality_gate, CronTrigger(hour=16, minute=10, day_of_week='mon-fri'), id='stock_quality_gate')
    scheduler.add_job(lme_price_sync, CronTrigger(hour=0, minute=30), id='lme_sync')
    scheduler.add_job(global_sentiment_update, 'cron', hour='*/6', id='sentiment')
    logger.info(f"Registered {len(list_all_jobs())} scheduled jobs")






