"""A system-contract change cannot reask an already attempted initial owner question."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import team_owner_work as owner
from app.research_lab.planning import seal
from test_team_lead_owner_transport import env, lead_start, initial_owner, accept, prepare


@pytest.mark.parametrize('state',['returned_unintaken','returned_intaken','unknown'])
def test_attempted_initial_owner_blocks_new_contract_without_another_grant(initial_owner,monkeypatch,state):
    s=initial_owner
    raw=dict(task_progress=dict(summary='已读原题及已审合成材料。',evidence_refs=['dataset'],
        unresolved='实际覆盖仍缺。',next_action='continue',approach='先核解释边界再请求同事协助。',
        decision_use='明确首批任务及完成判据。',wait_for=None))
    ticket=transport.owner_work_ticket(s['project'],s['version'],s['packet'])
    if state=='returned_intaken':
        accept(s,s['packet'],raw)
        # Existing version remains usable: one accepted step may prepare its next step.
        following=prepare(s)
        assert following['owner_work_id']==s['wid'] and following['parent_step_binding']
    else:
        s['outputs'].append(raw)
        s['unknown']=state=='unknown'
        if s['unknown']:
            with pytest.raises(transport.research_team_round.RoleReceiptPending):
                s['provider'].owner_work(s['packet'],ticket)
        else:
            assert s['provider'].owner_work(s['packet'],ticket)==raw
    assert transport.lead_start_context(s['root'],s['project'],s['version'],s['chain'])['review_version']==s['version']
    with s['workspace'].connection(readonly=True) as db:
        before=list(db.iterdump())
        receipts=[(key,json.loads(result)['status']) for key,result in db.execute('SELECT request_key,result FROM model_receipts')]
    assert receipts==[(ticket,'unknown' if state=='unknown' else 'returned')]
    original=rounds.context
    newer_version=seal([s['version'],'isolated-new-system-contract'])
    def newer(root,project):
        question,materials,_,_=original(root,project)
        return question,materials,newer_version,s['path'].with_name('team-review-'+newer_version+'.sqlite')
    monkeypatch.setattr(rounds,'context',newer)
    print('INITIAL_OWNER_VERSION_GATE '+json.dumps(dict(state=state,ticket=ticket,original_version=s['version'],
        proposed_version=newer_version,existing_calls=s['calls'],second_send_attempted=False)))
    with pytest.raises(transport.LegacyLeadIntakePending):
        transport.lead_start_context(s['root'],s['project'],newer_version,s['chain'])
    with s['workspace'].connection(readonly=True) as db:
        assert list(db.iterdump())==before
    assert s['calls']==['owner_work']
    assert not s['path'].with_name('team-review-'+newer_version+'.sqlite').exists()
