"""Retired writers stay closed while original returned wire remains readable."""
import ast
from contextlib import closing
import getpass
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab.planning import seal
from stalled_owner_fixture import unpack


def sql_hashes(root):
    result={}
    for path in root.glob('*.sqlite'):
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            result[path.name]=hashlib.sha256('\n'.join(db.iterdump()).encode()).hexdigest()
    return result


def test_retired_stalled_writers_preserve_original_wire_and_read_without_writes(tmp_path,monkeypatch):
    root=(tmp_path/'workspace').resolve();manifest=unpack(root)
    before=sql_hashes(root)
    for name in ('review_stalled','repair_stalled_review'):
        assert not hasattr(transport._Provider,name)
    for name in ('known_stalled_review','known_stalled_review_repair'):
        assert callable(getattr(transport._Provider,name))
    # Include all production callers, not merely the currently exercised branch.
    calls=[]
    for path in (Path(__file__).parents[1]/'app').rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf8'))):
            if isinstance(node,ast.Call):
                name=node.func.attr if isinstance(node.func,ast.Attribute) else node.func.id if isinstance(node.func,ast.Name) else None
                if name in ('review_stalled','repair_stalled_review'):
                    calls.append(str(path))
    assert calls==[]
    forbidden_calls=[]
    def forbidden(*args,**kwargs):
        forbidden_calls.append(True)
        raise AssertionError('archived reader must never authorize, invoke, or send')
    monkeypatch.setattr(transport.ModelAccess,'authorize',forbidden)
    monkeypatch.setattr(transport.ModelAccess,'invoke',forbidden)
    monkeypatch.setattr(transport.model_channel,'send_once',forbidden)
    with closing(sqlite3.connect(root.joinpath('metadata.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        assert db.execute('SELECT owner FROM flow_sessions WHERE project_id=?',(manifest['project'],)).fetchone()[0]==manifest['source_operator']=='fixture-owner'
        document,input_document,reply,chain=db.execute(
            'SELECT g.document,r.input_document,r.result,l.chain_id FROM model_receipts r '
            'JOIN model_grants g USING(grant_id) JOIN chain_model_links l '
            'ON l.grant_id=r.grant_id AND l.request_key=r.request_key WHERE r.request_key=?',
            (manifest['legacy_ticket'],)).fetchone()
        grant,wire,result=map(json.loads,(document,input_document,reply))
        assert result['status']=='returned' and grant['purpose']=='precompute_team:review_stalled'
        assert db.execute('SELECT count(*) FROM model_receipts').fetchone()[0]==7
        assert db.execute("SELECT count(*) FROM model_grants WHERE json_extract(document,'$.purpose')='precompute_team:repair_stalled_review'").fetchone()[0]==0
    packet=json.loads(wire[1]['content'])
    # instruction/schema are carried by the unchanged system message; use the
    # immutable original claim rather than reconstructing a present-day schema.
    from app.research_lab import team_stalled_review as stalled
    with closing(sqlite3.connect(root.joinpath('team-review-'+manifest['version']+'.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        saved=stalled.replay(db,manifest['version'],manifest['source'])
        assert saved['claim']['binding']==manifest['legacy_claim_binding']==packet['binding']
        assert transport._Provider._messages(saved['claim'])==wire
    provider=transport._Provider(root,manifest['project'],manifest['version'],chain,manifest['source_operator'],{},False)
    monkeypatch.setattr(getpass,'getuser',lambda:manifest['source_operator'])
    for slot in ('review_stalled','repair_stalled_review'):
        with pytest.raises(ValueError,match='legacy stage controllers'):
            provider._projected(slot,{},'not-a-new-ticket')
    actual=transport._known_reply(root,manifest['project'],'review_stalled',manifest['legacy_ticket'],chain, expected_wire_hash=seal(wire))
    assert actual==result['understanding']==saved['raw']
    try:
        full=provider.known_stalled_review(saved['claim'],manifest['legacy_ticket'])
    except ValueError as error:
        full_reader=dict(status='guarded',reason=str(error))
    else:
        assert full==actual
        full_reader=dict(status='returned')
    assert forbidden_calls==[] and sql_hashes(root)==before
    report=dict(retired_send_methods=['review_stalled','repair_stalled_review'],production_active_callers=[],
        retired_private_calls_rejected=2,original_ticket=manifest['legacy_ticket'],wire_hash=seal(wire),reply_hash=seal(actual),
        original_returned_tickets=7,legacy_repair_actual_example=False,full_known_reader=full_reader,
        sql_hashes=before,sql_unchanged=True,authorize_invoke_send=0,ttl_or_chain_changed=False)
    (tmp_path/'readonly-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
