"""A published primary SDK stall is a lead decision source, never a main reply."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import pytest
sys.path.append(str(Path(__file__).resolve().parents[3]/'_deepagents_acceptance_deps'))
from app.api import research_team_round as rounds, research_role_transport as transport, research_team_worker as worker
from app.research_lab import team_dispatch as dispatch,team_stalled_review as stalled,team_stalled_work as work,team_owner_work as owner,team_research_rounds as research_rounds
from test_library_metadata_tools import initial_owner,lead_start,env
from test_team_lead_owner_transport import accept


@pytest.mark.parametrize('resolution',['stop','replace','supplement'])
def test_published_sdk_format_stall_prepares_owner_without_formal_reply(initial_owner,monkeypatch,resolution):
    s=initial_owner
    accept(s,s['packet'],dict(business_decision=dict(initial_answer='Inspect synthetic capabilities.',minimum_delivery='Scoped evidence.',
        assignments=[dict(task_ref='method',role='method',goal='Inspect tools.',completion_criteria='Explain limits.',
            refs=sorted(s['packet']['materials']),depends_on=[],method_delivery='candidate')])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        publication=dispatch.require_primary_publication(db,s['version'])
        research_rounds.publish(db,s['version'],s['project'],publication['binding'])
        task,=dispatch.status(db,s['version'])['tasks'].values()
        packet=dispatch.dispatch(db,s['version'],task['task_id'])
    actual_send=transport.model_channel.send_once
    calls=[]
    def invalid(route,messages,output,*,before_send,build_messages,**kwargs):
        before_send();calls.append(build_messages.__self__.purpose)
        return dict(content='{"broken":',finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',invalid)
    with pytest.raises(rounds.MethodFormatStalled):
        rounds._run_method_sdk(s['root'],s['project'],s['version'],s['provider'],packet)
    assert len(calls)==2
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],task['task_id'],binding=packet['binding'],error='SDK format no progress: invalid_json')
        source,=stalled.pending_sources(db,s['version'])
        assert source['stage']=='method_format'
        family=stalled._family(db,s['version'],source)
        transport._verify_method_format_terminal(db,s['root'],s['project'],s['version'],s['chain'],family)
        original=research_rounds.rounds(db,s['version'],s['project'])
        current=list(original.values())[-1]
        assert not current['ready_binding'] and not current['replies']
        episode=work.select_episode(db,s['version'],s['project'],source,legacy_debt=[])
        wid=owner.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        claim=owner.prepare(db,s['version'],wid)
        assert claim['stage_origin']['stage']=='stalled_review'
        db.commit()
        s['provider']._projected('owner_work',claim,claim=owner.ticket(claim))
        assert research_rounds.rounds(db,s['version'],s['project'])==original
        assert len(calls)==2
        with pytest.raises(ValueError):
            stalled._family(db,s['version'],dict(source,terminal_result_binding='0'*64))

    # Resume the same queued work through its normal worker, with fixed lead decisions.
    monkeypatch.setattr(transport.model_channel,'send_once',actual_send)
    actual_owner=s['provider'].owner_work
    phases=[]
    def lead(packet,ticket):
        stage=packet['stage_origin']['stage'];phases.append(stage)
        if stage=='stalled_review':
            decision=dict(action='stop_affected',reason='Stop this format-blocked branch and report the remaining gap.',affected_task_ids=[task['task_id']])
            if resolution=='supplement' and phases.count('stalled_review')==1:
                s['outputs'].append(dict(assign_work=dict(reason='Check an independent evidence gap before deciding the stalled branch.',
                    tasks=[dict(task_ref='additional-data',role='data',goal='Inspect the assigned synthetic evidence.',
                        completion_criteria='Explain the evidence boundary.',refs=sorted(packet['materials']),depends_on=[],method_delivery=None)],
                    continuation=None)))
                return actual_owner(packet,ticket)
            if resolution=='replace':
                decision=dict(action='replace_task',reason='Use a different bounded delivery after formatting stalled.',
                    new_task=dict(role='method',goal='Explain bounded method limits without another tool definition.',
                        completion_criteria='Return a scoped candidate opinion.',refs=sorted(packet['materials']),depends_on=[],
                        approach='Return a candidate explanation using existing evidence rather than retrying the same tool JSON.',
                        decision_use='Let the lead decide whether more method work is justified.',method_delivery='candidate'),redirects=[])
        elif stage=='summary':
            from test_team_dispatch_summary import answer
            evidence=packet['current_business_request']['evidence']
            assert (evidence['review_scope'].get('mode')=='incomplete_resolution')==(resolution!='replace')
            decision=answer(evidence,'stop_round')
        else:raise AssertionError(stage)
        s['outputs'].append(dict(business_decision=decision))
        return actual_owner(packet,ticket)
    def fixed_successor(route,messages,output,*,before_send,build_messages,**kwargs):
        if build_messages.__self__.purpose=='precompute_team:method_harness':
            before_send()
            import json
            from test_team_dispatch import sample_reply
            reply=sample_reply('method','_question')
            reply['disposition']='design'
            reply['research_design']=dict(evidence_refs=['dataset'],steps=['Describe the bounded candidate scope.'],
                output='A candidate opinion without formal computation.',stop='Await evidence before recommending execution.',execution=None)
            return dict(content=json.dumps(reply),tool_calls=None,
                provider_message=dict(role='assistant',content=json.dumps(reply)),finish_reason='stop',usage=None)
        return actual_send(route,messages,output,before_send=before_send,build_messages=build_messages,**kwargs)
    monkeypatch.setattr(transport.model_channel,'send_once',fixed_successor)
    monkeypatch.setattr(s['provider'],'owner_work',lead)
    actual_role=s['provider'].role
    def fixed_data(role,packet):
        from test_team_dispatch import sample_reply
        assert resolution=='supplement' and role=='data'
        s['outputs'].append(sample_reply('data','dataset'))
        return actual_role(role,packet)
    monkeypatch.setattr(s['provider'],'role',fixed_data)
    from test_research_lab_dialogue_u2 import ROUTE
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'team_provider',lambda *a,**kw:s['provider'])
    job=worker.enqueue(s['root'],s['project'],s['version'],lambda **kw:s['provider'])
    assert worker.consume_one(s['root'],job_id=job.job_id)
    final,=worker.jobs(s['root'],s['project'])
    assert final.state=='completed',final.model_dump()
    assert phases==(['stalled_review','stalled_review','summary'] if resolution=='supplement' else ['stalled_review','summary'])
    with closing(sqlite3.connect(s['path'])) as db:
        assert db.execute('PRAGMA journal_mode').fetchone()[0]=='wal'
        current=list(research_rounds.rounds(db,s['version'],s['project']).values())[-1]
        if resolution!='replace':
            assert current['ready_binding'] is None and current['review'] is None
            assert current['resolution_review']['phase']=='applied'
            assert current['unreceived_task_ids']==[task['task_id']]
            if resolution=='supplement':
                assert len(current['task_ids'])==2 and len(current['replies'])==1
                assert len(current['assignment_attachments'])==1
        else:
            assert current['ready_binding'] and current['review']['phase']=='applied'
            assert not current['unreceived_task_ids'] and task['task_id'] not in current['task_ids']
            assert current['resolution_review'] is None
    assert len(calls)==2
