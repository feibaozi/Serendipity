"""Publish an explicit QDC daily scope to a platform-owned SQLite store."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

from app.platform_data.daily_update import run_daily_update


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--symbols', nargs='+', required=True)
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--volume-unit', choices=['shares', 'lots'], required=True)
    parser.add_argument('--amount-unit', choices=['yuan', 'ten_thousand_yuan', 'unconfirmed'], required=True)
    parser.add_argument('--unit-evidence', required=True)
    args = parser.parse_args()
    source, database = args.source_root.resolve(), args.database.resolve()
    if database.is_relative_to(source):
        parser.error('Platform database must be outside the read-only source root')
    if not database.parent.is_dir():
        parser.error('Create and verify the platform destination before publishing')
    result = run_daily_update(dict(symbols=args.symbols, start_date=args.start, end_date=args.end,
        qdc_daily=dict(source_root=source, store_path=database, volume_unit=args.volume_unit,
                       amount_unit=args.amount_unit, unit_evidence=args.unit_evidence)))
    print(json.dumps(dict(database=str(database), **result), ensure_ascii=False))
    if result['status'] != 'succeeded':
        raise SystemExit(1)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
