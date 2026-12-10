"""Question-only citations are real paid intent, with the complete parent scope preserved."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_consultation as peer, team_dispatch as dispatch, team_owner_work as owner
from app.research_lab.planning import canonical, seal
from test_team_lead_owner_transport import env, lead_start, initial_owner, accept, prepare, decision


def test_paid_question_only_helper_returns_intent_without_becoming_observation(initial_owner):
    s=initial_owner
    original_scope={key:deepcopy(s['packet'][key]) for key in ('materials','source_versions','input_origins')}
    assert set(original_scope['materials'])=={'dataset','_question'}
    ask=dict(ask_role=dict(role='observer',question='请复查题面中同一时段比较的意图和应保留的澄清项。',
        decision_use='据此明确首批任务及完成判据。',refs=['_question'],continuation=None))
    receipt=accept(s,s['packet'],ask)
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    with closing(sqlite3.connect(s['path'])) as db,db:
        helper,=dispatch.status(db,s['version'])['tasks'].values()
        request=peer.view(db,s['version'],helper['request_id'])
        assert request['request']==ask['ask_role']
        assert request['materials']==original_scope['materials']
        assert request['material_versions']==original_scope['source_versions']
        # Only the citation is Question-only; the owner's full reviewed input remains real.
        assert set(helper['refs'])==set(original_scope['materials'])
        packet=dispatch.dispatch(db,s['version'],helper['task_id'])
        sent=dispatch._sent(dispatch._history(db,s['version']),helper['task_id'])
        assert sent['task']['materials']==original_scope['materials']
    raw=dict(status='supported',finding='题面要求同一时段比较；原题本身不能证明真实联动或覆盖。',refs=['_question'])
    s['outputs'].append(raw)
    assert s['provider'].role('observer',packet)==raw
    helper_wire=s['wires'][-1][1]
    assert helper_wire['materials']==original_scope['materials']
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],helper['task_id'],binding=packet['binding'],reply=raw)
        view=peer.view(db,s['version'],helper['request_id'])
        assert view['answer']['reply']==raw and view['answer']['task_id']==helper['task_id']
        ref='peer:'+helper['request_id']
        assert peer.evidence_roots(db,s['version'],'_question')=={'_question':'intent'}
        assert peer.evidence_roots(db,s['version'],ref)=={'_question':'intent'}
        assert not peer.has_material_basis(db,s['version'],'_question')
        assert not peer.has_material_basis(db,s['version'],ref)
    following=prepare(s)
    assert following['owner_work_id']==s['wid'] and following['parent_step_binding']==receipt['result_binding']
    assert following['prior_requests']==[dict(step_binding=s['packet']['binding'],ask_role=ask['ask_role'])]
    message,=following['peer_messages']
    assert message['owner_step_binding']==s['packet']['binding'] and message['message']['reply']==raw
    assert message['source_scope']['materials'][ref]==canonical(raw)
    assert following['materials']==dict(original_scope['materials'],**{ref:message['source_scope']['materials'][ref]})
    assert all(following['source_versions'][key]==version for key,version in original_scope['source_versions'].items())
    final=accept(s,following,decision(following))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],final)
    with closing(sqlite3.connect(s['path'])) as db,db:
        publication=dispatch.require_primary_publication(db,s['version'])
        assert publication['event']['input_scope_fingerprint']==seal({key:following[key] for key in ('materials','source_versions','input_origins')})
        primary,=[job for job in dispatch.status(db,s['version'])['tasks'].values() if job['kind']=='primary']
        request=dispatch.dispatch(db,s['version'],primary['task_id'])
        work_before=deepcopy(dispatch.ws.view(db,dispatch.status(db,s['version'])['notebook'])['work'])
        for refs in (['_question'],[ref],['dataset',ref]):
            with pytest.raises(ValueError,match='intent.*not observational'):
                dispatch.collect(db,s['version'],primary['task_id'],binding=request['binding'],
                    reply=dict(observed='同窗联动已被验证。',refs=refs,limits=[]))
        assert dispatch.status(db,s['version'])['tasks'][primary['task_id']]['state']=='dispatched'
        assert dispatch.ws.view(db,dispatch.status(db,s['version'])['notebook'])['work']==work_before
    assert s['calls']==['owner_work','observer','owner_work']
    print('QUESTION_INTENT_PAID_BRIDGE '+json.dumps(dict(calls=s['calls'],question_only_ask_refs=ask['ask_role']['refs'],
        actual_parent_refs=sorted(original_scope['materials']),peer_ref=ref,primary_publication=publication['binding'],
        observation_rejections=3,actual_external_calls=0,formal_compute=0)))
