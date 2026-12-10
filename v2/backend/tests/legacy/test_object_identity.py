import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from app.db import connection
from app.object_graph.identity import identity_fingerprint
from app.object_graph.models import ObjectDraft
from app.object_graph.repository import create_object, get_object


def draft(**changes):
    body = {
        'kind': 'product_technology', 'name': 'HBM',
        'definition': 'High bandwidth stacked DRAM',
        'identity': {'definition': 'stacked_dram', 'scope': 'high_bandwidth_memory'},
        'aliases': ['High Bandwidth Memory'],
        'evidence': [{'source_kind': 'user_confirmation', 'source_ref': 'fixture/definition',
                      'statement': 'The supplied definition identifies this product.'}],
    }
    return ObjectDraft.model_validate(body | changes)


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / 'objects.db'
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: path)
    return path


def test_names_and_aliases_are_not_identity(database):
    first = create_object(draft())
    other_name = create_object(draft(name='High bandwidth memory', aliases=['HBM']))
    assert first['created'] is True and other_name['created'] is False
    assert first['object']['object_id'] == other_name['object']['object_id']
    assert get_object(first['object']['object_id'])['name'] == 'HBM'
    assert 'High bandwidth memory' in other_name['object']['aliases']


def test_same_name_different_definition_and_parent_child_are_not_merged(database):
    first = create_object(draft())['object']
    dram = create_object(draft(identity={'definition': 'dram', 'scope': 'all_dram'}))['object']
    other_scope = create_object(draft(identity={'definition': 'stacked_dram', 'scope': 'server_only'}))['object']
    assert len({o['object_id'] for o in (first, dram, other_scope)}) == 3


def test_identity_uses_normalized_attributes_not_dict_order():
    assert identity_fingerprint(draft()) == identity_fingerprint(draft(identity={
        'scope': ' HIGH_BANDWIDTH_MEMORY ', 'definition': 'STACKED_DRAM'}))


@pytest.mark.parametrize('changes', [
    {'name': '   '}, {'definition': ' '}, {'evidence': []},
    {'identity': {'definition': 'stacked_dram'}},
    {'identity': {'definition': 'stacked_dram', 'scope': 'x', 'unknown': 'x'}},
    {'identity': {'definition': 2, 'scope': 'x'}},
    {'kind': 'made_up_object'}, {'aliases': [' ']},
])
def test_object_admission_rejects_undefined_or_incomplete_identity(changes):
    with pytest.raises(ValidationError):
        draft(**changes)


def test_global_asset_identity_includes_market_and_instrument(database):
    identity = {'market': 'US', 'instrument_type': 'bond', 'instrument_code': 'UST10Y', 'currency': 'USD'}
    first = create_object(draft(kind='financial_asset', identity=identity))['object']
    other = create_object(draft(kind='financial_asset', identity=identity | {'instrument_code': 'UST30Y'}))['object']
    assert first['object_id'] != other['object_id']


def test_concurrent_registration_has_one_canonical_object(database):
    connection.init_db()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: create_object(draft()), range(8)))
    assert sum(r['created'] for r in results) == 1
    assert len({r['object']['object_id'] for r in results}) == 1


def test_object_sources_are_preserved_and_missing_id_is_not_invented(database):
    obj = create_object(draft())['object']
    assert obj['evidence'][0]['source_ref'] == 'fixture/definition'
    assert obj['identity']['scope'] == 'high_bandwidth_memory'
    assert get_object('obj_not_registered') is None
    with connection.get_conn() as conn:
        assert json.loads(conn.execute('SELECT evidence_json FROM standard_object_v2').fetchone()[0]) == obj['evidence']


def test_reusing_identity_accumulates_evidence_without_replacing_definition(database):
    original = create_object(draft())['object']
    extra = {'source_kind': 'domain_config', 'source_ref': 'fixture/another-domain',
             'statement': 'Another research view identifies the same object.'}
    reused = create_object(draft(definition='Another description', evidence=[extra]))['object']
    assert reused['object_id'] == original['object_id']
    assert reused['definition'] == original['definition']
    assert len(reused['evidence']) == 2
    assert len(create_object(draft(evidence=[extra]))['object']['evidence']) == 2
