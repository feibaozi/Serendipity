"""Released owner continue is a paid wait fact, not a local graph label."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_owner_work as owner,team_dispatch as dispatch,team_consultation as peer
from test_team_lead_owner_transport import env,lead_start,initial_owner,accept,prepare
from test_team_owner_helper_repair_transport import rejected_owner_helper,progress
from test_team_owner_helper_disposition_transport import held_owner_helper,replacement


def release_and_replace(s,*,paid):
    stalled_owner=s['wid'];s['wid']=s['parent_owner']
    packet=prepare(s)
    release=accept(s,packet,progress('原负责人已读实际暂留条件，继续独立思考原题的职责边界。'),paid=paid)
    assert release['output_kind']=='task_progress' and release['value']['next_action']=='continue'
    s['wid']=stalled_owner
    receipt=accept(s,s['packet'],dict(business_decision=replacement(s,s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        db.execute('BEGIN')
        request=peer.view(db,s['version'],s['rid'])
        new_id=request['active_task_id']
        row=dispatch.require_assistance_successor(db,s['version'],new_id)
        assert row['event']['wait_protocol']=='owner_helper_wait_v1'
        points=dispatch.require_owner_wait_prefixes(db,s['version'],row['binding'])
        matched=[point for point in points if point['owner_work_id']==s['parent_owner']]
        assert len(matched)==1 and matched[0]['last_applied']==release
        assert dict(owner_work_id=s['parent_owner'],journal_prefix_binding=matched[0]['journal_prefix_binding']) in row['event']['checked_owner_prefixes']
        helper=dispatch.dispatch(db,s['version'],new_id)
    return release,receipt,row,helper


def test_fake_local_continue_cannot_release_paid_creator_wait_proof(held_owner_helper):
    s=held_owner_helper
    release,receipt,row,helper=release_and_replace(s,paid=False)
    before=list(s['calls'])
    assert release['producer']['ticket'] not in [receipt['producer']['ticket']]
    with pytest.raises(ValueError,match='paid'):
        transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    with pytest.raises(ValueError,match='paid'):
        s['provider'].role('challenge',helper)
    assert s['calls']==before
    assert s['calls']==['owner_work','observer','observer','repair_observer','owner_work']


def test_real_paid_continue_releases_frozen_and_current_wait_proof(held_owner_helper):
    s=held_owner_helper
    release,receipt,row,helper=release_and_replace(s,paid=True)
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    with closing(sqlite3.connect(s['path'])) as db:
        db.execute('BEGIN')
        current=dispatch.require_current_owner_wait_prefixes(db,s['version'],row['binding'])
        matched=[point for point in current if point['owner_work_id']==s['parent_owner']]
        assert len(matched)==1 and matched[0]['last_applied']==release
    reply=dict(status='supported',finding='原资料只支持说明性意见，实际覆盖仍须保留未知。',refs=['dataset'])
    s['outputs'].append(reply)
    assert s['provider'].role('challenge',helper)==reply
    assert release['value']['approach'] not in json.dumps(s['wires'][-1],ensure_ascii=False)
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],helper['task_id'],binding=helper['binding'],reply=reply)
    assert s['calls']==['owner_work','observer','observer','repair_observer','owner_work','owner_work','challenge']
