"""A successful scope proof is reusable only in its immutable owned snapshot."""
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import specialist_rounds, team_owner_work as owner
from test_team_lead_owner_work import prepared


def test_action_schema_template_does_not_share_scoped_material_enums(tmp_path):
    with sqlite3.connect(tmp_path/'schema.sqlite') as db:
        work_id, _, _, _ = prepared(db)
        packet = owner.prepare(db, 'v', work_id)
    business = packet['current_business_request']
    first = owner._schema(business, {'first':'value'})
    first['$defs']['TaskProgress']['properties']['evidence_refs']['items']['enum'].append('caller mutation')
    second = owner._schema(business, {'second':'value'})
    assert second['$defs']['TaskProgress']['properties']['evidence_refs']['items']['enum'] == ['second']
    assert second['$defs']['TaskJob']['properties']['refs']['items']['enum'] == ['second']
    assert owner._action_schema(owner._action_model('lead', business)) == owner._action_model('lead', business).model_json_schema()


def test_recursive_public_scope_call_preserves_cycle_detection_and_clears_context(tmp_path, monkeypatch):
    with sqlite3.connect(tmp_path/'cycle.sqlite') as db:
        work_id, _, _, _ = prepared(db)
        packet = owner.prepare(db, 'v', work_id)
        original = owner._require_business_request
        def cyclic(*args, **kwargs):
            return owner.require_input_scope(db, 'v', packet)
        monkeypatch.setattr(owner, '_require_business_request', cyclic)
        with pytest.raises(ValueError, match='cyclic owner input ancestry'):
            owner.require_input_scope(db, 'v', packet)
        assert owner._input_proof_call.get() is None
        monkeypatch.setattr(owner, '_require_business_request', original)
        assert owner.require_input_scope(db, 'v', packet)['materials'] == packet['materials']


def test_exact_snapshot_scope_reuse_rejects_changed_packet_and_does_not_leak_state(tmp_path, monkeypatch):
    path = tmp_path/'owner.sqlite'
    with sqlite3.connect(path) as db:
        work_id, _, _, _ = prepared(db)
        packet = owner.prepare(db, 'v', work_id)
    original = owner._require_business_request
    checks = []
    def checked(*args, **kwargs):
        checks.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(owner, '_require_business_request', checked)
    with specialist_rounds.read_snapshot(path) as db:
        first = owner.require_input_scope(db, 'v', packet)
        count = len(checks)
        first['materials']['catalog'] = 'caller mutation'
        assert owner.require_input_scope(db, 'v', packet)['materials']['catalog'] != 'caller mutation'
        assert len(checks) == count
        changed = deepcopy(packet)
        changed['materials']['catalog'] = 'same identity, altered material'
        with pytest.raises(ValueError, match='changed exact packet'):
            owner.require_input_scope(db, 'v', changed)
    with specialist_rounds.read_snapshot(path) as db:
        assert db.proofs == {}
        owner.require_input_scope(db, 'v', packet)
        assert len(checks) > count
    with sqlite3.connect(path) as db:
        db.execute('BEGIN')
        assert not hasattr(db, 'proofs')
        count = len(checks)
        owner.require_input_scope(db, 'v', packet)
        owner.require_input_scope(db, 'v', packet)
        assert len(checks) >= count+2
