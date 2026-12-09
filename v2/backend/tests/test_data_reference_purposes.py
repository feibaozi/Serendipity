"""Data actors see citation purposes before replying, including self repair."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_team_tools as tools
from app.research_lab import data_reference_purposes as purposes, team_consultation as peers
from app.research_lab import team_dispatch as dispatch, team_primary_repair as repair, team_rejection as rejection
from app.research_lab import specialist_pilot, team_workspace as workspace
from app.research_lab.peer_material_wire_projection import repair_messages
from app.research_lab.planning import canonical
from team_primary_fixture import current_primary
from test_team_dispatch import assignment


@pytest.fixture
def journal(tmp_path, monkeypatch):
    roots = {'catalog': {'catalog': 'declared_metadata'}, '_question': {'_question': 'intent'},
             'tool:observed': {'tool:observed': 'availability_evidence'},
             'tool:metadata': {'tool:metadata': 'material_reference'},
             'peer:metadata': {'HIDDEN_LEAF': 'declared_metadata'}}
    monkeypatch.setattr(peers, 'evidence_roots', lambda db, version, ref: roots[ref])
    monkeypatch.setattr(peers, 'static_evidence_kind', lambda notebook, ref: next(iter(roots[ref].values())), raising=False)
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        setup = current_primary(db, 'v', question='Assess coverage.', materials={'catalog': 'Field directory only.'},
            decision=dict(initial_answer='Check evidence.', minimum_delivery='Report knowns and gaps.',
                          assignments=[assignment('data')]))
        request = dispatch.dispatch(db, 'v', setup['task_ids']['data'])
        yield db, request


def test_new_primary_first_wire_has_purpose_without_rejection(journal):
    db, request = journal
    before = deepcopy(request)
    wire = tools.messages('data', request)
    index = json.loads(wire[1]['content'])['reference_purposes']
    assert index['references']['catalog'] == dict(source_kinds=['declared_metadata'], observation_allowed=False)
    assert index['references']['_question']['observation_allowed'] is False
    assert '不是新增证据' in wire[0]['content']
    assert '没有足够观测依据' in wire[0]['content']
    assert request == before
    # An old frozen dispatch has exactly the old projection, with no new field/text.
    legacy = deepcopy(request)
    legacy.pop('reference_purposes')
    old_wire = tools.messages('data', legacy)
    assert 'reference_purposes' not in json.loads(old_wire[1]['content'])
    assert purposes.INSTRUCTION not in old_wire[0]['content']


def test_tool_continuation_uses_only_exact_consumed_scope(journal, monkeypatch):
    db, request = journal
    sent = dispatch._sent(dispatch._history(db, 'v'), request['task_id'])
    intent = dict(op='library_metadata')
    result = dict(operation='library_metadata', status='available', metadata_only=True)
    result_binding = 'd' * 64
    metadata_ref = tools.source_ref(intent, result_binding)
    original_roots = peers.evidence_roots
    monkeypatch.setattr(peers, 'evidence_roots', lambda db, version, ref:
                        {ref: 'material_reference'} if ref == metadata_ref else original_roots(db, version, ref))
    # The real consumed_sources projection deliberately contains only these two
    # fields; purpose metadata belongs to its registered source, never this map.
    scope = {metadata_ref: dict(value=canonical(result), version='m'),
             'tool:observed': dict(value='Actual qualified observations.', version='o')}
    monkeypatch.setattr(tools, 'consumed_sources', lambda *args, **kwargs: scope)
    packet = tools.completion_packet(db, 'v', sent, 2)
    specialist_pilot._check(packet, 'data', packet['binding'])
    index = packet['reference_purposes']
    assert set(index['references']) == set(sent['task']['materials']) | set(scope)
    assert not index['references'][metadata_ref]['observation_allowed']
    assert index['references']['tool:observed']['observation_allowed']
    history = [dict(ref=metadata_ref, result=result, result_binding=result_binding, request=dict(intent=intent))]
    wire = tools.messages('data', request, history, reply_packet=packet)
    body = json.loads(wire[1]['content'])
    assert body['reference_purposes'] == index
    assert 'tool:unconsumed' not in canonical(wire)
    assert 'reference_purposes' not in sent['task']['materials']


def test_self_repair_shows_index_before_any_observation_rejection(journal, monkeypatch):
    db, request = journal
    raw = dict(invalid_final='A format error, not an observation-basis rejection.')
    dispatch.collect(db, 'v', request['task_id'], binding=request['binding'], error='Fixed format rejection', rejected_reply=raw)
    base = repair.base(db, 'v', request['task_id'], project='local-domain-fixture')
    errors = rejection.safe_primary_errors(base, raw, ValueError('fixed rejection'))
    assert not any(item['rule'] == 'observation_basis' for item in errors['issues'])
    rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=raw, errors=errors,
                     producer=base['origin_producer'], origin=base)
    claim = rejection.prepare(db, 'v', 'primary', base['origin_ticket'], base_request=base, project='local-domain-fixture')
    wire = repair_messages(claim)
    view = json.loads(wire[1]['content'])['evidence']
    assert view['reference_purposes'] == base['reference_purposes']
    assert not view['reference_purposes']['references']['catalog']['observation_allowed']
    assert purposes.INSTRUCTION in wire[0]['content']
    # Later classification changes do not rewrite this frozen origin/claim/wire.
    monkeypatch.setattr(peers, 'evidence_roots', lambda *args: pytest.fail('historical source reclassification'))
    assert repair.require_base(db, 'v', base, current=False) == base
    assert repair_messages(claim) == wire


def test_snapshot_cannot_expose_uncited_roots_or_extend_material_scope(monkeypatch):
    monkeypatch.setattr(peers, 'evidence_roots', lambda *args: {'PRIVATE_NOT_VISIBLE': 'declared_metadata'})
    materials = {'peer:visible': 'Approved opinion.'}
    snapshot = purposes.capture(None, 'v', materials)
    assert 'PRIVATE_NOT_VISIBLE' not in canonical(snapshot)
    assert set(snapshot['references']) == set(materials)
    assert not snapshot['references']['peer:visible']['observation_allowed']
    with pytest.raises(ValueError, match='exact material scope'):
        purposes.require_snapshot(snapshot, dict(materials, extra='Not in frozen scope.'))
    snapshot['references']['peer:visible']['observation_allowed'] = True
    with pytest.raises(ValueError, match='invalid frozen'):
        purposes.require_snapshot(snapshot, materials)


def test_static_capture_uses_one_snapshot_and_prior_index_never_reclassifies(monkeypatch):
    calls = []
    materials = dict(_question='Q', dataset='Declared metadata', research_data='Approved source')
    monkeypatch.setattr(dispatch, 'status', lambda *args: calls.append('status') or dict(notebook='book'))
    monkeypatch.setattr(workspace, 'view', lambda *args: calls.append('notebook') or dict(sources=materials))
    snapshot = purposes.capture(None, 'v', materials)
    assert calls == ['status', 'notebook']
    monkeypatch.setattr(peers, 'static_evidence_kind', lambda *args: pytest.fail('frozen static source reclassified'))
    monkeypatch.setattr(peers, 'evidence_roots', lambda *args: pytest.fail('verified dynamic source revalidated'))
    scope = {'tool:new': dict(value='Known receipt', evidence_kind='availability_evidence')}
    extended = purposes.capture(None, 'v', dict(materials, **{'tool:new': 'Known receipt'}), prior=snapshot, sources=scope)
    assert calls == ['status', 'notebook']
    assert extended['references']['tool:new']['observation_allowed']
    assert extended['references']['dataset'] == snapshot['references']['dataset']


def test_frozen_legacy_repair_retains_original_wire_without_new_index(journal, monkeypatch):
    db, request = journal
    raw = dict(invalid_final='Old frozen format failure')
    dispatch.collect(db, 'v', request['task_id'], binding=request['binding'], error='Fixed format rejection', rejected_reply=raw)
    base = repair.base(db, 'v', request['task_id'], project='local-domain-fixture')
    base.pop('reference_purposes')
    errors = rejection.safe_primary_errors(base, raw, ValueError('fixed rejection'))
    # Freeze through the actual record API with the pre-index builder, then restore
    # today's builder before verifying the historical origin and paid wire.
    current_builder = repair._new_role_origin

    def legacy_builder(*args, **kwargs):
        result = current_builder(*args, **kwargs)
        result.pop('reference_purposes', None)
        return result

    with monkeypatch.context() as older:
        older.setattr(repair, '_new_role_origin', legacy_builder)
        rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=raw, errors=errors,
                         producer=base['origin_producer'], origin=base)
    claim = rejection.prepare(db, 'v', 'primary', base['origin_ticket'], base_request=base, project='local-domain-fixture')
    wire = repair_messages(claim)
    monkeypatch.setattr(purposes, 'capture', lambda *args, **kwargs: pytest.fail('old origin recaptured'))
    assert repair.require_base(db, 'v', base, current=False) == base
    assert repair_messages(claim) == wire
    assert 'reference_purposes' not in json.loads(wire[1]['content'])['evidence']
    assert purposes.INSTRUCTION not in wire[0]['content']
