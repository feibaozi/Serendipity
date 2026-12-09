"""Run a read-only Choice Excel add-in probe."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.data_sources.choice_excel_client import ChoiceExcelClient  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Choice Excel probe")
    parser.add_argument("--stock", default="000001.SZ")
    parser.add_argument("--date", default="20260828")
    args = parser.parse_args()

    with ChoiceExcelClient() as client:
        frame = client.query_daily_ohlcv(args.stock, [args.date])
    row = frame.iloc[0].to_dict() if not frame.empty else {}
    print(json.dumps({"ok": True, "rows": len(frame), "row": row}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
