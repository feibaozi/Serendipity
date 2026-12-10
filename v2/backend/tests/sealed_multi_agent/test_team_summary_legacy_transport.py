"""Original summary ledger fixtures stay readonly; they never become owner receipts."""
from contextlib import closing
import getpass
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import specialist_rounds, team_dispatch_summary as summary
from app.research_lab.model_access import ModelAccess
from app.research_lab.planning import canonical, seal
from test_team_lead_start_transport import env, lead_start
from test_research_lab_dialogue_u2 import ROUTE


@pytest.mark.parametrize('state',['returned_unintaken','unknown','returned_intaken'])
def test_original_summary_ticket_is_not_relabelled_as_an_owner_episode(lead_start,monkeypatch,state):
    s=lead_start
    # This is an explicit historical protocol fixture, not a current saved research result.
    evidence=dict(project=s['version'],question=s['question'],materials=s['materials'],binding=seal(['historical-summary',s['project']]))
    packet=dict(evidence=evidence,schema=summary.Summary.model_json_schema(),instruction='Review the supplied historical synthetic summary fixture.')
    wire=transport._Provider._messages(packet)
    raw=dict(items=[],next_step='wait_material',reason='Original fixed historical opinion; not an owner-stage receipt.')
    calls=[]
    def send(route,messages,output,*,before_send,build_messages):
        before_send();calls.append('summary')
        if state=='unknown':raise OSError('Fixed original summary transport unknown')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    protocol=transport._Wire('summary',wire)
    access=ModelAccess(s['workspace'],ROUTE,live_enabled=True,protocol=protocol,chain_id=s['chain'],round_number=1)
    grant=access.authorize(s['project'],wire,approved_by=getpass.getuser(),max_calls=1,max_tokens=None,max_cost_micros=None,
        output_tokens=None,live_authorized=True,external_allowed=True)
    ticket=seal(['precompute_team',s['project'],s['version'],'summary'])
    result=access.invoke(grant,wire,ticket)
    assert result['status']==('unknown' if state=='unknown' else 'returned')
    if state=='returned_intaken':
        # Retain the old format literally; the new summary owner getter must reject it.
        with closing(sqlite3.connect(s['path'])) as db,db:
            specialist_rounds.initialize(db)
            subject=['team_dispatch_summary_v1',s['version']]
            event=dict(binding=evidence['binding'],summary=raw,evidence=evidence)
            body=dict(parent=None,decision=dict(subject=subject),event=event)
            db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)',(seal(subject),1,seal(body),canonical(body)))
    with s['workspace'].connection(readonly=True) as db:before=list(db.iterdump())
    if state=='returned_intaken':
        transport.require_summary_start(s['root'],s['project'],s['version'],s['chain'])
        assert transport._known_reply(s['root'],s['project'],'summary',ticket,s['chain'], expected_wire_hash=seal(wire))==raw
        with pytest.raises(ValueError):
            transport.verify_summary_completion(s['root'],s['project'],s['version'],s['chain'],seal(body))
    else:
        with pytest.raises(transport.LegacySummaryIntakePending) as stopped:
            transport.require_summary_start(s['root'],s['project'],s['version'],s['chain'])
        assert ticket in stopped.value.tickets
    with s['workspace'].connection(readonly=True) as db:assert list(db.iterdump())==before
    assert calls==['summary']


def test_new_provider_exposes_no_legacy_summary_sending_mode(lead_start):
    s=lead_start
    provider=transport.team_provider(s['root'],s['project'],confirm_external=True,review_version=s['version'])
    for name in ('summary','repair_summary','known_summary_repair'):
        assert not hasattr(provider,name)
    for slot in ('summary','repair_summary'):
        with pytest.raises(ValueError,match='legacy'):
            provider._call(slot,{})
