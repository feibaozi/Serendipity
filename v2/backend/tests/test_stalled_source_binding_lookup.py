"""Exact source lookup must not parse unrelated journal subjects."""
from collections import Counter
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import specialist_rounds,team_stalled_review as stalled
from app.research_lab import team_owner_work as owner,team_stalled_work as stage
from app.research_lab.planning import canonical,seal
from test_team_stalled_owner_domain import terminal


@pytest.fixture
def source(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,origin=terminal(db)
        selected=stage.select_episode(db,'v','fixture',origin,legacy_debt=[])
        binding=selected['activation']['source_binding']
        actual=stalled.require_owner_source(db,'v',binding)
        unrelated=set()
        for number in range(12):
            subject=['engineering-fixture-note','v',number]
            body=canonical(dict(parent=None,decision=dict(subject=subject),
                event=dict(op='note',text='Unrelated legitimate synthetic record.')))
            db.execute('INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES (?,1,?,?)',
                (seal(subject),seal(json.loads(body)),body))
            unrelated.add(body)
        yield db,binding,actual,unrelated


def test_exact_source_and_memo_hit_never_parse_unrelated_subjects(source,monkeypatch):
    db,binding,actual,unrelated=source
    counts=Counter()
    load=json.loads
    def counted(value,*args,**kwargs):
        if isinstance(value,str) and value in unrelated:counts['unrelated']+=1
        return load(value,*args,**kwargs)
    monkeypatch.setattr(stalled.json,'loads',counted)
    memo={}
    with owner._read_snapshot(db):
        assert stalled._require_owner_source(db,'v',binding,memo=memo,visiting=frozenset())==actual
        assert stalled._require_owner_source(db,'v',binding,memo=memo,visiting=frozenset())==actual
    assert counts['unrelated']==0,dict(counts)


@pytest.mark.parametrize('damage',['wrong_version','unsealed_body','legacy_debt','non_owner_source','changed_parent','missing_first_sequence'])
def test_exact_lookup_keeps_source_integrity_and_debt_rejections(source,damage):
    db,binding,actual,_=source
    if damage=='wrong_version':
        with pytest.raises(ValueError):stalled.require_owner_source(db,'other',binding)
        return
    raw=db.execute('SELECT body FROM specialist_rounds WHERE binding=?',(binding,)).fetchone()[0]
    body=json.loads(raw)
    if damage=='unsealed_body':
        body['event']['packet']['question']='Changed source snapshot.'
        db.execute('UPDATE specialist_rounds SET body=? WHERE binding=?',(canonical(body),binding))
    elif damage=='legacy_debt':
        body['event']['legacy_debt']=[{}]
        changed=seal(body)
        db.execute('UPDATE specialist_rounds SET body=?,binding=? WHERE binding=?',(canonical(body),changed,binding))
        binding=changed
    elif damage=='changed_parent':
        body['parent']='a'*64
        changed=seal(body)
        db.execute('UPDATE specialist_rounds SET body=?,binding=? WHERE binding=?',(canonical(body),changed,binding))
        binding=changed
    elif damage=='missing_first_sequence':
        db.execute('UPDATE specialist_rounds SET seq=2 WHERE binding=?',(binding,))
    else:
        body['event']['op']='not_owner_source'
        changed=seal(body)
        db.execute('UPDATE specialist_rounds SET body=?,binding=? WHERE binding=?',(canonical(body),changed,binding))
        binding=changed
    with pytest.raises(ValueError):stalled.require_owner_source(db,'v',binding)
