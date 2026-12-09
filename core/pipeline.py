"""
数据管道服务 —— DB + 引擎 → Streamlit 可消费的数据

真实数据流：
  1. 调度器定时任务写入 DB (market_snapshot, sector_daily, anomaly_events,
     theme_hot_score, international_signal)
  2. 此模块从 DB 读取 → 反序列化 → 返回给 Streamlit 页面
  3. 如果 DB 为空，回退到引擎实时计算
  4. 如果引擎也无数据，返回空结构 + 状态标记

使用:
    from core.pipeline import get_pipeline
    pipeline = get_pipeline()
    data = pipeline.get_dashboard_data("ai_hardware")
"""

import json
from datetime import date, timedelta
from typing import List, Dict, Optional
import pandas as pd
from utils.logger import logger


def _list_available_domain_ids() -> list[str]:
    try:
        from core.domain.domain_loader import get_domain_loader

        return list(get_domain_loader().load_all().keys())
    except Exception:
        return []


def resolve_domain_id(domain_id: Optional[str] = None, fallback: str = "ai_hardware") -> str:
    candidate = str(domain_id or "").strip()
    if candidate:
        return candidate

    available = _list_available_domain_ids()
    if available:
        if fallback in available:
            return fallback
        return available[0]
    return fallback


class DataPipeline:
    """统一数据管道——引擎与UI之间的桥梁"""

    def __init__(self):
        self._cache = {}

    def _load_domain_config(self, domain_id: str):
        try:
            from core.domain.domain_loader import load_domain
            return load_domain(domain_id)
        except Exception:
            return None

    def _domain_keywords(self, domain_id: str) -> list:
        """Return lowercase terms used to bind dashboard side-panels to a domain."""
        config = self._load_domain_config(domain_id)
        if not config:
            return [str(domain_id).lower()] if domain_id else []

        terms = [domain_id, config.name, config.description]
        terms.extend(config.keywords_high or [])
        terms.extend(config.keywords_medium or [])

        for item in config.international_signals or []:
            if isinstance(item, dict):
                terms.extend(str(v) for v in item.values() if isinstance(v, (str, int, float)))
                for v in item.values():
                    if isinstance(v, list):
                        terms.extend(str(x) for x in v)

        for item in config.catalyst_calendar or []:
            if isinstance(item, dict):
                if item.get("event"):
                    terms.append(str(item["event"]))
                if isinstance(item.get("events"), list):
                    terms.extend(str(x) for x in item["events"])

        seen = set()
        result = []
        for term in terms:
            term = str(term).strip().lower()
            if term and term not in seen:
                seen.add(term)
                result.append(term)
        return result

    def _matches_domain_text(self, text: str, domain_id: str) -> bool:
        if not domain_id:
            return True
        haystack = str(text or "").lower()
        return any(keyword in haystack for keyword in self._domain_keywords(domain_id))

    def _domain_stock_codes(self, domain_id: str) -> set:
        """Collect A-share tickers linked to a domain via chains and watchlist."""
        codes = set()
        config = self._load_domain_config(domain_id)
        if config:
            try:
                from core.chain.chain_loader import get_chain_loader
                cl = get_chain_loader()
                for chain_ref in config.chains or []:
                    chain_id = str(chain_ref).replace("chains/", "").replace(".json", "")
                    candidates = [chain_id]
                    if chain_id == "solar_pv":
                        candidates.append("\u5149\u4f0f")
                    for candidate in candidates:
                        try:
                            for code in cl.get_chain_a_share_tickers(candidate):
                                codes.add(str(code).zfill(6))
                            break
                        except Exception:
                            continue
            except Exception:
                pass

        try:
            from db.connection import get_conn
            conn = get_conn()
            rows = conn.execute(
                "SELECT stock_code FROM user_watchlist WHERE domain_id=?",
                (domain_id,),
            ).fetchall()
            conn.close()
            for r in rows:
                code = str(r[0] or "").strip()
                if code and code.isdigit():
                    codes.add(code.zfill(6))
        except Exception:
            pass
        return codes

    def _normalize_catalysts(self, catalysts: list, d: date) -> list:
        """Flatten domain catalyst calendars to the event/freq/impact shape used by UI."""
        normalized = []
        month_label = str(d.month)
        for item in catalysts or []:
            if not isinstance(item, dict):
                normalized.append({"event": str(item), "freq": "", "impact": 3})
                continue

            if item.get("event"):
                normalized.append({
                    "event": item.get("event", ""),
                    "freq": item.get("freq", item.get("month", "")),
                    "impact": item.get("impact", 3),
                    "month": item.get("month", ""),
                })
                continue

            events = item.get("events") or []
            if isinstance(events, str):
                events = [events]
            for event in events:
                normalized.append({
                    "event": str(event),
                    "freq": item.get("month", ""),
                    "impact": item.get("impact", 3),
                    "month": item.get("month", ""),
                })

        normalized.sort(key=lambda x: (0 if str(x.get("month", "")).startswith(month_label) else 1, x.get("month", "")))
        return normalized

    # 模块一: 仪表盘数据

    def get_dashboard_data(self, domain_id: Optional[str] = None, d: Optional[date] = None) -> dict:
        """获取仪表盘首页所需的全部数据（DB优先，引擎兜底，空数据降级）"""
        domain_id = resolve_domain_id(domain_id)
        if d is None:
            d = date.today()

        # 加载领域名
        domain_name = domain_id
        try:
            from core.domain.domain_loader import load_domain
            domain_name = load_domain(domain_id).name
        except Exception:
            pass

        snapshot = self._get_market_snapshot(d)
        themes = self._get_hot_themes(d, domain_id)
        alerts = self._get_recent_anomalies(d, domain_id, limit=20)
        intl = self._get_international_signals(d, domain_id)
        catalysts = self._get_catalyst_today(d, domain_id)

        # 判定数据状态
        has_data = (snapshot.get("total_volume", 0) > 0 or len(themes) > 0)
        data_status = "live" if has_data else "empty"

        recent_news = self._get_recent_news(d, domain_id, limit=15)
        block_trades = self._get_block_trades(d, domain_id)

        return {
            "date": d.isoformat(),
            "domain": domain_name,
            "domain_id": domain_id,
            "data_status": data_status,
            "data_provenance": {
                "market_snapshot": "db" if snapshot.get("total_volume", 0) > 0 else "empty",
                "hot_themes": "db_or_engine" if themes else "empty",
                "anomaly_alerts": "db_or_engine" if alerts else "empty",
                "international_signals": "db" if intl else "empty",
                "catalyst_today": "domain_config" if catalysts else "empty",
                "recent_news": "db_or_fetcher" if recent_news else "empty",
                "block_trades": "db" if block_trades else "empty",
            },
            "market_snapshot": snapshot,
            "hot_themes": themes,
            "anomaly_alerts": alerts,
            "international_signals": intl,
            "catalyst_today": catalysts,
            "recent_news": recent_news,
            "block_trades": block_trades,
        }

    def _get_market_snapshot(self, d: date) -> dict:
        """Read market snapshot and mark fallback when the requested date is missing."""
        requested_date = d.isoformat()
        try:
            from db.connection import get_conn
            conn = get_conn()
            row = conn.execute(
                "SELECT * FROM market_snapshot WHERE date=? ORDER BY date DESC LIMIT 1",
                (requested_date,)
            ).fetchone()
            is_fallback = False
            if not row:
                row = conn.execute(
                    "SELECT * FROM market_snapshot WHERE date <= ? ORDER BY date DESC LIMIT 1",
                    (requested_date,)
                ).fetchone()
                is_fallback = bool(row)
            conn.close()
            if row:
                from core.data_update import market_snapshot_credibility_status, market_snapshot_field_credibility_rows, market_snapshot_quality_summary

                r = dict(row)
                actual_date = r.get("date", requested_date)
                source_tier = r.get("source_tier") or ("stale_fallback" if bool(is_fallback or actual_date != requested_date) else "legacy_snapshot")
                snapshot = {
                    "date": actual_date,
                    "requested_date": requested_date,
                    "is_fallback": bool(is_fallback or actual_date != requested_date),
                    "total_volume": r.get("total_volume") or 0,
                    "total_limit_up": r.get("total_limit_up") or 0,
                    "total_limit_down": r.get("total_limit_down") or 0,
                    "north_net_flow": r.get("north_net_flow"),
                    "limit_up_broken_rate": (r.get("limit_up_broken_rate") or 0),
                    "shibor_overnight": r.get("shibor_overnight"),
                    "vix_level": r.get("vix_level"),
                    "source": r.get("source") or "db",
                    "source_tier": source_tier,
                    "quality_status": r.get("quality_status") or "unknown",
                    "quality_flags": r.get("quality_flags") or "",
                    "updated_at": r.get("updated_at") or r.get("created_at") or "",
                }
                snapshot["quality_detail"] = market_snapshot_quality_summary(snapshot)
                snapshot["credibility_status"] = market_snapshot_credibility_status(snapshot)
                snapshot["field_credibility"] = market_snapshot_field_credibility_rows(snapshot)
                return snapshot
        except Exception as e:
            logger.warning(f"[Pipeline] market_snapshot failed: {e}")

        return {
            "date": requested_date,
            "requested_date": requested_date,
            "is_fallback": False,
            "total_volume": 0,
            "total_limit_up": 0,
            "total_limit_down": 0,
            "north_net_flow": None,
            "limit_up_broken_rate": 0,
            "source": "empty",
            "source_tier": "failed",
            "quality_status": "missing",
            "quality_flags": "",
            "updated_at": "",
        }

    def _get_hot_themes(self, d: date, domain_id: str, top_n: int = 10) -> list:
        """获取题材热度排名——DB优先，没有则回溯到最近一个可用日"""
        try:
            from db.connection import get_conn
            conn = get_conn()
            rows = conn.execute(
                """SELECT theme_name, total_score, score_limit_up, score_capital,
                          score_catalyst, score_continuity, lifecycle_stage, consecutive_days
                   FROM theme_hot_score
                   WHERE date=? AND domain_id=?
                   ORDER BY total_score DESC LIMIT ?""",
                (d.isoformat(), domain_id, top_n)
            ).fetchall()
            if not rows:
                # Fallback to most recent available date
                rows = conn.execute(
                    """SELECT theme_name, total_score, score_limit_up, score_capital,
                              score_catalyst, score_continuity, lifecycle_stage, consecutive_days
                       FROM theme_hot_score
                       WHERE domain_id=? AND date <= ?
                       ORDER BY date DESC, total_score DESC LIMIT ?""",
                    (domain_id, d.isoformat(), top_n)
                ).fetchall()
            conn.close()
            if rows:
                return [dict(r) for r in rows]
        except Exception as e:
            logger.warning(f"[Pipeline] hot_themes DB read failed: {e}")

        # 引擎兜底：从 sector_daily 实时计算
        try:
            from core.domain.domain_loader import load_domain
            from core.theme.hot_scorer import score_all as run_hot_scorer
            import pandas as _pd
            config = load_domain(domain_id)
            sector_df = self._load_sector_data(as_of_date=d)
            if not sector_df.empty:
                anomaly_df = self._load_anomaly_data(domain_id, as_of_date=d)
                capital_df = _pd.DataFrame()
                scores = run_hot_scorer(d, domain_id, sector_df, anomaly_df, capital_df, config)
                result = []
                for s in scores[:top_n]:
                    result.append({
                        "theme_name": s.theme_name,
                        "total_score": s.total_score,
                        "score_limit_up": s.score_limit_up,
                        "score_capital": s.score_capital,
                        "score_catalyst": s.score_catalyst,
                        "score_continuity": s.score_continuity,
                        "lifecycle_stage": s.lifecycle_stage,
                        "consecutive_days": 0,
                    })
                return result
        except Exception as e:
            logger.warning(f"[Pipeline] hot_themes engine fallback failed: {e}")

        return []

    def _get_recent_anomalies(self, d: date, domain_id: str, limit: int = 20) -> list:
        """获取最近异动事件"""
        try:
            from db.connection import get_conn
            conn = get_conn()
            three_days_ago = (d - timedelta(days=3)).isoformat()
            rows = conn.execute(
                """SELECT event_type, severity, theme_name, stock_code, description, date
                   FROM anomaly_events
                   WHERE date>=? AND (domain_id=? OR domain_id='')
                   ORDER BY
                     CASE severity
                       WHEN 'P0' THEN 1 WHEN 'P1' THEN 2
                       WHEN 'P2' THEN 3 WHEN 'P3' THEN 4
                       ELSE 5
                     END, date DESC
                   LIMIT ?""",
                (three_days_ago, domain_id, limit)
            ).fetchall()
            conn.close()
            return [dict(r) for r in rows] if rows else []
        except Exception as e:
            logger.warning(f"[Pipeline] anomaly_alerts failed: {e}")

        # 引擎兜底
        try:
            sector_df = self._load_sector_data(as_of_date=d)
            if not sector_df.empty:
                from core.theme.anomaly_scanner import aggregate_anomalies
                events = aggregate_anomalies(sector_df)
                result = []
                for ev in events[:limit]:
                    result.append({
                        "event_type": ev.event_type,
                        "severity": ev.severity.value if hasattr(ev.severity, 'value') else str(ev.severity),
                        "theme_name": ev.theme_name or "",
                        "description": ev.description,
                        "date": ev.date.isoformat() if isinstance(ev.date, date) else str(ev.date),
                    })
                return result
        except Exception as e:
            logger.warning(f"[Pipeline] anomaly engine fallback failed: {e}")

        return []

    def _get_international_signals(self, d: date, domain_id: str = "") -> list:
        """Get international signals filtered by mapped domain or domain keywords."""
        try:
            from db.connection import get_conn
            conn = get_conn()
            two_days_ago = (d - timedelta(days=2)).isoformat()
            rows = conn.execute(
                "SELECT * FROM international_signal WHERE date>=? ORDER BY confidence DESC, date DESC LIMIT 50",
                (two_days_ago,)
            ).fetchall()
            conn.close()
            signals = []
            for r in rows:
                s = dict(r)
                for field in ("mapped_domains", "mapped_themes"):
                    val = s.get(field)
                    if isinstance(val, str):
                        try:
                            s[field] = json.loads(val)
                        except (json.JSONDecodeError, TypeError):
                            s[field] = [val] if val else []
                    elif val is None:
                        s[field] = []

                if domain_id:
                    mapped_domains = [str(x) for x in s.get("mapped_domains", [])]
                    signal_text = " ".join([
                        str(s.get("source_ticker", "")),
                        str(s.get("signal_type", "")),
                        str(s.get("narrative", "")),
                        " ".join(str(x) for x in s.get("mapped_themes", [])),
                    ])
                    domain_mapped = domain_id in mapped_domains
                    text_matches = self._matches_domain_text(signal_text, domain_id)
                    generic_ticker = str(s.get("source_ticker", "")).upper() in ("", "N/A")
                    if mapped_domains:
                        if not domain_mapped:
                            continue
                        if generic_ticker and not text_matches:
                            continue
                    elif not text_matches:
                        continue

                signals.append(s)
                if len(signals) >= 10:
                    break
            return signals
        except Exception as e:
            logger.warning(f"[Pipeline] international_signals failed: {e}")
            return []

    def _get_catalyst_today(self, d: date, domain_id: str) -> list:
        """Get and normalize the selected domain catalyst calendar."""
        try:
            config = self._load_domain_config(domain_id)
            if not config:
                return []
            return self._normalize_catalysts(config.catalyst_calendar, d)[:4]
        except Exception:
            return []

    def _load_sector_data(self, lookback_days: int = 30, as_of_date: Optional[date] = None) -> pd.DataFrame:
        """Load sector_daily rows bounded by a historical anchor date."""
        try:
            from db.connection import get_conn
            conn = get_conn()
            anchor = as_of_date or date.today()
            start = (anchor - timedelta(days=lookback_days)).isoformat()
            df = pd.read_sql_query(
                "SELECT * FROM sector_daily WHERE date >= ? AND date <= ? ORDER BY date DESC",
                conn, params=(start, anchor.isoformat()),
            )
            conn.close()
            return df
        except Exception:
            return pd.DataFrame()

    def _load_anomaly_data(self, domain_id: str, as_of_date: Optional[date] = None) -> pd.DataFrame:
        """Load anomaly rows bounded by a historical anchor date."""
        try:
            from db.connection import get_conn
            conn = get_conn()
            anchor = as_of_date or date.today()
            df = pd.read_sql_query(
                "SELECT * FROM anomaly_events WHERE date=? AND (domain_id=? OR domain_id='')",
                conn, params=(anchor.isoformat(), domain_id),
            )
            conn.close()
            return df
        except Exception:
            return pd.DataFrame()

    # 模块二: 题材发现池

    def get_theme_pool(self, domain_id: Optional[str] = None, days: int = 7, as_of_date: Optional[date] = None) -> list:
        """Get the latest theme pool snapshot within a bounded lookback window."""
        domain_id = resolve_domain_id(domain_id)
        from db.connection import get_conn
        conn = get_conn()
        anchor = as_of_date or date.today()
        rows = conn.execute(
            """SELECT theme_name, total_score, lifecycle_stage, score_limit_up, score_capital, score_catalyst, score_continuity, date
               FROM theme_hot_score WHERE domain_id=? AND date >= ? AND date <= ? ORDER BY date DESC, total_score DESC""",
            (domain_id, (anchor - timedelta(days=days)).isoformat(), anchor.isoformat())
        ).fetchall()
        conn.close()

        themes = {}
        for r in rows:
            d = dict(r)
            name = d['theme_name']
            if name not in themes:
                themes[name] = d
        return sorted(themes.values(), key=lambda x: x['total_score'], reverse=True)


    # ── 模块三: 个股研报台 ──

    def get_stock_score(self, stock_code: str, domain_id: Optional[str] = None, d: Optional[date] = None) -> Optional[dict]:
        """获取个股五维评分"""
        domain_id = resolve_domain_id(domain_id)
        if d is None:
            d = date.today()
        from db.connection import get_conn
        conn = get_conn()
        row = conn.execute(
            "SELECT * FROM stock_five_dim_score WHERE stock_code=? AND domain_id=? AND date<=? ORDER BY date DESC LIMIT 1",
            (stock_code, domain_id, d.isoformat())
        ).fetchone()
        conn.close()
        return dict(row) if row else None

    def get_stock_score_history(self, stock_code: str, domain_id: Optional[str] = None, days: int = 90) -> list:
        """获取个股评分历史（时间序列）"""
        domain_id = resolve_domain_id(domain_id)
        from db.connection import get_conn
        conn = get_conn()
        rows = conn.execute(
            """SELECT date, total_score, score_purity, score_financial, score_capital, score_technical, score_risk, purity_grade
               FROM stock_five_dim_score WHERE stock_code=? AND domain_id=? AND date >= ? ORDER BY date""",
            (stock_code, domain_id, (date.today() - timedelta(days=days)).isoformat())
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows] if rows else []

    def get_stock_valuation(self, stock_code: str, d: Optional[date] = None) -> Optional[dict]:
        """获取个股估值"""
        if d is None:
            d = date.today()
        from db.connection import get_conn
        conn = get_conn()
        row = conn.execute(
            "SELECT * FROM stock_valuation WHERE stock_code=? AND date<=? ORDER BY date DESC LIMIT 1",
            (stock_code, d.isoformat())
        ).fetchone()
        conn.close()
        return dict(row) if row else None

    # ── 通用 ──

    # ── 新闻与大宗交易 ──

    def _get_recent_news(self, d: date, domain_id: str = "", limit: int = 15) -> list:
        """Get domain-related news. Prefer DB, then live fetcher fallback."""
        def filter_rows(records):
            if not domain_id:
                return records[:limit]
            filtered = []
            for item in records:
                text = " ".join(str(item.get(k, "")) for k in ("title", "content", "source"))
                if self._matches_domain_text(text, domain_id):
                    filtered.append(item)
                if len(filtered) >= limit:
                    break
            return filtered

        try:
            from db.connection import get_conn
            conn = get_conn()
            rows = conn.execute(
                "SELECT news_id, title, content, ctime, date, source, importance FROM news_flash WHERE date=? ORDER BY importance='urgent' DESC, ctime DESC LIMIT ?",
                (d.isoformat(), max(limit * 8, 80))
            ).fetchall()
            conn.close()
            if rows:
                return filter_rows([dict(r) for r in rows])
        except Exception:
            pass
        try:
            from data.fetchers.news_fetcher import NewsFetcher
            nf = NewsFetcher()
            df = nf.fetch_news_flash(limit=100)
            if not df.empty:
                self._persist_news(df)
                return filter_rows(df.to_dict('records'))
        except Exception:
            pass
        return []

    def _get_block_trades(self, d: date, domain_id: str = "") -> list:
        """Get block trades relevant to the selected domain."""
        try:
            from db.connection import get_conn
            conn = get_conn()
            rows = conn.execute(
                "SELECT date, stock_code, stock_name, price, volume, premium_pct, buyer_seat, seller_seat FROM block_trade WHERE date=? ORDER BY abs(premium_pct) DESC LIMIT 80",
                (d.isoformat(),)
            ).fetchall()
            conn.close()
            records = [dict(r) for r in rows]
            if not domain_id:
                return records[:10]

            codes = self._domain_stock_codes(domain_id)
            filtered = []
            for r in records:
                raw_code = str(r.get("stock_code", "")).strip()
                code = raw_code.zfill(6) if raw_code.isdigit() else raw_code
                if code in codes or self._matches_domain_text(r.get("stock_name", ""), domain_id):
                    filtered.append(r)
                if len(filtered) >= 10:
                    break
            return filtered
        except Exception:
            pass
        return []

    def _persist_news(self, df):
        """将新闻 DataFrame 写入数据库。"""
        try:
            from db.connection import get_conn
            conn = get_conn()
            for _, r in df.iterrows():
                conn.execute("""INSERT OR IGNORE INTO news_flash
                    (news_id, title, content, ctime, date, source, url, importance)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (str(r.get('id', '')), str(r.get('title', '')), str(r.get('content', ''))[:500],
                     str(r.get('ctime', '')), str(r.get('date', '')), str(r.get('source', '财联社')),
                     str(r.get('url', '')), str(r.get('importance', 'normal'))))
            conn.commit(); conn.close()
        except Exception:
            pass

    def generate_mock_dashboard(self, domain_id: Optional[str] = None) -> dict:
        """生成模拟仪表盘数据（用于演示，无需真实数据库）"""
        domain_id = resolve_domain_id(domain_id)
        d = date.today()
        return {
            "date": d.isoformat(),
            "domain": domain_id,
            "domain_id": domain_id,
            "data_status": "mock",
            "data_provenance": {"all": "mock_demo"},
            "market_snapshot": {
                "date": d.isoformat(), "total_volume": 5832, "total_limit_up": 42,
                "total_limit_down": 3, "north_net_flow": 15.8, "limit_up_broken_rate": 28.0,
            },
            "hot_themes": [
                {"theme_name": "CPO光互联", "total_score": 92, "lifecycle_stage": "surging", "score_limit_up": 28, "score_capital": 22, "score_catalyst": 23, "score_continuity": 19},
                {"theme_name": "算力金属", "total_score": 85, "lifecycle_stage": "surging", "score_limit_up": 25, "score_capital": 20, "score_catalyst": 22, "score_continuity": 18},
                {"theme_name": "存储芯片(HBM)", "total_score": 78, "lifecycle_stage": "surging", "score_limit_up": 22, "score_capital": 18, "score_catalyst": 20, "score_continuity": 18},
                {"theme_name": "ABF载板/PCB", "total_score": 72, "lifecycle_stage": "budding", "score_limit_up": 18, "score_capital": 17, "score_catalyst": 20, "score_continuity": 17},
                {"theme_name": "AI电源/供配电", "total_score": 68, "lifecycle_stage": "budding", "score_limit_up": 16, "score_capital": 16, "score_catalyst": 18, "score_continuity": 18},
            ],
            "anomaly_alerts": [
                {"severity": "P1", "event_type": "limit_up_anomaly", "theme_name": "ABF载板/PCB", "description": "板块成交占比从3%飙升至9%, 3只首板涨停"},
                {"severity": "P1", "event_type": "price_jump", "theme_name": "磷化铟衬底", "description": "磷化铟衬底报价日涨15%, 供需缺口扩大至75%"},
                {"severity": "P2", "event_type": "capital_flow", "theme_name": "算力金属", "description": "主力净流入+32亿, 连续3日"},
            ],
            "international_signals": [
                {"source_ticker": "NVDA", "change_pct": 3.2, "mapped_themes": '["光模块/CPO","AI服务器"]', "confidence": 0.85},
                {"source_ticker": "SMH", "change_pct": 2.1, "mapped_themes": '["半导体全链"]', "confidence": 0.75},
            ],
            "catalyst_today": [{"event": "英伟达GTC大会", "impact": 5}, {"event": "OFC光通信展", "impact": 5}],
            "recent_news": [],
            "block_trades": [],
        }


# Global singleton
_pipeline: Optional[DataPipeline] = None

def get_pipeline() -> DataPipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = DataPipeline()
    return _pipeline
