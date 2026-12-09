"""A capability update is anchored to work the lead already adopted."""
from copy import deepcopy
import json
from contextlib import contextmanager

import pytest

from app.api import research_team_tools
from app.research_lab import prototype, team_method_capability_reassessment as reassessment
from app.research_lab.planning import seal


CATALOGUE_REF = 'tool:' + 'a' * 64


def test_api_passes_exact_upgrade_binding(monkeypatch):
    from app.api import research_lab as api
    calls = []
    monkeypatch.setattr(reassessment, 'request', lambda *args, **kwargs: calls.append((args, kwargs)) or {'state': 'recorded'})
    body = api.TeamMethodCapabilityReassessment(review_version='5' * 64, summary_receipt='7' * 64,
        operation='table_query', operator_version='1', upgrade_from='a' * 64)
    assert api.reassess_team_method_capability('project', body) == {'state': 'recorded'}
    assert calls[0][1] == dict(expected_version='5' * 64, expected_summary='7' * 64,
        operation='table_query', operator_version='1', upgrade_from='a' * 64)


def test_api_rejects_non_binding_upgrade():
    from app.api import research_lab as api
    with pytest.raises(ValueError):
        api.TeamMethodCapabilityReassessment(review_version='5' * 64, summary_receipt='7' * 64,
            operation='table_query', operator_version='1', upgrade_from='not-a-binding')


@pytest.fixture
def adopted_method(monkeypatch):
    old = dict(operation='prototype_capabilities', sample_scope='synthetic_only',
               formal_execution_authorized=False, operators=[dict(operation='column_arithmetic', version='1')])
    frozen = json.dumps(old)
    method = dict(role='method', task_id='1' * 64, work_id='2' * 64, state='returned',
                  reply=dict(method_blocked=dict(evidence_refs=[CATALOGUE_REF])),
                  evidence_refs=[CATALOGUE_REF],
                  material_scope=dict(materials={CATALOGUE_REF: frozen}))
    saved = dict(event=dict(summary=dict(next_step='prepare_plan',
                                       plan_selection=dict(method_task_id=method['task_id'],
                                                           method_work_id=method['work_id']),
                                       items=[dict(role='method', task_id=method['task_id'], work_id=method['work_id'],
                                                   outcome='adopt', refs=[CATALOGUE_REF])]),
                            evidence=dict(items=[method])))
    source = dict(value=frozen, role='method', evidence_kind='capability_diagnostic')
    monkeypatch.setattr(research_team_tools, 'validate_source', lambda db, version, ref: source)
    return saved, method, source, old


def test_release_must_be_new_and_exactly_supported(adopted_method):
    saved, method, _, old = adopted_method
    before = deepcopy(saved)
    assert reassessment._previous_catalogue(None, 'review', saved, 'table_query', '1') == dict(
        method_task_id=method['task_id'], method_work_id=method['work_id'],
        previous_catalogue_ref=CATALOGUE_REF, previous_catalogue_hash=seal(old))
    assert saved == before
    release = reassessment._release(prototype.capabilities(), 'table_query', '1')
    assert release == dict(operation='table_query', operator_version='1', executor_version=prototype.EXECUTOR_VERSION,
                           task_tool_versions=True, sample_scope='synthetic_only', formal_execution_authorized=False)
    with pytest.raises(ValueError, match='already present'):
        reassessment._previous_catalogue(None, 'review', saved, 'column_arithmetic', '1')
    with pytest.raises(ValueError, match='unavailable'):
        reassessment._release(prototype.capabilities(), 'rank', '1')


def test_selected_role_historical_proof_not_arbitrary_tool_reference(adopted_method):
    saved, method, source, _ = adopted_method
    source['role'] = 'data'
    with pytest.raises(ValueError, match='exact source'):
        reassessment._previous_catalogue(None, 'review', saved, 'table_query', '1')
    source['role'] = 'method'
    method['reply']['method_blocked']['evidence_refs'] = []
    with pytest.raises(ValueError, match='one adopted prior'):
        reassessment._previous_catalogue(None, 'review', saved, 'table_query', '1')
    method['reply']['method_blocked']['evidence_refs'] = [CATALOGUE_REF]
    saved['event']['summary']['plan_selection']['method_work_id'] = '3' * 64
    with pytest.raises(ValueError, match='exact adopted work'):
        reassessment._previous_catalogue(None, 'review', saved, 'table_query', '1')


def test_event_scope_and_no_execution_grant():
    project, review, chain = 'project', '5' * 64, '6' * 32
    event = dict(op=reassessment.OP, protocol=reassessment.PROTOCOL, project=project, review_version=review,
                 previous_summary_receipt='7' * 64, job_id=seal([project, review, chain, 1]), chain_id=chain,
                 method_task_id='1' * 64, method_work_id='2' * 64, previous_catalogue_ref=CATALOGUE_REF,
                 previous_catalogue_hash='8' * 64, authorized_to_execute=False,
                 release=reassessment._release(prototype.capabilities(), 'table_query', '1'))
    reassessment.validate_event(event, project, review)
    with pytest.raises(ValueError, match='invalid'):
        reassessment.validate_event(dict(event, authorized_to_execute=True), project, review)
    with pytest.raises(ValueError, match='invalid'):
        reassessment.validate_event(event, 'other_project', review)


def described_event():
    project, version, chain = 'project', '5' * 64, '6' * 32
    return dict(op=reassessment.OP, protocol=reassessment.DESCRIBED_PROTOCOL, project=project,
                review_version=version, chain_id=chain, job_id=seal([project, version, chain, 1]),
                previous_summary_receipt='7' * 64, previous_announcement_binding=None,
                method_task_id='1' * 64, method_work_id='2' * 64, previous_catalogue_ref=CATALOGUE_REF,
                previous_catalogue_hash='8' * 64, authorized_to_execute=False,
                release=reassessment._described_release(prototype.capabilities(), 'table_query', '1'))


def test_v2_freezes_complete_semantics_schema_and_metadata_hash():
    event = described_event()
    reassessment.validate_event(event, 'project', '5' * 64)
    release = event['release']
    assert release['descriptor'] == prototype.capabilities()
    assert release['descriptor_hash'] == seal(prototype.capabilities())
    descriptor = release['descriptor']
    assert 'dense_rank' in descriptor['semantics']['table_query']
    assert 'input_1' in descriptor['semantics']['table_query']
    operator, = [op for op in descriptor['operators'] if op['operation'] == 'table_query']
    assert 'query' in operator['input_schema']['properties']
    descriptor['semantics']['table_query'] = 'tampered'
    with pytest.raises(ValueError, match='descriptor'):
        reassessment.validate_event(event, 'project', '5' * 64)


def test_v2_cannot_grant_formal_scope_or_omit_input_contract():
    for change in ('scope', 'schema', 'output'):
        event = described_event()
        descriptor = event['release']['descriptor']
        operator = next(op for op in descriptor['operators'] if op['operation'] == 'table_query')
        if change == 'scope':
            descriptor['formal_execution_authorized'] = True
        elif change == 'schema':
            descriptor.pop('input_schema')
        else:
            operator.pop('output_kind')
        event['release']['descriptor_hash'] = seal(descriptor)
        with pytest.raises(ValueError):
            reassessment.validate_event(event, 'project', '5' * 64)


def test_later_stop_requires_exact_adopted_blocked_method(adopted_method):
    saved, method, _, _ = adopted_method
    event = described_event()
    prior = dict(event=event)
    prior['event'] = dict(event, protocol=reassessment.PROTOCOL,
                          release=reassessment._release(prototype.capabilities(), 'table_query', '1'))
    saved['event']['summary']['next_step'] = 'stop_round'
    saved['event']['summary'].pop('plan_selection')
    proof = reassessment._upgrade_proof(saved, prior, event['release'])
    assert proof['method_work_id'] == method['work_id']
    saved['event']['summary']['items'][0]['outcome'] = 'reject'
    with pytest.raises(ValueError, match='exact still-adopted'):
        reassessment._upgrade_proof(saved, prior, event['release'])
    saved['event']['summary']['items'][0]['outcome'] = 'adopt'
    method['reply']['validation'] = dict(receipt='not-blocked-anymore')
    with pytest.raises(ValueError, match='exact still-adopted'):
        reassessment._upgrade_proof(saved, prior, event['release'])


def test_description_upgrade_requires_actual_new_information(adopted_method):
    saved, _, _, _ = adopted_method
    event = described_event()
    with pytest.raises(ValueError, match='new information'):
        reassessment._upgrade_proof(saved, dict(event=event), event['release'])
    release = reassessment._described_release(prototype.capabilities(), 'column_arithmetic', '1')
    with pytest.raises(ValueError, match='same release'):
        reassessment._upgrade_proof(saved, dict(event=event), release)


def test_v1_current_authority_never_compared_with_v2_schema(monkeypatch):
    from app.api import research_team_worker as worker

    event = described_event()
    event['protocol'] = reassessment.PROTOCOL
    event.pop('previous_announcement_binding')
    event['release'] = reassessment._release(prototype.capabilities(), 'table_query', '1')
    row = dict(binding='9' * 64, event=event)
    monkeypatch.setattr(reassessment, 'require_record', lambda *args: dict(release=event['release']))
    monkeypatch.setattr(worker, '_rows', lambda *args: [dict(chain_id=event['chain_id'], round_number=1)])

    @contextmanager
    def metadata(root):
        yield None

    monkeypatch.setattr(reassessment.dialogue, 'connection', metadata)
    monkeypatch.setattr(reassessment.team_model_authorization, '_scope', lambda *args, **kwargs: None)
    before = deepcopy(row)
    reassessment.require_authority(None, None, 'project', '5' * 64, row, current=True)
    assert row == before
    # A later live schema change does not invalidate historical replay.
    changed = prototype.capabilities()
    changed['version'] = 'later'
    monkeypatch.setattr(prototype, 'capabilities', lambda: changed)
    reassessment.require_authority(None, None, 'project', '5' * 64, row)
    with pytest.raises(ValueError, match='changed before send'):
        reassessment.require_authority(None, None, 'project', '5' * 64, row, current=True)


def test_upgrade_idempotence_and_no_implicit_v1_rewrite(monkeypatch, tmp_path):
    from app.api import research_team_round as review
    path = tmp_path / 'review.sqlite'
    path.touch()
    event = described_event()
    old = dict(event, protocol=reassessment.PROTOCOL,
               release=reassessment._release(prototype.capabilities(), 'table_query', '1'))
    old.pop('previous_announcement_binding')
    prior = dict(binding='a' * 64, event=old)
    history = [prior]
    monkeypatch.setattr(review, 'context', lambda *args: (None, None, '5' * 64, path))
    monkeypatch.setattr(reassessment.dispatch, '_history', lambda *args: history)
    monkeypatch.setattr(reassessment, 'require_authority', lambda *args, **kwargs: None)
    args = dict(expected_version='5' * 64, expected_summary='7' * 64, operation='table_query', operator_version='1')
    assert reassessment.request(None, 'project', **args)['binding'] == prior['binding']
    assert history == [prior]
    upgrade = dict(binding='b' * 64, event=dict(event, previous_announcement_binding=prior['binding']))
    history.append(upgrade)
    assert reassessment.request(None, 'project', upgrade_from=prior['binding'], **args)['binding'] == upgrade['binding']
    assert reassessment.request(None, 'project', **args)['binding'] == upgrade['binding']
    assert len(history) == 2


@pytest.mark.parametrize('same_summary', [True, False])
def test_exact_announcement_replay_and_upgrade_ancestry(monkeypatch, adopted_method, same_summary):
    saved, _, _, old_catalogue = adopted_method
    event = described_event()
    event['previous_catalogue_hash'] = seal(old_catalogue)
    old = dict(event, protocol=reassessment.PROTOCOL,
               release=reassessment._release(prototype.capabilities(), 'table_query', '1'))
    old.pop('previous_announcement_binding')
    seed = dict(binding='d' * 64, event=dict(project='project', op='round_opened'))
    prior = dict(binding='a' * 64, event=old)
    saved['event']['evidence']['round_head'] = seed['binding']
    latest = deepcopy(saved)
    if not same_summary:
        latest['event']['summary']['next_step'] = 'stop_round'
        latest['event']['summary'].pop('plan_selection')
        event['previous_summary_receipt'] = 'e' * 64
        latest['event']['evidence']['round_head'] = prior['binding']
    upgrade = dict(binding='b' * 64, event=dict(event, previous_announcement_binding=prior['binding']))
    history = [seed, prior, upgrade]
    monkeypatch.setattr(reassessment.dispatch, '_history', lambda *args: history)
    monkeypatch.setattr(reassessment.summaries, 'require_owner_summary',
                        lambda db, version, receipt: saved if receipt == '7' * 64 else latest)
    monkeypatch.setattr(reassessment.summaries, '_saved',
                        lambda *args: dict(binding=event['previous_summary_receipt']))
    before = deepcopy(history)
    old_safe = reassessment.require_record(None, '5' * 64, prior)
    assert 'protocol' not in old_safe and 'previous_announcement_binding' not in old_safe
    new_safe = reassessment.require_record(None, '5' * 64, upgrade)
    assert new_safe['previous_announcement_binding'] == prior['binding']
    assert reassessment.pending(None, '5' * 64) == [new_safe]
    assert history == before
    conflict = dict(binding='c' * 64, event=deepcopy(upgrade['event']))
    history.append(conflict)
    with pytest.raises(ValueError, match='already has an upgrade'):
        reassessment.require_record(None, '5' * 64, conflict)
    history.pop()
    upgrade['event']['method_work_id'] = 'c' * 64
    with pytest.raises(ValueError, match='changed the selected method'):
        reassessment.require_record(None, '5' * 64, upgrade)
