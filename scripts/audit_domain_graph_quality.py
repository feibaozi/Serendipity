"""Audit graph quality across all configured domains."""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.domain.domain_audit import serialize_validation_report
from core.domain.domain_validator import DomainValidator


def parse_args():
    parser = argparse.ArgumentParser(description="Audit domain graph quality")
    parser.add_argument("--domains", nargs="*", help="Specific domain ids to audit")
    parser.add_argument("--include-data", action="store_true", help="Include runtime table coverage checks")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text")
    return parser.parse_args()


def main():
    args = parse_args()
    validator = DomainValidator(include_data=args.include_data)
    if args.domains:
        reports = {domain_id: validator.validate_domain(domain_id) for domain_id in args.domains}
    else:
        reports = validator.validate_all()

    payload = [serialize_validation_report(report) for _, report in sorted(reports.items())]
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    for item in payload:
        metrics = item["metrics"]
        status = "ERR" if item["error_count"] else "WARN" if item["warning_count"] else "OK"
        print(
            f"{status} {item['domain_id']} | nodes={metrics.get('chain_node_count', 0)} | "
            f"depth={metrics.get('chain_max_depth', 0)} | branches={metrics.get('chain_max_top_level_branch_count', 0)} | "
            f"granularity_issues={metrics.get('chain_granularity_issue_count', 0)} | warnings={item['warning_count']}"
        )
        for issue in item["issues"][:5]:
            detail = f" | {issue['detail']}" if issue["detail"] else ""
            print(f"  - [{issue['severity']}/{issue['category']}] {issue['message']}{detail}")


if __name__ == "__main__":
    main()
