from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "v2" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.data_sources.audit import persist_audit_run, recommended_config_with_recent_success, run_audit, write_audit_artifacts
from app.data_sources.models import AuditCategory
from app.data_sources.probes import placeholder_probe


def parse_categories(values: list[str] | None) -> list[AuditCategory] | None:
    if not values:
        return None
    categories: list[AuditCategory] = []
    for value in values:
        try:
            categories.append(AuditCategory(value))
        except ValueError as exc:
            valid = ", ".join(item.value for item in AuditCategory)
            raise SystemExit(f"Unknown category '{value}'. Valid values: {valid}") from exc
    return categories


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Serendipity V2 data-source audit.")
    parser.add_argument("--all", action="store_true", help="Audit all configured probe scaffolds.")
    parser.add_argument("--category", action="append", help="Audit one category; may be repeated.")
    parser.add_argument("--write-config", action="store_true", help="Write recommended data-source config JSON.")
    parser.add_argument("--no-db", action="store_true", help="Do not persist audit output to the V2 database.")
    parser.add_argument("--scaffold", action="store_true", help="Use non-network scaffold probes for structure checks.")
    parser.add_argument("--mode", choices=["fast", "full"], default="full", help="Audit mode. fast runs low-latency core probes; full runs every probe.")
    parser.add_argument("--fast", action="store_true", help="Shortcut for --mode fast.")
    args = parser.parse_args()

    categories = None if args.all else parse_categories(args.category)
    mode = "fast" if args.fast else args.mode
    result = run_audit(categories=categories, probe_fn=placeholder_probe if args.scaffold else None, mode=mode)
    if not args.no_db:
        persist_audit_run(result)
    output_dir = write_audit_artifacts(result)

    if args.write_config:
        config_path = output_dir / "recommended_data_sources.json"
        config_path.write_text(json.dumps(recommended_config_with_recent_success(result), ensure_ascii=True, indent=2), encoding="utf-8")

    print(json.dumps({"run_id": result.run_id, "status": result.overall_status, "output_dir": str(output_dir), "summary": result.summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
