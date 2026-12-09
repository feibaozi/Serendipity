"""
Backfill domain graph artifacts and project-chain snapshots.

Examples:
  python scripts/backfill_graph_artifacts.py --domains ai_hardware solar_pv
  python scripts/backfill_graph_artifacts.py --domains solar_pv --all-active-projects
  python scripts/backfill_graph_artifacts.py --project-ids 3 11 12
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.domain.domain_loader import get_domain_loader
from core.graph.domain_graph_backfill import generate_and_persist_domain_graph
from core.graph.project_chain_generator import generate_and_persist_project_chain
from db.connection import get_conn, init_db
from utils.logger import logger


def _load_project_rows(project_ids=None, include_ready=False, domain_ids=None):
    conn = get_conn()
    try:
        where = ["status != 'archived'"]
        params = []
        if project_ids:
            placeholders = ",".join("?" for _ in project_ids)
            where.append(f"id IN ({placeholders})")
            params.extend(project_ids)
        if domain_ids:
            placeholders = ",".join("?" for _ in domain_ids)
            where.append(f"domain_id IN ({placeholders})")
            params.extend(domain_ids)
        if not include_ready:
            where.append("COALESCE(project_chain_id, '') = ''")
        rows = conn.execute(
            f"""
            SELECT id, theme_name, domain_id
            FROM research_projects
            WHERE {' AND '.join(where)}
            ORDER BY domain_id, id DESC
            """,
            tuple(params),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def backfill_domains(domain_ids: list[str]) -> list[dict]:
    results = []
    for domain_id in domain_ids:
        result = generate_and_persist_domain_graph(domain_id, persist_db=True)
        graph = result["graph"]
        subchains = result["subchains"]
        logger.info(
            f"Backfilled domain graph {domain_id}: {len(graph.get('nodes', []))} nodes / {len(graph.get('edges', []))} edges / {len(subchains)} subchains"
        )
        results.append(result)
    return results


def backfill_projects(project_rows: list[dict]) -> list[dict]:
    results = []
    for row in project_rows:
        result = generate_and_persist_project_chain(
            row["theme_name"],
            row["domain_id"],
            project_id=row["id"],
        )
        logger.info(
            f"Backfilled project chain #{row['id']} {row['domain_id']}/{row['theme_name']} -> {result.get('project_chain_id')}"
        )
        results.append({**row, **result})
    return results


def parse_args():
    parser = argparse.ArgumentParser(description="Backfill domain graphs and project chains")
    parser.add_argument("--domains", nargs="*", help="Domain ids to backfill; defaults to all configured domains")
    parser.add_argument("--project-ids", nargs="*", type=int, help="Specific research_projects.id values to backfill")
    parser.add_argument("--all-active-projects", action="store_true", help="Backfill all active research projects, including rows already marked ready")
    parser.add_argument("--skip-projects", action="store_true", help="Only rebuild domain graph artifacts")
    return parser.parse_args()


def main():
    args = parse_args()
    init_db()

    loader = get_domain_loader()
    if args.domains is not None:
        domain_ids = args.domains
    elif args.project_ids:
        domain_ids = []
    else:
        domain_ids = list(loader.load_all().keys())
    if domain_ids:
        backfill_domains(domain_ids)

    if args.skip_projects:
        return

    project_rows = _load_project_rows(project_ids=args.project_ids, include_ready=args.all_active_projects, domain_ids=None if args.project_ids else domain_ids)
    if not project_rows:
        logger.info("No research projects need project-chain backfill")
        return
    backfill_projects(project_rows)


if __name__ == "__main__":
    main()
