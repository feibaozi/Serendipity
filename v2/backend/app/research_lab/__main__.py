"""Explicit local CLI; no default DB or automatic processing."""
import argparse
import json
from pathlib import Path
from .execution import execute, read_attempt, request_cancel, reuse_receipt


def main():
    parser = argparse.ArgumentParser(description='Independent fixed daily association research')
    sub = parser.add_subparsers(dest='action', required=True)
    run = sub.add_parser('run')
    run.add_argument('--snapshot', required=True, type=Path)
    run.add_argument('--spec', required=True, type=Path)
    run.add_argument('--output', required=True, type=Path)
    for name in ('status','cancel'):
        sub.add_parser(name).add_argument('directory', type=Path)
    reuse = sub.add_parser('reuse-receipt')
    reuse.add_argument('--source', required=True, type=Path)
    reuse.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.action == 'run':
        result = execute(args.snapshot, json.loads(args.spec.read_text(encoding='utf-8')), args.output)
    elif args.action == 'reuse-receipt': result = reuse_receipt(args.source, args.output)
    elif args.action == 'cancel': result = request_cancel(args.directory)
    else: result = read_attempt(args.directory)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result['status'] == 'failed' else 0


if __name__ == '__main__': raise SystemExit(main())
