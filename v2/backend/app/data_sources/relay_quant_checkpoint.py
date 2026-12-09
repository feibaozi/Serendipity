"""Short-lived staging of historical Relay pages; never a formal data source."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from time import time
from zoneinfo import ZoneInfo

from app.db import connection


MAX_AGE_SECONDS = 1800


def checkpoint_path(api_name: str, query: dict, settings: dict, **contract) -> Path | None:
    # A live directory has no immutable source snapshot and cannot be resumed.
    target = query.get('trade_date') or query.get('end_date')
    if api_name == 'stock_basic' or not target:
        return None
    try:
        day = datetime.strptime(str(target).replace('-', ''), '%Y%m%d').date()
    except ValueError:
        return None
    if day >= datetime.now(ZoneInfo('Asia/Shanghai')).date():
        return None
    identity = {
        'api': api_name, 'query': query, 'base_url': settings['base_url'],
        'credential_hash': hashlib.sha256(str(settings['api_key']).encode()).hexdigest(),
        **contract,
    }
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return connection.get_v2_db_path().parent / 'relay_quant_checkpoints' / (digest + '.json')


def load_pages(path: Path | None) -> tuple[float, list[dict]]:
    now = time()
    if path is None or not path.exists():
        return now, []
    try:
        saved = json.loads(path.read_text(encoding='utf-8'))
        started = float(saved['started_at'])
        pages = saved['pages']
        if saved['version'] == 1 and 0 <= now - started <= MAX_AGE_SECONDS and isinstance(pages, list):
            return started, pages
    except (ValueError, KeyError, TypeError, FileNotFoundError):
        pass
    path.unlink(missing_ok=True)
    return now, []


def store_pages(path: Path | None, started: float, pages: list[dict]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    # Remove expired staging files, not business data or completed facts.
    for old in path.parent.glob('*.json'):
        try:
            if time() - old.stat().st_mtime > MAX_AGE_SECONDS:
                old.unlink(missing_ok=True)
        except FileNotFoundError:
            continue
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as out:
            temporary = Path(out.name)
            json.dump({'version': 1, 'started_at': started, 'pages': pages}, out, separators=(',', ':'))
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
