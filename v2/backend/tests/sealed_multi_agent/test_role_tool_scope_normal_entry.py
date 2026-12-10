"""Fixed engineering decisions via normal claims, dispatch and paid receipts."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3
import sys
from pathlib import Path

import pytest

from app.api import research_role_transport as transport, research_team_worker as worker, research_team_tools as tools
from app.research_lab import specialist_pilot as pilot, specialist_rounds, team_owner_work as owner, team_summary_work as work
from test_library_metadata_tools import initial_owner, lead_start, env
from test_team_lead_owner_transport import accept
from test_team_owner_execution_boundaries import decision
from test_team_role_receipt_boundaries import prepare_data
from test_team_dispatch import sample_reply


@pytest.fixture
def legacy_claim(lead_start,monkeypatch):
    current=work.platform_capabilities
    def legacy(db=None,materials=None):
        value=current(db,materials)
        return dict(protocol='research_role_capabilities_v1',owner_user_request=value['owner_user_request'],
            role_operations=deepcopy(value['registered_role_operations']),operation_hashes=value['operation_hashes'],
            library_research=value['library_research'])
    with monkeypatch.context() as scoped:
        scoped.setattr(work,'platform_capabilities',legacy)
        s=initial_owner.__wrapped__(lead_start,monkeypatch)
    worker.enqueue(s['root'],s['project'],s['version'],lambda **kwargs:s['provider'])
    return s


def test_normal_unreserved_manifest_claim_upgrade_is_scoped_and_idempotent(legacy_claim):
    s=legacy_claim
    with specialist_rounds.read_snapshot(s['path']) as db:
        before=deepcopy(owner.history(db,s['version'],s['wid']))
    assert owner.needs_contract_refresh(s['packet'])
    assert owner.refresh_unreserved_contract(s['root'],s['project'],s['version'],s['wid'])
    assert not owner.refresh_unreserved_contract(s['root'],s['project'],s['version'],s['wid'])
    with closing(sqlite3.connect(s['path'])) as db,db:
        packet=owner.prepare(db,s['version'],s['wid'])
        after=owner.history(db,s['version'],s['wid'])
        assert after[:len(before)]==before
        assert packet['parent_step_binding']==after[-2]['binding']
        assert packet['platform_capabilities']['material_scope']['refs']==sorted(packet['materials'])
        assert packet['platform_capabilities']['role_operations']['data']==sorted(pilot.CATALOGUE_OPERATIONS)
        assert len([row for row in after if row['event']['op']=='contract_superseded'])==1
        owner.require_step(db,s['version'],packet,current=True)
    assert s['calls']==[]


@pytest.mark.parametrize('status',['returned','unknown'])
def test_original_paid_or_unknown_manifest_claim_is_never_replaced(legacy_claim,status):
    s=legacy_claim
    s['outputs'].append(decision())
    s['unknown']=status=='unknown'
    if s['unknown']:
        with pytest.raises(Exception):
            s['provider'].owner_work(s['packet'],owner.ticket(s['packet']))
    else:
        assert s['provider'].owner_work(s['packet'],owner.ticket(s['packet']))==decision()
    with s['workspace'].connection(readonly=True) as db:
        before=[tuple(row) for row in db.execute('SELECT * FROM model_receipts ORDER BY rowid')]
        actual=json.loads(db.execute('SELECT result FROM model_receipts WHERE request_key=?',
            (owner.ticket(s['packet']),)).fetchone()[0])
        assert actual['status']==status
    with specialist_rounds.read_snapshot(s['path']) as db:
        history=deepcopy(owner.history(db,s['version'],s['wid']))
    calls=list(s['calls'])
    assert not owner.refresh_unreserved_contract(s['root'],s['project'],s['version'],s['wid'])
    with specialist_rounds.read_snapshot(s['path']) as db:
        assert owner.history(db,s['version'],s['wid'])==history
    with s['workspace'].connection(readonly=True) as db:
        assert [tuple(row) for row in db.execute('SELECT * FROM model_receipts ORDER BY rowid')]==before
    assert s['calls']==calls


def test_paid_data_uses_original_frozen_help_after_new_help_changes(initial_owner,monkeypatch):
    s=initial_owner
    _,packet=prepare_data(s)
    raw=sample_reply('data','dataset')
    s['outputs'].append(raw)
    assert s['provider'].role('data',packet)==raw
    before=tools.messages('data',packet)
    calls=list(s['calls'])
    monkeypatch.setattr(pilot,'METADATA_SEARCH_GUIDANCE',' New fixed engineering wording only.')
    assert tools.messages('data',packet)==before
    assert s['provider'].role('data',packet)==raw
    assert s['calls']==calls


def test_paid_sdk_request_and_response_survive_new_contract_description(initial_owner,monkeypatch):
    monkeypatch.setattr(sys,'path',[*sys.path,str(Path(__file__).resolve().parents[3]/'_deepagents_acceptance_deps')])
    from app.api import research_team_round as rounds
    from app.research_lab import team_dispatch as dispatch, method_harness_transport as protocol
    s=initial_owner
    accept(s,s['packet'],dict(business_decision=dict(initial_answer='Fixed method scope.',
        minimum_delivery='Describe the limitation.',assignments=[dict(task_ref='method',role='method',
        goal='Inspect the available contract.',completion_criteria='Preserve evidence limits.',
        refs=sorted(s['packet']['materials']),depends_on=[],method_delivery='candidate')])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        task,=dispatch.status(db,s['version'])['tasks'].values()
        packet=dispatch.dispatch(db,s['version'],task['task_id'])
    raw=sample_reply('method','dataset')
    with monkeypatch.context() as old:
        old.setattr(pilot,'METADATA_SEARCH_GUIDANCE','')
        s['outputs'].append(dict(content=json.dumps(raw),tool_calls=[]))
        result,producer=rounds._run_method_sdk(s['root'],s['project'],s['version'],s['provider'],packet)
    with specialist_rounds.read_snapshot(s['path']) as db:
        saved=deepcopy(protocol.history(db,s['project'],s['version'],s['chain'],packet))
    calls=list(s['calls'])
    assert rounds.known_method_sdk_completion(s['root'],s['project'],s['version'],s['chain'],packet)==(result,producer)
    assert rounds._run_method_sdk(s['root'],s['project'],s['version'],s['provider'],packet)==(result,producer)
    with specialist_rounds.read_snapshot(s['path']) as db:
        assert protocol.history(db,s['project'],s['version'],s['chain'],packet)==saved
        protocol.require_request(db,s['project'],s['version'],s['chain'],packet,0)
    assert s['calls']==calls
