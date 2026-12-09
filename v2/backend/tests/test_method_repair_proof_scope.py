"""Common repair proof lifecycle; lineage leaves are isolated in boundary units."""
from contextlib import closing
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_tools as tools
from app.research_lab import specialist_rounds, team_dispatch as team, team_dispatch_summary as summary
from app.research_lab import team_rejection, team_primary_repair, team_assistance_repair, team_action_repair
from app.research_lab import method_harness_transport as protocol, library_metadata
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import initial_owner, env, accept


@pytest.fixture
def repair_boundary(tmp_path, monkeypatch):
    """Keep the common function real; isolate paid lineage and test scope ownership."""
    path = tmp_path / 'journal.sqlite'
    with sqlite3.connect(path) as db:
        specialist_rounds.initialize(db)
        db.execute('CREATE TABLE writes (value TEXT)')
    seen = []
    state = dict(after_producer=None)

    def check(db, label):
        active = summary._summary_proof_call.get()
        assert db.in_transaction and active is not None and active['db'] is db
        seen.append((label, active))
        return active

    monkeypatch.setattr(transport, '_scope', lambda *args: ('Question', {}, 'version', path))
    monkeypatch.setattr(transport.chain_budget, 'project_status', lambda *args: dict(
        chain=dict(chain_id='chain', team_authorization='approved', root_project='project')))
    monkeypatch.setattr(transport, 'role_repair_ticket', lambda *args: 'ticket')
    monkeypatch.setattr(team_rejection, 'ticket', lambda *args: 'ticket')
    def origin(db, *args, **kwargs):
        check(db, 'origin')
        return ({'private_sent': 'original'}, {'private_failure': 'original'},
                [{'role': 'user', 'content': 'private original wire'}], {'private_tool': 'actual'}, ())

    monkeypatch.setattr(transport, '_role_origin', origin)
    monkeypatch.setattr(team_rejection, 'require_current_claim',
                        lambda db, *args, **kwargs: check(db, 'claim'))

    def require_base(db, *args, current):
        check(db, ('base_current', current))

    for module in (team_primary_repair, team_assistance_repair, team_action_repair):
        monkeypatch.setattr(module, 'require_base', require_base)
    monkeypatch.setattr(team, 'status', lambda *args: dict(tasks={
        'task': dict(request_id='request', task_id='task')}))
    monkeypatch.setattr(transport.consultation, 'require_assignee',
                        lambda *args, **kwargs: dict(origin_kind='ordinary'))

    def producer(db, *args, **kwargs):
        active = check(db, 'producer')
        if state['after_producer'] is not None:
            state['after_producer'](db, active)

    monkeypatch.setattr(transport, '_verify_rejection_producer', producer)

    def prepare(stage='primary', role='data'):
        kind = 'assistance' if stage == 'assistance' else 'primary'
        base = dict(kind=kind, role=role, origin_ticket='origin', task_id='task',
                    request_binding='bound', action_kind='task_progress')
        packet = dict(stage=stage, project='project', version='version', evidence=base,
                      request_binding='origin', rejection_binding='rejected', parent_claim_binding=None)
        record = dict(origin=base, origin_protocol='team_role_origin_v2', claims=[dict(packet=packet, ticket='ticket')],
                      status='claimed', claim=packet, claim_ticket='ticket',
                      rejections=[dict(binding='rejected', claim_binding=None)])
        monkeypatch.setattr(team_rejection, 'replay', lambda *args: record)
        return packet

    def project(db, packet, for_send):
        return transport._role_repair_projection(
            db, tmp_path, 'project', 'version', 'chain', packet['evidence']['role'],
            packet, 'ticket', for_send=for_send)

    return path, prepare, project, seen, state


@pytest.mark.parametrize('stage', ['primary', 'assistance', 'task_action'])
@pytest.mark.parametrize('for_send', [False, True])
def test_common_repair_entry_owns_scope_and_preserves_current_flag(repair_boundary, stage, for_send):
    path, prepare, project, seen, _ = repair_boundary
    packet = prepare(stage)
    with closing(sqlite3.connect(path)) as db:
        assert not db.in_transaction
        assert project(db, packet, for_send).packet == packet
        assert not db.in_transaction
    assert len(seen) == 4 and all(item[1] is seen[0][1] for item in seen)
    assert ('base_current', for_send) in [item[0] for item in seen]
    assert summary._summary_proof_call.get() is None


def test_sdk_preparation_uses_the_real_common_repair_entry(repair_boundary, monkeypatch):
    path, prepare, _, seen, _ = repair_boundary
    claim = prepare(role='method')
    provider = transport._Provider(path.parent, 'project', 'version', 'chain', 'owner', {}, True)

    class PreparationChecked(Exception):
        pass

    def stop_before_sdk_request(project, projected):
        assert projected == claim and seen[-1][0] == 'producer'
        raise PreparationChecked

    monkeypatch.setattr(protocol, 'repair_context', stop_before_sdk_request)
    with pytest.raises(PreparationChecked):
        provider.method_harness_call(
            dict(task_id='task', binding='bound'), 0, [], [],
            verify_workspace_result=lambda *args: None, repair_claim=claim)


def test_common_repair_entry_joins_outer_scope_and_preserves_borrowed_transaction(repair_boundary):
    path, prepare, project, seen, _ = repair_boundary
    packet = prepare()
    with closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO writes VALUES ('earlier')")
        with summary.proof_scope(db) as outer:
            assert project(db, packet, False).packet == packet
            assert project(db, packet, True).packet == packet
            assert all(item[1] is outer for item in seen)
            assert db.in_transaction
        assert db.in_transaction
        db.commit()
        assert db.execute('SELECT value FROM writes').fetchall() == [('earlier',)]


def test_common_repair_metadata_exit_failure_preserves_earlier_work(repair_boundary, monkeypatch):
    path, prepare, project, _, state = repair_boundary
    packet = prepare()
    monkeypatch.setattr(library_metadata, '_source_root', lambda: path.parent)

    def reject_metadata(result):
        raise ValueError('fixed metadata changed at outer exit')

    monkeypatch.setattr(library_metadata, 'verify', reject_metadata)

    def pending(db, active):
        active['metadata_results']['one'] = (path.parent, dict(status='available'))
        active['memo']['unverified'] = True
        db.execute("INSERT INTO writes VALUES ('unverified')")

    state['after_producer'] = pending
    with closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO writes VALUES ('earlier')")
        with pytest.raises(ValueError, match='metadata changed'):
            project(db, packet, True)
        assert db.in_transaction
        db.commit()
        assert db.execute('SELECT value FROM writes').fetchall() == [('earlier',)]
    assert summary._summary_proof_call.get() is None


def test_confirmed_owner_material_lookup_shares_both_input_proofs(initial_owner,monkeypatch):
    s=initial_owner
    accept(s,s['packet'],dict(business_decision=dict(initial_answer='Find materials.',minimum_delivery='Evidence and limits.',assignments=[dict(role='data',goal='Review metadata.',completion_criteria='Report actual evidence and limits.')])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        task,=team.status(db,s['version'])['tasks'].values()
        request=team.dispatch(db,s['version'],task['task_id'])
    actual=team.require_input_scope;scopes=[]
    def checked(db,*a,**k):
        active=summary._summary_proof_call.get()
        assert active is not None and active['db'] is db,'material lookup siblings lack shared proof scope'
        scopes.append(active)
        return actual(db,*a,**k)
    monkeypatch.setattr(team,'require_input_scope',checked)
    with closing(sqlite3.connect(s['path'])) as db:
        result=tools._material_lookup_result(db,s['version'],task['task_id'],request['binding'],'dataset')
        assert not db.in_transaction
    assert result['status']=='available' and result['original_ref']=='dataset'
    assert len(scopes)==2 and scopes[0] is scopes[1]
