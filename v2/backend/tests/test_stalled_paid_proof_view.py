"""A public stalled proof owns its view; internal proofs retain the caller's bag."""
import sqlite3
import pytest
from app.api import research_role_transport as transport
from app.research_lab import specialist_rounds


def test_public_stalled_proof_rechecks_current_review_before_owning_view(tmp_path,monkeypatch):
    path=tmp_path/'review.sqlite'
    with sqlite3.connect(path):pass
    monkeypatch.setattr(transport,'_scope',lambda *_:(None,None,'other',path))
    monkeypatch.setattr(transport,'_verify_stalled_review_completion',lambda *_args,**_kwargs:pytest.fail('changed review reached proof'))
    with pytest.raises(ValueError,match='current open review'):
        transport.verify_stalled_review_completion(tmp_path,'p','v','c',{})


def test_public_stalled_proof_uses_owned_snapshot_and_private_body(tmp_path,monkeypatch):
    path=tmp_path/'review.sqlite'
    with sqlite3.connect(path):pass
    monkeypatch.setattr(transport,'_scope',lambda *_:(None,None,'v',path))
    seen=[]
    def body(db,*args,**kwargs):
        assert isinstance(db,specialist_rounds._ReadSnapshot) and db.in_transaction
        assert db.execute('PRAGMA query_only').fetchone()[0]==1
        seen.append(args)
    monkeypatch.setattr(transport,'_verify_stalled_review_completion',body)
    transport.verify_stalled_review_completion(tmp_path,'p','v','c',{'fixed':'record'})
    assert seen==[(tmp_path,'p','v','c',{'fixed':'record'})]
