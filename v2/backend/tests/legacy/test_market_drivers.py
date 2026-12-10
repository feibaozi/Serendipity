import copy
from importlib import import_module, util
from pathlib import Path

import pytest

from app.db import connection
from app.object_graph.identity import identity_fingerprint


def module():
    return import_module('app.object_graph.market_drivers')


def test_driver_contract_exists():
    assert util.find_spec('app.object_graph.market_drivers') is not None


def test_catalog_covers_six_groups_without_confusing_tenors():
    catalog = module().load_catalog()
    assert len(catalog.drivers) == 13
    assert len({d.category for d in catalog.drivers}) == 6
    by_key = {d.key: d for d in catalog.drivers}
    assert by_key['us_10y'].object.identity['tenor'] == '10Y'
    assert by_key['us_30y'].object.identity['tenor'] == '30Y'
    assert identity_fingerprint(by_key['us_10y'].object) != identity_fingerprint(by_key['us_30y'].object)
    assert 'CPIAUCSL' == by_key['us_cpi'].object.identity['series_code']
    assert all(d.mechanisms and d.boundaries and d.object.evidence for d in catalog.drivers)


@pytest.mark.parametrize('change', ['duplicate_key', 'duplicate_identity', 'missing_evidence', 'score'])
def test_catalog_rejects_invalid_identity_or_investment_weight(change):
    data = module().load_catalog().model_dump()
    if change == 'duplicate_key':
        data['drivers'][1]['key'] = data['drivers'][0]['key']
    elif change == 'duplicate_identity':
        data['drivers'][1]['object'] = copy.deepcopy(data['drivers'][0]['object'])
    elif change == 'missing_evidence':
        data['drivers'][0]['object']['evidence'] = []
    else:
        data['drivers'][0]['score'] = 100
    with pytest.raises(ValueError):
        module().DriverCatalog.model_validate(data)


def test_registry_reuses_canonical_identity_without_creating_domains(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'drivers.db')
    connection.init_db()
    catalog = module().load_catalog()
    conn = connection.get_conn()
    try:
        conn.execute('BEGIN IMMEDIATE')
        first = module().register_catalog(conn, catalog)
        conn.commit()
        conn.execute('BEGIN IMMEDIATE')
        second = module().register_catalog(conn, catalog)
        conn.commit()
        assert first == second
        assert len(set(first.values())) == 13
        assert conn.execute('SELECT COUNT(*) FROM standard_object_v2').fetchone()[0] == 13
        assert conn.execute('SELECT COUNT(*) FROM domain_node_binding_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_catalog_is_explicit_local_file():
    path = Path(__file__).resolve().parents[3] / 'config/market_drivers.yaml'
    assert path.is_file()
