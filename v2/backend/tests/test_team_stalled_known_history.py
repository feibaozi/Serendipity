"""Expired capacity cannot erase confirmed history or permit another send."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab.planning import seal
from app.research_lab import team_stalled_review as stalled
from stalled_owner_fixture import unpack
from test_team_stalled_retired_reader import sql_hashes


def test_expired_original_known_still_reads_but_fresh_send_and_forged_wire_are_rejected(tmp_path,monkeypatch):
    root=(tmp_path/'workspace').resolve();manifest=unpack(root)
    before=sql_hashes(root)
    calls=[]
    def forbidden(*args,**kwargs):
        calls.append(True)
        raise AssertionError('history must not authorize, invoke or send')
    monkeypatch.setattr(transport.ModelAccess,'authorize',forbidden)
    monkeypatch.setattr(transport.ModelAccess,'invoke',forbidden)
    monkeypatch.setattr(transport.model_channel,'send_once',forbidden)
    with closing(sqlite3.connect(root.joinpath('metadata.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        assert db.execute('SELECT owner FROM flow_sessions WHERE project_id=?',(manifest['project'],)).fetchone()[0]==manifest['source_operator']
        input_document,result,chain=db.execute('SELECT r.input_document,r.result,l.chain_id FROM model_receipts r '
            'JOIN chain_model_links l ON l.grant_id=r.grant_id AND l.request_key=r.request_key '
            'WHERE r.request_key=?',(manifest['legacy_ticket'],)).fetchone()
    monkeypatch.setattr(getpass,'getuser',lambda:manifest['source_operator'])
    path=root/('team-review-'+manifest['version']+'.sqlite')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        saved=stalled.replay(db,manifest['version'],manifest['source'])
        claims=[]
        for rowid,body in db.execute('SELECT rowid,body FROM specialist_rounds ORDER BY rowid'):
            record=json.loads(body)
            if record['decision']['subject'][:2]!=['team-owner-work',manifest['version']]:
                continue
            event=record['event']
            if event['op']=='claim' and event['packet'].get('stage_origin',{}).get('stage')=='lead':
                claims.append((rowid,event['packet']))
    assert len(claims)==1
    provider=transport._Provider(root,manifest['project'],manifest['version'],chain,manifest['source_operator'],{},False)
    actual=provider.known_stalled_review(saved['claim'],saved['ticket'])
    assert actual==saved['raw']==json.loads(result)['understanding']
    forged=deepcopy(saved['claim']);forged['question']='A local statement not present in the confirmed wire.'
    with pytest.raises(ValueError):
        provider.known_stalled_review(forged,saved['ticket'])
    with pytest.raises(ValueError):
        provider.known_stalled_review(saved['claim'],'0'*64)
    wire=json.loads(input_document);forged_wire=deepcopy(wire);forged_wire[1]['content']+=' '
    with pytest.raises(ValueError,match='misbound'):
        transport._known_reply(root,manifest['project'],'review_stalled',saved['ticket'],chain, expected_wire_hash=seal(forged_wire))
    assert sql_hashes(root)==before and calls==[]

    # An explicitly labelled engineering prefix projection leaves the actual
    # first owner claimed/preparing, but preserves every original paid receipt.
    # It is not a natural interruption and cannot revive the expired chain.
    projected=(tmp_path/'fresh-prefix').resolve();unpack(projected)
    projected_path=projected/path.name
    with closing(sqlite3.connect(projected_path)) as db,db:
        db.execute('DELETE FROM specialist_rounds WHERE rowid>?',(claims[0][0],))
    projected_before=sql_hashes(projected)
    sender=transport._Provider(projected,manifest['project'],manifest['version'],chain,manifest['source_operator'],{},True)
    with pytest.raises(ValueError,match='current live team chain required'):
        sender._projected('owner_work',claims[0][1],transport.owner_work_ticket(manifest['project'],manifest['version'],claims[0][1]))
    assert sql_hashes(projected)==projected_before and calls==[]
    report=dict(original_ticket=saved['ticket'],full_known_exact=True,original_sql_unchanged=True,
        fresh_prefix=dict(keep_through_rowid=claims[0][0],expired_send_rejected=True,sql_unchanged=True),
        forged_claim_ticket_wire_rejected=True,authorize_invoke_send=0,ttl_chain_grant_changed=False)
    (tmp_path/'history-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')


def test_expired_summary_owner_reads_actual_issued_history_but_activation_send_is_fresh(tmp_path,monkeypatch):
    root=(tmp_path/'workspace').resolve();manifest=unpack(root)
    before=sql_hashes(root)
    calls=[]
    def forbidden(*args,**kwargs):
        calls.append(True)
        raise AssertionError('summary history cannot authorize, invoke or send')
    monkeypatch.setattr(transport.ModelAccess,'authorize',forbidden)
    monkeypatch.setattr(transport.ModelAccess,'invoke',forbidden)
    monkeypatch.setattr(transport.model_channel,'send_once',forbidden)
    with closing(sqlite3.connect(root.joinpath('metadata.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        assert db.execute('SELECT owner FROM flow_sessions WHERE project_id=?',(manifest['project'],)).fetchone()[0]==manifest['source_operator']
        records=db.execute('SELECT r.input_document,r.result,l.chain_id,r.request_key FROM model_receipts r '
            'JOIN model_grants g USING(grant_id) JOIN chain_model_links l '
            'ON l.grant_id=r.grant_id AND l.request_key=r.request_key '
            "WHERE json_extract(g.document,'$.purpose')='precompute_team:owner_work'").fetchall()
    candidates=[]
    for wire_text,result_text,chain,ticket in records:
        packet=json.loads(json.loads(wire_text)[1]['content'])
        if packet['stage_origin']['stage']=='summary':
            # Exact schema/instruction are read from the persisted owner packet.
            candidates.append((packet,json.loads(result_text),chain,ticket))
    assert len(candidates)==1
    body,result,chain,ticket=candidates[0]
    path=root/('team-review-'+manifest['version']+'.sqlite')
    from app.research_lab import team_owner_work as owner
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        state=owner.replay(db,manifest['version'],body['owner_work_id'])
        packet=next(step['packet'] for step in state['steps'] if step['packet']['binding']==body['binding'])
    monkeypatch.setattr(getpass,'getuser',lambda:manifest['source_operator'])
    provider=transport._Provider(root,manifest['project'],manifest['version'],chain,manifest['source_operator'],{},False)
    assert provider.known_owner_work(packet,ticket)==result['understanding']
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        with pytest.raises(ValueError,match='current live team chain required'):
            transport._owner_activation_proof(db,root,manifest['project'],manifest['version'],chain,packet,
                for_send=True,owner_memo={},scope_memo={})
    assert sql_hashes(root)==before and calls==[]
    (tmp_path/'summary-history-report.json').write_text(json.dumps(dict(ticket=ticket,
        actual_issued_known_returned=True,fresh_activation_expiry_rejected=True,sql_unchanged=True,
        authorize_invoke_send=0,ttl_chain_grant_changed=False),indent=2)+'\n',encoding='utf8')
