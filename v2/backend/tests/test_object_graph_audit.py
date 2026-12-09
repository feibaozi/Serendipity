import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest
import yaml


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/audit_object_graph_inputs.py'
spec = importlib.util.spec_from_file_location('object_input_audit', SCRIPT)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def test_inventory_does_not_initialize_or_write_database_or_infer_same_name(tmp_path):
    for directory in ('config/domains', 'config/chains', 'v2/backend/app', 'v2/frontend/src'):
        (tmp_path / directory).mkdir(parents=True)
    for name in ('alpha', 'beta'):
        (tmp_path / f'config/domains/{name}.yaml').write_text(yaml.safe_dump({
            'domain': {'id': name}, 'chains': [f'chains/{name}.json']}), encoding='utf-8')
        (tmp_path / f'config/chains/{name}.json').write_text(json.dumps({
            'layers': [{'layer': 0, 'nodes': [{'id': 'same_name', 'name': 'Memory', 'parent': None}]}]}), encoding='utf-8')
    database = tmp_path / 'source.db'
    with sqlite3.connect(database) as conn:
        conn.execute('CREATE TABLE stock_basic_v2(stock_code TEXT,stock_name TEXT)')
        conn.execute("INSERT INTO stock_basic_v2 VALUES ('123456','Example')")
    before = database.read_bytes()
    report = audit.inventory(tmp_path, database)
    assert database.read_bytes() == before
    assert report['summary']['domains'] == 2 and report['summary']['nodes'] == 2
    assert len(report['same_name_candidates_not_identity_decisions']) == 1
    assert not report['deletion_authorized']
    assert all('same_object' not in node for node in report['nodes'])
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [('stock_basic_v2',)]


def test_audit_refuses_missing_database_instead_of_creating_it(tmp_path):
    database = tmp_path / 'does_not_exist.db'
    with pytest.raises(sqlite3.OperationalError):
        audit.inventory(tmp_path, database)
    assert not database.exists()
