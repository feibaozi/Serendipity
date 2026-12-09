"""
Backfill theme_hot_score history for a configured Serendipity domain.

Examples:
  python scripts/backfill_theme_hot_score.py
  python scripts/backfill_theme_hot_score.py --domain solar_pv --days 30
"""

import argparse
import os
import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd

# Ensure project root in path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.chain.chain_loader import get_chain_loader
from core.domain.domain_loader import load_domain
from core.domain.followup_tasks import complete_followup_tasks
from core.theme.hot_scorer import score_all
from db.connection import get_conn, init_db
from utils.logger import logger

_JUNK_SECTOR_KEYWORDS = [
    "ST板块", "昨日涨停", "昨日连板", "昨日触板",
    "新股与次新股", "注册制次新股", "融资融券", "转融券标的",
    "沪股通", "深股通", "MSCI", "富时罗素", "标普道琼斯A股",
]


def _domain_keywords(config) -> list[str]:
    """Build sector-name matching terms from a DomainConfig."""
    keywords = []
    keywords.extend(config.keywords_high or [])
    keywords.extend(config.keywords_medium or [])
    keywords.append(config.name)
    keywords.append(config.id)

    seen = set()
    result = []
    for keyword in keywords:
        keyword = str(keyword).strip()
        if keyword and keyword.lower() not in seen:
            seen.add(keyword.lower())
            result.append(keyword)
    return result


def matches_domain(name: str, keywords: list[str]) -> bool:
    """Check if a sector name matches any domain keyword."""
    lowered = str(name or "").lower()
    return any(keyword.lower() in lowered for keyword in keywords)


def _normalize_concept_columns(raw: pd.DataFrame) -> pd.DataFrame:
    """Normalize akshare concept-sector columns to the scorer's expected names."""
    rename_map = {
        "板块名称": "sector_name",
        "板块代码": "sector_code",
        "最新价": "latest_price",
        "涨跌额": "price_change",
        "涨跌幅": "pct_change",
        "总市值": "total_market_cap",
        "换手率": "turnover_rate",
        "上涨家数": "rising_count",
        "下跌家数": "falling_count",
        "领涨股票": "leading_stock",
        "领涨股票-涨跌幅": "leading_stock_pct",
    }
    df = raw.rename(columns={k: v for k, v in rename_map.items() if k in raw.columns}).copy()

    if "sector_name" not in df.columns and len(df.columns) > 1:
        df = df.rename(columns={df.columns[1]: "sector_name"})
    if "sector_code" not in df.columns and len(df.columns) > 2:
        df = df.rename(columns={df.columns[2]: "sector_code"})

    defaults = {
        "sector_code": "",
        "pct_change": 0.0,
        "total_market_cap": 0.0,
        "turnover_rate": 3.0,
        "rising_count": 3,
        "leading_stock": "",
        "leading_stock_pct": 0.0,
    }
    for col, default in defaults.items():
        if col not in df.columns:
            df[col] = default
    return df


def _fetch_eastmoney_domain_sectors(domain_id: str, config) -> pd.DataFrame:
    """Fetch live sector snapshots from EastMoney and filter to a configured domain."""
    from data.fetchers.eastmoney_fetcher import EastMoneyFetcher

    keywords = _domain_keywords(config)
    logger.info(f"Fetching sector snapshots from EastMoney fallback for {domain_id}...")
    raw = EastMoneyFetcher().fetch_sector_snapshot(date.today())
    if raw is None or raw.empty:
        return pd.DataFrame()
    filtered = raw[raw["sector_name"].astype(str).apply(lambda name: matches_domain(name, keywords))].copy()
    if filtered.empty:
        return pd.DataFrame()
    if "total_market_cap" not in filtered.columns:
        if "volume" in filtered.columns:
            filtered["total_market_cap"] = pd.to_numeric(filtered["volume"], errors="coerce").fillna(0)
        else:
            filtered["total_market_cap"] = 0.0
    if "turnover_rate" not in filtered.columns:
        if "volume_ratio" in filtered.columns:
            filtered["turnover_rate"] = pd.to_numeric(filtered["volume_ratio"], errors="coerce").fillna(3.0)
        else:
            filtered["turnover_rate"] = 3.0
    if "rising_count" not in filtered.columns:
        if "limit_up_count" in filtered.columns:
            filtered["rising_count"] = pd.to_numeric(filtered["limit_up_count"], errors="coerce").fillna(3)
        else:
            filtered["rising_count"] = 3
    if "leading_stock_pct" not in filtered.columns:
        if "leading_pct" in filtered.columns:
            filtered["leading_stock_pct"] = pd.to_numeric(filtered["leading_pct"], errors="coerce").fillna(0)
        else:
            filtered["leading_stock_pct"] = 0.0
    filtered.attrs["source_quality"] = "eastmoney_live"
    logger.info(f"EastMoney fallback matched {len(filtered)} sectors for {domain_id}: {filtered['sector_name'].tolist()}")
    return filtered


def fetch_concept_sectors(domain_id: str, config) -> pd.DataFrame:
    """Fetch concept sectors from akshare and filter to a configured domain."""
    import akshare as ak

    keywords = _domain_keywords(config)
    logger.info(f"Fetching concept sectors from akshare for {domain_id}...")
    raw = ak.stock_board_concept_name_em()
    logger.info(f"Fetched {len(raw)} total concept sectors")

    normalized = _normalize_concept_columns(raw)
    normalized = normalized[~normalized["sector_name"].astype(str).apply(
        lambda name: any(keyword in name for keyword in _JUNK_SECTOR_KEYWORDS)
    )].copy()

    filtered = normalized[normalized["sector_name"].apply(lambda name: matches_domain(name, keywords))].copy()
    logger.info(f"Filtered to {len(filtered)} sectors for {domain_id}")
    logger.info(f"Matching sectors: {filtered['sector_name'].tolist()}")
    return filtered


def _fetch_existing_domain_sectors(domain_id: str) -> pd.DataFrame:
    """Fallback for offline runs: reuse latest domain themes already in theme_hot_score."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT theme_name, total_score FROM theme_hot_score
           WHERE domain_id=? AND date=(SELECT MAX(date) FROM theme_hot_score WHERE domain_id=?)
           ORDER BY total_score DESC""",
        (domain_id, domain_id),
    ).fetchall()
    conn.close()
    return pd.DataFrame([
        {
            "sector_name": r["theme_name"],
            "sector_code": f"BACKFILL{i:03d}",
            "pct_change": 0.0,
            "total_market_cap": 0.0,
            "turnover_rate": 3.0,
            "rising_count": 3,
            "leading_stock": "",
            "leading_stock_pct": 0.0,
        }
        for i, r in enumerate(rows)
    ])


def _fetch_chain_derived_sectors(domain_id: str, config) -> pd.DataFrame:
    """Offline bootstrap fallback: derive seed themes from configured chain graph."""
    chain_loader = get_chain_loader()
    records = []
    seen = set()

    def add_record(name: str, code: str, strength: float, supplier_count: int = 0) -> None:
        normalized = str(name or "").strip()
        if not normalized:
            return
        key = normalized.lower()
        if key in seen:
            return
        seen.add(key)
        base_turnover = 2.5 + min(strength / 3, 2.5)
        base_rising = max(2, min(8, int(round(strength / 2)) + max(supplier_count // 3, 0)))
        records.append({
            "sector_name": normalized,
            "sector_code": code,
            "pct_change": round(min(6.5, 0.8 + strength * 0.7), 2),
            "total_market_cap": round((35 + strength * 12 + supplier_count * 2) * 1e8, 2),
            "turnover_rate": round(base_turnover, 2),
            "rising_count": base_rising,
            "leading_stock": "",
            "leading_stock_pct": round(min(8.0, 1.2 + strength * 0.5), 2),
        })

    for chain_ref in config.chains or []:
        chain_id = str(chain_ref).replace("chains/", "").replace(".json", "")
        try:
            data = chain_loader.load(chain_id)
            nodes = chain_loader.get_flat_node_list(chain_id)
        except Exception as exc:
            logger.warning(f"Cannot load chain {chain_ref} while deriving fallback sectors: {exc}")
            continue

        layer_order = {}
        for node_index, node in enumerate(nodes):
            layer_name = str(node.get("layer") or "")
            if layer_name not in layer_order:
                layer_order[layer_name] = len(layer_order)
            layer_index = layer_order[layer_name]
            supplier_count = len(node.get("key_suppliers", []) or [])
            strength = max(1.0, 4.0 - layer_index * 0.55 - node_index * 0.04)
            add_record(node.get("name", ""), f"CHAIN{len(records):03d}", strength, supplier_count)

        root_name = data.get("chain_name") or data.get("root_product") or config.name
        add_record(root_name, f"ROOT_{chain_id[:12].upper()}", 4.5)

    return pd.DataFrame(records)


def _merge_sector_frames(*frames: pd.DataFrame) -> pd.DataFrame:
    """Merge sector seeds, preferring earlier frames while filling configured chain topics."""
    records = []
    seen = set()
    for frame in frames:
        if frame is None or frame.empty:
            continue
        for _, row in frame.iterrows():
            name = str(row.get("sector_name", "")).strip()
            if not name:
                continue
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            records.append(row.to_dict())
    return pd.DataFrame(records)


def _fetch_keyword_derived_sectors(domain_id: str, config) -> pd.DataFrame:
    """Last-resort fallback for brand new domains without usable live/DB chain theme seeds."""
    records = []
    seen = set()
    keywords = list(config.keywords_high or [])[:6] + list(config.keywords_medium or [])[:4]
    if config.name:
        keywords.insert(0, config.name)

    for index, keyword in enumerate(keywords):
        normalized = str(keyword or "").strip()
        if not normalized or normalized.lower() in seen:
            continue
        seen.add(normalized.lower())
        strength = max(1.0, 4.0 - index * 0.25)
        records.append({
            "sector_name": normalized,
            "sector_code": f"KW{index:03d}",
            "pct_change": round(min(5.8, 0.6 + strength * 0.65), 2),
            "total_market_cap": round((30 + strength * 10) * 1e8, 2),
            "turnover_rate": round(2.3 + strength * 0.35, 2),
            "rising_count": max(2, 6 - index // 2),
            "leading_stock": "",
            "leading_stock_pct": round(min(7.5, 1.0 + strength * 0.45), 2),
        })
    return pd.DataFrame(records)



def get_domain_sectors(domain_id: str, config) -> pd.DataFrame:
    """Fetch domain sectors, with live-source fallback before offline bootstrap seeds."""
    live_sectors = pd.DataFrame()
    try:
        live_sectors = fetch_concept_sectors(domain_id, config)
        if not live_sectors.empty:
            live_sectors.attrs["source_quality"] = "akshare_live"
    except Exception as exc:
        logger.warning(f"Live concept-sector fetch failed for {domain_id}: {exc}")

    if live_sectors.empty:
        try:
            live_sectors = _fetch_eastmoney_domain_sectors(domain_id, config)
        except Exception as exc:
            logger.warning(f"EastMoney concept-sector fallback failed for {domain_id}: {exc}")

    chain_fallback = _fetch_chain_derived_sectors(domain_id, config)
    if not chain_fallback.empty:
        logger.warning(f"Using {len(chain_fallback)} chain-derived themes for first-run backfill of {domain_id}")

    if not live_sectors.empty:
        source_quality = str(live_sectors.attrs.get("source_quality") or "live")
        merged = _merge_sector_frames(live_sectors, chain_fallback)
        merged.attrs["source_quality"] = f"{source_quality}+chain" if not chain_fallback.empty else source_quality
        logger.info(f"Using {len(merged)} merged live/configured sectors for {domain_id} via {merged.attrs['source_quality']}")
        return merged

    fallback = _fetch_existing_domain_sectors(domain_id)
    if not fallback.empty:
        merged = _merge_sector_frames(fallback, chain_fallback)
        merged.attrs["source_quality"] = "existing_db+chain" if not chain_fallback.empty else "existing_db"
        logger.warning(f"Using {len(merged)} existing/configured {domain_id} themes as backfill fallback")
        return merged

    if not chain_fallback.empty:
        chain_fallback.attrs["source_quality"] = "chain"
        return chain_fallback

    keyword_fallback = _fetch_keyword_derived_sectors(domain_id, config)
    if not keyword_fallback.empty:
        keyword_fallback.attrs["source_quality"] = "keyword"
        logger.warning(f"Using {len(keyword_fallback)} keyword-derived themes for first-run backfill of {domain_id}")
    return keyword_fallback


def _to_float(value, default=0.0) -> float:
    try:
        if pd.isna(value):
            return default
        return float(str(value).replace("%", "").replace(",", ""))
    except (TypeError, ValueError):
        return default


def generate_mock_daily_sector_data(filtered_sectors: pd.DataFrame, d: date, total_volume: float) -> pd.DataFrame:
    """
    Generate deterministic, slightly varying historical sector data.
    Uses real sector names/codes as anchors and mock day-to-day values for scoring.
    """
    records = []
    for _, row in filtered_sectors.iterrows():
        seed = hash(str(row["sector_name"])) % 10000
        np.random.seed(seed + d.toordinal())

        base_pct = _to_float(row.get("pct_change", 0), 0.0)
        base_turnover = _to_float(row.get("turnover_rate", 3), 3.0)
        base_rising = int(max(0, _to_float(row.get("rising_count", 3), 3.0)))
        base_market_cap = _to_float(row.get("total_market_cap", 0), 0.0)

        pct_change = base_pct + np.random.normal(0, 1.5)
        turnover_rate = max(0.5, base_turnover + np.random.normal(0, 1.0))
        rising_count = max(0, base_rising + int(np.random.normal(0, 2)))
        volume = base_market_cap * turnover_rate / 100 / 1e8 if base_market_cap > 0 else np.random.uniform(5, 50)

        records.append({
            "date": d.isoformat(),
            "theme_name": row["sector_name"],
            "sector_name": row["sector_name"],
            "sector_code": row.get("sector_code", ""),
            "pct_change": round(pct_change, 2),
            "volume": round(volume, 1),
            "volume_ratio": round(volume / max(total_volume, 1) * 100, 2),
            "limit_up_count": int(rising_count),
            "capital_net_flow": 0,
            "leading_stock": str(row.get("leading_stock", "")),
            "leading_pct": _to_float(row.get("leading_stock_pct", 0), 0.0),
        })

    np.random.seed(None)
    return pd.DataFrame(records)


def _ensure_theme_hot_score_source_quality_column(conn) -> None:
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(theme_hot_score)").fetchall()}
    if "source_quality" not in columns:
        conn.execute("ALTER TABLE theme_hot_score ADD COLUMN source_quality VARCHAR(80)")


def backfill(domain_id: str = "ai_hardware", days: int = 30) -> None:
    """Backfill N calendar days of theme_hot_score data for one domain."""
    init_db()
    today = date.today()
    config = load_domain(domain_id)

    logger.info(f"=== Starting {days}-day backfill for {domain_id} ===")
    filtered_sectors = get_domain_sectors(domain_id, config)
    if filtered_sectors.empty:
        logger.error(f"No sectors matched {domain_id}. Check domain keywords or network access.")
        return

    conn = get_conn()
    _ensure_theme_hot_score_source_quality_column(conn)
    source_quality = str(filtered_sectors.attrs.get("source_quality") or "unknown")
    consecutive_by_theme = {}

    for day_offset in range(days - 1, -1, -1):
        d = today - timedelta(days=day_offset)
        ds = d.isoformat()
        logger.info(f"--- Backfilling {ds} (day {days - day_offset}/{days}) ---")

        np.random.seed(d.toordinal() % 10000)
        total_volume = round(8000 + np.random.normal(0, 2000), 1)
        total_limit_up = int(np.random.randint(20, 80))
        total_limit_down = int(np.random.randint(0, 15))
        np.random.seed(None)

        conn.execute("""INSERT OR IGNORE INTO market_snapshot
            (date, total_volume, total_limit_up, total_limit_down, limit_up_broken_rate, north_net_flow,
             source, source_tier, total_volume_unit, quality_status, quality_flags)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (ds, total_volume, total_limit_up, total_limit_down,
             round(np.random.uniform(15, 35), 1) if total_limit_up > 0 else 0,
             round(np.random.normal(0, 20), 1),
             "theme_backfill_synthetic", "synthetic_fill", "100m_cny", "warning", "[\"synthetic_backfill_market_snapshot\"]"))

        sector_df = generate_mock_daily_sector_data(filtered_sectors, d, total_volume)
        logger.info(f"  Generated {len(sector_df)} sector rows")

        try:
            scores = score_all(d, domain_id, sector_df, pd.DataFrame(), pd.DataFrame(), config)
        except Exception as exc:
            logger.error(f"  Scoring failed for {ds}: {exc}")
            continue

        count = 0
        for s in scores:
            consecutive_by_theme[s.theme_name] = consecutive_by_theme.get(s.theme_name, 0) + 1
            conn.execute("""INSERT OR REPLACE INTO theme_hot_score
                (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
                 score_catalyst, score_continuity, lifecycle_stage, consecutive_days, source_quality)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (ds, domain_id, s.theme_name, s.total_score, s.score_limit_up,
                 s.score_capital, s.score_catalyst, s.score_continuity,
                 s.lifecycle_stage, consecutive_by_theme[s.theme_name], source_quality))
            count += 1

        logger.info(f"  Wrote {count} scores to DB")
    conn.commit()
    conn.close()
    completed_followups = complete_followup_tasks(domain_id, task_type="theme_history_backfill", entity_type="theme", note=f"theme history backfill completed ({days} days)")
    logger.info(f"=== Backfill complete for {domain_id}: {days} days of data ===")
    return {"domain_id": domain_id, "days": days, "completed_followups": completed_followups}

def parse_args():
    parser = argparse.ArgumentParser(description="Backfill theme_hot_score history for one domain")
    parser.add_argument("--domain", default="ai_hardware", help="Domain id from config/domains/*.yaml")
    parser.add_argument("--days", type=int, default=30, help="Number of calendar days to backfill")
    return parser.parse_args()

if __name__ == "__main__":
    args = parse_args()
    result = backfill(domain_id=args.domain, days=args.days)
    if result:
        logger.info(f"Follow-up tasks completed: {result.get('completed_followups', 0)}")
