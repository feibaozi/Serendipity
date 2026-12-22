from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
backend_root_str = str(BACKEND_ROOT)
if backend_root_str in sys.path:
    sys.path.remove(backend_root_str)
sys.path.insert(0, backend_root_str)

LEGACY_TESTS_ROOT = str(Path(__file__).resolve().parent / "legacy")
if LEGACY_TESTS_ROOT not in sys.path:
    sys.path.append(LEGACY_TESTS_ROOT)

loaded_app = sys.modules.get("app")
if loaded_app is not None:
    loaded_file = getattr(loaded_app, "__file__", "") or ""
    if backend_root_str not in loaded_file:
        del sys.modules["app"]


@pytest.fixture(autouse=True)
def isolated_v2_database(tmp_path, monkeypatch):
    """Tests must never open the developer's active V2 database or live DPAPI LLM secrets by default."""
    from app.db import connection
    from app.llm.profile_store import clear_profile_store_cache

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "isolated-v2.db")
    monkeypatch.setenv("SERENDIPITY_LLM_PROFILES_PATH", str(tmp_path / ".secrets" / "llm_profiles.dpapi.json"))
    clear_profile_store_cache()


@pytest.fixture
def creation_stock_registry(isolated_v2_database):
    import json
    from app.data_history.stock_basic import upsert_stock_basic_records
    from test_domain_configuration import _draft

    chain = json.loads(_draft()[1])
    upsert_stock_basic_records([
        {'stock_code': node['a_share_tickers'][0], 'ts_code': node['a_share_tickers'][0] + '.SZ',
         'stock_name': node['stocks']['a_share'][0], 'exchange': 'SZSE'}
        for node in chain['layers'][2]['nodes']
    ], source_id='fixture', fetched_at='2026-10-25')
