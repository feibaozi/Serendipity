"""Late messages require a paid lead disposition, with exact old/new work lineage."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_workspace as workspace
from app.research_lab import team_assistance_repair as assistance, team_consultation as peer, team_dispatch_summary as summary
from app.research_lab import team_rejection as rejection
from app.research_lab.planning import seal
from test_team_assistance_repair import setup, GOOD
from test_team_dispatch import sample_reply, assignment
from test_team_dispatch_summary import answer


def late_message(db, *, before_collect=False):
    request,_,_,_,repair,producer = setup(db)
    parent = dispatch.dispatch(db,'v','data')
    if before_collect:
        assistance.receive(db,'v',request['task_id'],packet=repair,raw=GOOD,producer=producer)
    dispatch.collect(db,'v','data',binding=parent['binding'],reply=sample_reply('data'))
    old = dispatch.status(db,'v')['tasks']['data']['work_id']
    if not before_collect:
        assistance.receive(db,'v',request['task_id'],packet=repair,raw=GOOD,producer=producer)
    message = peer.view(db,'v',request['request_id'])['answer']
    source = dict(task_id='data',old_work_id=old,request_binding=parent['binding'],
        updates=[dict(request_id=request['request_id'],message_id=message['message_id'])])
    return source,request,message


@pytest.mark.parametrize('before_collect',[False,True])
def test_pending_comes_from_work_input_message_difference_not_only_returned_flag(tmp_path,before_collect):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        source,_,_ = late_message(db,before_collect=before_collect)
        assert dispatch.pending_peer_updates(db,'v')==[source]
        evidence = summary.preview(db,'v')
        with pytest.raises(ValueError,match='peer|message|update'):
            summary.submit(db,'v',binding=evidence['binding'],reply=answer(evidence,'wait_material'))


def test_owner_requested_actual_role_revision_and_targeted_acceptance_preserve_old_work(tmp_path):
    from app.research_lab import team_peer_update_review as review

    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        source,request,message = late_message(db)
        state = dispatch.status(db,'v')
        old_work = deepcopy(workspace.view(db,state['notebook'])['work'][source['old_work_id']])
        initial = review.prepare(db,'v',source,'fixture')
        decision = dict(action='request_revision',reason='同事已补回合法依据，需原作者核原限制是否仍成立。',
            focus='核对新回信与原覆盖限制，保留没有实际覆盖证明的部分。',
            decision_use='决定原阶段成果应修改还是保留。',refs=sorted(set(initial['materials'])-{'_question'}))
        producer = dict(slot='review_peer_update',ticket=review.ticket(initial),wire_hash=seal(initial))
        result = review.receive(db,'v',source,binding=initial['binding'],raw=decision,producer=producer)
        assert result['status']=='accepted',result
        revision = dispatch.require_peer_revision(db,'v','data',result['application']['binding'])
        assert revision['event']['source']==source and revision['event']['workspace_binding']
        assert dispatch.status(db,'v')['tasks']['data']['state']=='ready'
        following = dispatch.dispatch(db,'v','data')
        assert following['binding']!=source['request_binding']
        task = dispatch._sent(dispatch._history(db,'v'),'data')['task']
        intent = json.loads(task['assignment'])['peer_revision']
        assert intent['binding']==revision['binding'] and intent['source']==source
        assert intent['prior_submission']==initial['old_work']
        assert 'peer:'+request['request_id'] in task['materials']
        raw = sample_reply('data')
        raw['limits'][0].update(refs=['peer:'+request['request_id']],text=message['reply']['finding'])
        state = dispatch.collect(db,'v','data',binding=following['binding'],reply=raw)
        new_work = state['tasks']['data']['work_id']
        assert new_work!=source['old_work_id']
        assert dispatch.pending_peer_updates(db,'v')==[source]
        preview = summary.preview(db,'v')
        with pytest.raises(ValueError,match='peer|update'):
            summary.submit(db,'v',binding=preview['binding'],reply=answer(preview))
        targeted = review.prepare(db,'v',source,'fixture',phase='targeted',new_work_id=new_work)
        assert targeted['revision_binding']==revision['binding']
        decision = dict(action='accept_revision',reason='原作者已基于确切新回信复核，保留仍缺覆盖实证的限制。')
        accepted = review.receive(db,'v',source,binding=targeted['binding'],raw=decision,
            producer=dict(slot='review_peer_update',ticket=review.ticket(targeted),wire_hash=seal(targeted)))
        assert accepted['status']=='accepted',accepted
        assert dispatch.pending_peer_updates(db,'v')==[]
        notebook = workspace.view(db,state['notebook'])
        assert notebook['work'][source['old_work_id']]==old_work
        assert notebook['work'][new_work]['packet']['peer_revision']['source']==source
        evidence = summary.preview(db,'v')
        assert [record['application']['kind'] for record in evidence['peer_update_reviews']]==['peer_revision_requested','peer_revision_accepted']
        assert evidence['items'][0]['work_id']==new_work
        summary.submit(db,'v',binding=evidence['binding'],reply=answer(evidence))


@pytest.mark.parametrize('business_reply',[True,False])
def test_late_helper_failure_remains_pending_even_without_a_business_raw(tmp_path,business_reply):
    from app.research_lab import team_peer_update_review as review

    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        dispatch.start(db,'v',question='核对目录边界。',materials={'catalog':'A synthetic catalogue.'},first_reply=dict(
            initial_answer='资料核对与协助独立推进。',minimum_delivery='依据与明确缺口。',assignments=[assignment('data')]))
        first = dispatch.dispatch(db,'v','data')
        request = peer.submit_task(db,'v',first['binding'],dict(role='observer',question='请核覆盖。',decision_use='决定限制。',refs=['catalog'],
            continuation=dict(summary='独立目录核对可继续。',evidence_refs=['catalog'],unresolved='等待同事覆盖说明。',
                next_action='continue',approach='先核声明。',decision_use='保留限制。',wait_for=None)))
        parent = dispatch.dispatch(db,'v','data')
        dispatch.collect(db,'v','data',binding=parent['binding'],reply=sample_reply('data'))
        sent = dispatch.dispatch(db,'v',request['task_id'])
        bad = dict(status='supported',finding='LOCAL_LATE_FAILURE_RAW',refs=['LOCAL_BAD_LATE_REF']) if business_reply else None
        dispatch.collect(db,'v',request['task_id'],binding=sent['binding'],error='LOCAL_PRIVATE_FAILURE_ERROR',rejected_reply=bad)
        pending, = dispatch.pending_peer_updates(db,'v')
        failure = peer.view(db,'v',request['request_id'])['failure']
        assert pending['updates']==[dict(request_id=request['request_id'],message_id=failure['message_id'])]
        packet = review.prepare(db,'v',pending,'fixture')
        selected, = packet['selected_updates']
        assert selected['message']['failure_code']=='peer_receipt_rejected'
        assert 'LOCAL_PRIVATE_FAILURE_ERROR' not in json.dumps(packet)
        assert 'LOCAL_LATE_FAILURE_RAW' not in json.dumps(packet)
        evidence = summary.preview(db,'v')
        with pytest.raises(ValueError,match='peer|update'):
            summary.submit(db,'v',binding=evidence['binding'],reply=answer(evidence))


def test_real_plan_selection_cannot_bypass_unresolved_update_gate(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        late_message(db)
        evidence = summary.preview(db,'v')
        with pytest.raises(ValueError,match='peer|update'):
            summary.selected_pair(evidence,dict(plan_selection=dict(data_task_id='data',data_work_id='unreviewed',
                method_task_id='method',method_work_id='not-submitted')))


def test_actual_ack_requires_the_complete_frozen_owner_packet(tmp_path):
    from app.research_lab import team_peer_update_review as review

    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        source,_,_ = late_message(db)
        packet = review.prepare(db,'v',source,'fixture')
        decision = dict(action='maintain',reason='已核确切新消息，原覆盖未知限制仍成立。')
        producer = dict(slot='review_peer_update',ticket=review.ticket(packet),wire_hash=seal(packet))
        record = review.receive(db,'v',source,binding=packet['binding'],raw=decision,producer=producer)
        assert record['status']=='accepted'
        assert dispatch.require_peer_update_application(db,'v',packet,decision,producer)['binding']==record['application']['binding']
        changed = deepcopy(packet)
        changed['minimum_delivery'] = 'FORGED_OWNER_CONTEXT'
        with pytest.raises(ValueError,match='frozen|packet'):
            dispatch.require_peer_update_application(db,'v',changed,decision,producer)


def repair_owner(db,review,source,packet,bad,good):
    original_producer = dict(slot='review_peer_update',ticket=review.ticket(packet),wire_hash=seal(packet))
    rejected = review.receive(db,'v',source,binding=packet['binding'],raw=bad,producer=original_producer)
    assert rejected['status']=='rejected'
    base = review.repair_base(db,'v',source,packet['binding'])
    rejection.record(db,'v','peer_update_review',packet['binding'],raw=bad,producer=original_producer,
        errors=rejection.safe_peer_update_errors(base,bad,ValueError('review contract')))
    claim = rejection.prepare(db,'v','peer_update_review',packet['binding'],base_request=base,project='fixture')
    producer = dict(slot='repair_peer_update_review',ticket=rejection.ticket('fixture',claim),wire_hash=seal(claim))
    result = review.receive_repair(db,'v',source,packet=claim,raw=good,producer=producer)
    assert result['status']=='accepted',result
    assert result['raw']==bad and result['producer']==original_producer
    assert result['effective_raw']==good and result['effective_producer']==producer
    return result,claim,producer


@pytest.mark.parametrize('branch',['maintain','request_revision','accept_revision'])
def test_repaired_peer_owner_application_retains_actual_repair_producer_and_original_raw(tmp_path,branch):
    from app.research_lab import team_peer_update_review as review

    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        source,request,_ = late_message(db)
        packet = review.prepare(db,'v',source,'fixture')
        choice = dict(action='request_revision',reason='具体新回信需原作者局部复核。',focus='核对新回信与覆盖限制。',
            decision_use='决定阶段意见是否更新。',refs=sorted(set(packet['materials'])-{'_question'}))
        if branch=='accept_revision':
            review.receive(db,'v',source,binding=packet['binding'],raw=choice,
                producer=dict(slot='review_peer_update',ticket=review.ticket(packet),wire_hash=seal(packet)))
        else:
            good = dict(action='maintain',reason='已核新回信，原覆盖未知可维持。') if branch=='maintain' else choice
            bad = dict(choice,reason='LOCAL_BAD_OWNER_OPINION',refs=['LOCAL_BAD_OWNER_REF'])
            result,claim,producer = repair_owner(db,review,source,packet,bad,good)
        if branch!='maintain':
            state = dispatch.status(db,'v')
            revision = state['tasks']['data']['peer_revision']
            assert revision['repair_binding']==(claim['binding'] if branch=='request_revision' else None)
            following = dispatch.dispatch(db,'v','data')
            sent = dispatch._sent(dispatch._history(db,'v'),'data')
            intent = json.loads(sent['task']['assignment'])['peer_revision']
            assert intent['repair_binding']==revision['repair_binding']
            frozen = workspace.view(db,state['notebook'])['peer_revisions']['task/data']
            assert frozen['repair_binding']==revision['repair_binding']
            raw = sample_reply('data')
            raw['limits'][0].update(text='已核新回信，实际覆盖仍需证据。',refs=['peer:'+request['request_id']])
            dispatch.collect(db,'v','data',binding=following['binding'],reply=raw)
            new_work = dispatch.status(db,'v')['tasks']['data']['work_id']
            targeted = review.prepare(db,'v',source,'fixture',phase='targeted',new_work_id=new_work)
            if branch=='accept_revision':
                bad = dict(action='accept_revision',reason='')
                good = dict(action='accept_revision',reason='已核原作者实际新成果。')
                result,claim,producer = repair_owner(db,review,source,targeted,bad,good)
                packet = targeted
            else:
                review.receive(db,'v',source,binding=targeted['binding'],raw=dict(action='accept_revision',reason='新成果已核。'),
                    producer=dict(slot='review_peer_update',ticket=review.ticket(targeted),wire_hash=seal(targeted)))
        application = dispatch.require_peer_update_application(db,'v',packet,good,producer)
        assert application['event']['repair_binding']==claim['binding']
        assert application['event']['producer']==producer
        assert application['event']['claim_binding']==packet['binding']
        assert dispatch.pending_peer_updates(db,'v')==[]
        evidence = summary.preview(db,'v')
        actual = next(item for item in evidence['peer_update_reviews'] if item['claim_binding']==packet['binding'])
        assert actual['repair_binding']==claim['binding'] and actual['producer']==producer
