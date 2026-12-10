"""Paid malformed owner JSON is typed diagnosis, never a fabricated research response."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_owner_work as owner
from app.research_lab.planning import canonical, seal
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_owner_execution_boundaries import decision


@pytest.mark.parametrize('next_reply',['corrected','different_bad_json'])
def test_actual_paid_owner_format_rejection_stays_on_original_author(initial_owner,monkeypatch,next_reply):
    s=initial_owner;responses=['BROKEN_OWNER_JSON_ONE',decision() if next_reply=='corrected' else 'BROKEN_OWNER_JSON_TWO']
    def send(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();s['calls'].append('owner_work')
        value=responses.pop(0)
        return dict(content=value if isinstance(value,str) else json.dumps(value),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    packet=s['packet'];ticket=transport.owner_work_ticket(s['project'],s['version'],packet)
    messages=s['provider']._messages(packet)
    with pytest.raises(transport.RoleReplyFormatRejected):
        s['provider'].owner_work(packet,ticket)
    diagnostic=transport.verified_format_rejection(s['root'],s['project'],'owner_work',ticket,messages,s['chain'])
    producer=dict(slot='owner_work',ticket=ticket,wire_hash=seal(messages))
    with closing(sqlite3.connect(s['path'])) as db,db:
        result=owner.record_format_rejection(db,s['version'],s['wid'],packet['binding'],diagnostic=diagnostic,producer=producer)
        assert result['state']=='rejected'
        known=owner.require_known_result(db,s['version'],s['wid'],packet['binding'])
        assert known['raw'] is None and known['format_diagnostic']==diagnostic
        previous=owner.history(db,s['version'],s['wid'])
        owner.record_format_rejection(db,s['version'],s['wid'],packet['binding'],diagnostic=diagnostic,producer=producer)
        assert owner.history(db,s['version'],s['wid'])==previous
        assert 'BROKEN_OWNER_JSON_ONE' not in canonical(previous)
        revised=owner.prepare(db,s['version'],s['wid'])
        assert revised['repair_context']['safe_errors']['issues']==[dict(path=[],rule='provider_format_rejection')]
    next_ticket=transport.owner_work_ticket(s['project'],s['version'],revised)
    messages=s['provider']._messages(revised)
    producer=dict(slot='owner_work',ticket=next_ticket,wire_hash=seal(messages))
    if next_reply=='corrected':
        raw=s['provider'].owner_work(revised,next_ticket)
        with closing(sqlite3.connect(s['path'])) as db,db:
            result=owner.receive(db,s['version'],s['wid'],step_binding=revised['binding'],raw=raw,producer=producer)
            assert result['state']=='completed'
    else:
        with pytest.raises(transport.RoleReplyFormatRejected):
            s['provider'].owner_work(revised,next_ticket)
        different=transport.verified_format_rejection(s['root'],s['project'],'owner_work',next_ticket,messages,s['chain'])
        assert different['provider_format_rejection']['content_hash']!=diagnostic['provider_format_rejection']['content_hash']
        with closing(sqlite3.connect(s['path'])) as db,db:
            result=owner.record_format_rejection(db,s['version'],s['wid'],revised['binding'],diagnostic=different,producer=producer)
            assert result['state']=='no_progress'
            assert len(result['steps'])==2
    assert s['calls']==['owner_work','owner_work']
