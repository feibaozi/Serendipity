"""New peer owner domains use actual journal sources; no model billing claims."""
from contextlib import closing
from copy import deepcopy
import sqlite3
import json

import pytest

from app.research_lab import team_dispatch as dispatch, team_consultation as peer
from app.research_lab import team_owner_work as owner, team_peer_update_review as review
from test_team_lead_owner_work import prepared, decision, paid, progress
from test_team_dispatch import sample_reply
from app.research_lab import team_workspace as workspace
from app.research_lab.planning import canonical, seal


def source(db):
    wid, _, _, _ = prepared(db)
    packet = owner.prepare(db, 'v', wid)
    owner.receive(db, 'v', wid, step_binding=packet['binding'], raw=dict(business_decision=decision()), producer=paid(packet))
    tid, = dispatch.status(db, 'v')['tasks']
    packet = dispatch.dispatch(db, 'v', tid)
    request = peer.submit_task(db, 'v', packet['binding'], dict(role='observer', question='核合成目录口径。',
        decision_use='确定需要保留的限制。', refs=['catalog'], continuation=progress()['task_progress']))
    packet = dispatch.dispatch(db, 'v', tid)
    dispatch.collect(db, 'v', tid, binding=packet['binding'], reply=sample_reply('data'))
    helper = dispatch.dispatch(db, 'v', request['task_id'])
    dispatch.collect(db, 'v', request['task_id'], binding=helper['binding'],
        reply=dict(status='supported', finding='目录是合成范围描述，非实际覆盖结果。', refs=['catalog']))
    actual, = review.pending_sources(db, 'v')
    return tid, request, actual


def test_source_capture_is_real_immutable_and_has_no_legacy_claim(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        _, _, actual = source(db)
        captured = review.capture_owner_source(db, 'v', actual, 'fixture')
        assert captured['event']['op'] == 'owner_source'
        assert review.capture_owner_source(db, 'v', actual, 'fixture') == captured
        assert all(row['event']['op'] != 'claim' for row in review.history(db, 'v', actual))
        assert review.require_owner_source(db, 'v', captured['binding']) == captured


def test_owner_progress_revision_and_targeted_accept_are_distinct_real_episodes(tmp_path):
    from app.research_lab import team_peer_update_work as adapter
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        tid, _, actual=source(db)
        selected=adapter.select_episode(db,'v','fixture',actual)
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,'v',wid)
        result=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        assert result['state']=='ready'
        assert adapter.select_episode(db,'v','fixture',actual)==selected
        packet=owner.prepare(db,'v',wid)
        raw=dict(business_decision=dict(action='request_revision',reason='新意见需本人接回核查。',
            focus='对照原口径与新意见。',decision_use='确定支持范围。',refs=sorted(packet['materials'])))
        result=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert result['state']=='completed', result
        receipt=owner.require_result(db,'v',wid,packet['binding'])
        applied=adapter.require_owner_review(db,'v',selected['activation']['source_binding'],receipt['application']['binding'])
        event=dispatch.require_peer_revision(db,'v',tid,applied['application']['binding'])['event']
        assert event['effective_origin']=='owner_work' and 'claim_binding' not in event
        sent=dispatch.dispatch(db,'v',tid)
        dispatch.collect(db,'v',tid,binding=sent['binding'],reply=sample_reply('data'))
        targeted=adapter.select_episode(db,'v','fixture',actual)
        assert targeted['owner_work_id']!=wid
        targetid=owner.ensure(db,'v','fixture',targeted['stage_origin'],targeted['activation'])
        target=owner.prepare(db,'v',targetid)
        assert target['current_business_request']['phase']=='targeted'
        result=owner.receive(db,'v',targetid,step_binding=target['binding'],
            raw=dict(business_decision=dict(action='accept_revision',reason='已核确切修订。')),producer=paid(target))
        assert result['state']=='completed', result
        assert review.pending_sources(db,'v')==[]
        assert review.require_owner_source(db,'v',selected['activation']['source_binding'])


def test_frozen_source_reads_original_prefix_but_fresh_use_rejects_changed_material(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,_,actual=source(db)
        captured=review.capture_owner_source(db,'v',actual,'fixture')
        notebook=workspace.view(db,dispatch.status(db,'v')['notebook'])
        workspace.correct_source(db,notebook['project'],parent=notebook['head'],ref='catalog',value='Changed local scope.',reason='Fixed history guard.')
        assert review.require_owner_source(db,'v',captured['binding'])==captured
        with pytest.raises(ValueError,match='current input source changed'):
            review.require_owner_source(db,'v',captured['binding'],current=True)


@pytest.mark.parametrize('mutation',['missing','extra','workspace'])
def test_resealed_local_source_cannot_change_exact_typed_manifest_or_workspace_prefix(tmp_path,mutation):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,_,actual=source(db)
        row=review.capture_owner_source(db,'v',actual,'fixture')
        body=dict(parent=row['parent'],decision=row['decision'],event=deepcopy(row['event']))
        provenance=body['event']['provenance']
        if mutation=='missing':
            provenance['records'].pop()
        elif mutation=='extra':
            provenance['records'].append(provenance['records'][0])
        else:
            journal=workspace.history(db,workspace._subject(dispatch.status(db,'v')['notebook']))
            provenance['workspace_binding']=journal[0]['binding']
        new_binding=seal(body)
        db.execute('UPDATE specialist_rounds SET binding=?,body=? WHERE binding=?',(new_binding,canonical(body),row['binding']))
        with pytest.raises(ValueError):
            review.require_owner_source(db,'v',new_binding)


def test_owner_helper_input_is_preserved_in_revision_and_hold_has_no_ack(tmp_path):
    from app.research_lab import team_peer_update_work as adapter
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tid,_,actual=source(db)
        selected=adapter.select_episode(db,'v','fixture',actual)
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,'v',wid)
        raw=dict(ask_role=dict(role='challenge',question='复核新旧口径差异。',decision_use='决定是否要求原作者修订。',
            refs=sorted(packet['materials']),continuation=None))
        state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        requestid=seal(['v',dict(kind='owner_stage',owner_work_id=wid,step_binding=packet['binding'],stage_origin=packet['stage_origin']),raw['ask_role']])
        request=peer.view(db,'v',requestid)
        helper=dispatch.dispatch(db,'v',request['task_id'])
        dispatch.collect(db,'v',request['task_id'],binding=helper['binding'],reply=dict(status='supported',finding='保留合成资料范围限制。',refs=['catalog']))
        packet=owner.prepare(db,'v',wid)
        ref='peer:'+requestid
        assert ref in packet['materials']
        invalid=dict(action='request_revision',reason='核新意见。',focus='核差异。',decision_use='决定范围。',refs=['catalog'])
        with pytest.raises(ValueError,match='complete reviewed owner input scope'):
            adapter.require_decision(db,'v',packet['stage_origin'],packet,invalid)
        raw=dict(business_decision=dict(action='hold',reason='需要原作者可核证据。',reopen_when='原任务出现新的实际回信。'))
        result=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert result['state']=='completed',result
        record=review.replay(db,'v',actual)
        assert record['status']=='hold' and record['application'] is None
        assert review.pending_sources(db,'v')==[]
        locator=review._hold_locator(db,'v',record)
        held=review.require_hold(db,'v',locator)
        assert ref in held['effective_base']['materials']
        assert not any(row['event']['op'] in ('peer_updates_maintained','peer_revision_requested','peer_revision_accepted')
                       for row in dispatch._history(db,'v'))
