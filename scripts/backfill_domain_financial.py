"""Backfill financial_data coverage for one configured domain.

Examples:
  python scripts/backfill_domain_financial.py --domain solar_pv
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.domain.domain_loader import load_domain
from core.domain.domain_validator import get_domain_financial_coverage
from core.scheduler.jobs import _sync_financial_data_akshare
from db.connection import init_db
from utils.logger import logger


def _domain_chain_tickers(domain_id: str) -> list[str]:
    config = load_domain(domain_id)
    try:
        from core.chain.chain_loader import get_chain_loader

        loader = get_chain_loader()
    except Exception as exc:
        logger.warning(f"Cannot initialize chain loader for {domain_id}: {exc}")
        return []

    tickers: list[str] = []
    seen: set[str] = set()
    for chain_ref in config.chains or []:
        chain_id = str(chain_ref).replace("chains/", "").replace(".json", "")
        try:
            for code in loader.get_chain_a_share_tickers(chain_id):
                normalized = str(code).strip()
                if normalized and normalized not in seen:
                    seen.add(normalized)
                    tickers.append(normalized)
        except Exception as exc:
            logger.warning(f"Cannot read chain tickers from {chain_ref}: {exc}")
    return tickers


def backfill(domain_id: str) -> dict:
    init_db()
    target_stocks = _domain_chain_tickers(domain_id)
    if not target_stocks:
        logger.warning(f"No chain tickers found for {domain_id}")
        return {
            "domain_id": domain_id,
            "target_stocks": 0,
            "synced_codes": 0,
            "rows_inserted": 0,
            "errors": [],
            "financial_coverage_pct": 0.0,
            "financial_covered_ticker_count": 0,
            "financial_missing_ticker_count": 0,
        }

    logger.info(f"=== Starting domain financial backfill for {domain_id} ({len(target_stocks)} tickers) ===")
    summary = _sync_financial_data_akshare(target_stocks)
    coverage = get_domain_financial_coverage(domain_id, load_domain(domain_id).chains)
    result = {
        "domain_id": domain_id,
        **summary,
        **coverage,
    }
    logger.info(
        f"[FinancialBackfill] {domain_id}: synced={result.get('synced_codes', 0)}/{result.get('target_stocks', 0)} "
        f"rows={result.get('rows_inserted', 0)} coverage={result.get('financial_coverage_pct', 0)}%"
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill financial coverage for one Serendipity domain")
    parser.add_argument("--domain", required=True, help="Domain id, e.g. solar_pv")
    args = parser.parse_args()
    result = backfill(args.domain)
    print(result)


if __name__ == "__main__":
    main()
