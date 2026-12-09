"""Independent preflight checks; trusted-current unit fixtures are not team decisions."""
from copy import deepcopy
import json

import pytest

from app.research_lab import team_design_handoff as design
from app.research_lab.admission import ASSOCIATION, DESCRIPTION
from app.research_lab.planning import canonical
from app.research_lab.understanding_v2 import method_contract
from test_research_lab_data_registration import commit, e


def current(e, *, execute=False):
    dataset = commit(e)['dataset_id']
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', dataset)
    proposal = dict(evidence_refs=['dataset'], steps=['Registered-sample engineering preflight.'],
        output='A partial design, not a research answer.', stop='Await actual research decisions.', execution=None)
    if execute:
        proposal['execution'] = dict(method_id=DESCRIPTION, symbols='registered_source',
            metric=method_contract(DESCRIPTION)['supported_metric'])
    items = [dict(task_id=role[0]*64, work_id=role[-1]*64, role=role, state='returned', refs=['dataset'],
        assignment=canonical(dict(method_delivery='candidate' if role=='method' else None)),
        reply=dict(refs=['dataset'], limits=[], disposition='design', validation=None)) for role in ('data','method')]
    packet = dict(items=items, pending_peer_updates=[], materials=dict(dataset=json.dumps(
        dict(role_design=True, dispatch_policy='method_validation_v1'))))
    for item in items:
        item['material_scope'] = dict(materials=deepcopy(packet['materials']), source_versions={'dataset':'test-source'})
    reviews = dict(items=[dict(task_id=item['task_id'], outcome='adopt', plan_readiness='ready') for item in items],
        plan_selection=dict(data_task_id=items[0]['task_id'], data_work_id=items[0]['work_id'],
                            method_task_id=items[1]['task_id'], method_work_id=items[1]['work_id']))
    return project, ('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？',packet,reviews,proposal)


def test_missing_operator_still_checks_registered_data_without_admitting_a_method(e, monkeypatch):
    project, value = current(e)
    actual_read = design.read_registration
    reads = []
    def read(*args):
        reads.append(args[1])
        return actual_read(*args)
    monkeypatch.setattr(design, 'read_registration', read)
    monkeypatch.setattr(design, 'read_method_admission', lambda *args: pytest.fail('no selected method'))
    original = deepcopy(value)
    doc, packet, blockers, checks = design._candidate(e.ws.root, project, 'v', 's', value)
    assert doc is packet is None and value == original and len(reads) == 1
    assert 'execution_operator_not_selected' in blockers and 'method_validation_required' in blockers
    assert checks['data_registration']['status'] == 'ready'
    assert checks['execution']['status'] == 'blocked'
    assert checks['method_validation']['status'] == 'blocked'
    assert checks['method_admission'] == dict(status='not_checked', reasons=['method_for_admission_not_selected'])


def test_missing_operator_does_not_hide_missing_data(e, monkeypatch):
    project, value = current(e)
    def unavailable(*args):
        raise FileNotFoundError('controlled missing registration')
    monkeypatch.setattr(design, 'read_registration', unavailable)
    _, _, blockers, checks = design._candidate(e.ws.root, project, 'v', 's', value)
    assert {'execution_operator_not_selected','registered_data_unavailable'} <= set(blockers)
    assert checks['data_registration']['status'] == 'blocked'
    assert checks['method_admission']['status'] == 'not_checked'


def test_compilable_execution_cannot_publish_an_unvalidated_method(e):
    project, value = current(e, execute=True)
    doc, packet, blockers, checks = design._candidate(e.ws.root, project, 'v', 's', value)
    assert doc is packet is None and blockers == ['method_validation_required']
    assert checks['execution']['status'] == checks['method_admission']['status'] == 'ready'
    assert checks['data_registration']['status'] == 'ready'
    with e.ws.connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0


def test_data_review_and_execution_contract_are_independent(e):
    project, value = current(e, execute=True)
    value[2]['items'][0]['plan_readiness'] = 'unknown'
    _, _, blockers, checks = design._candidate(e.ws.root, project, 'v', 's', value)
    assert checks['data_review']['status'] == 'blocked'
    assert checks['execution']['status'] == 'ready'
    assert 'data_and_method_readiness_required' in blockers
    signal = method_contract(ASSOCIATION)
    value[3]['execution'] = dict(method_id=ASSOCIATION, symbols='registered_source',
        signal=dict(signal['supported_signal'], threshold=7), outcome=signal['supported_outcome'],
        decision_time=signal['decision_time'])
    _, _, blockers, checks = design._candidate(e.ws.root, project, 'v', 's', value)
    assert checks['method_admission']['status'] == 'ready'
    assert checks['execution']['status'] == 'blocked'
    assert 'parameters_outside_method_contract' in blockers
