import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.research_lab import result_ref_correction as correction, result_team_review as review
from app.research_lab.planning import seal
from test_result_team_review import saved, e


@pytest.mark.parametrize("mode,expected", [("refs","accepted_refs_only"),("number","needs_lead_review"),
                                          ("bad","invalid"),("missing","invalid")])
def test_one_bound_correction(saved, mode, expected):
    args = saved.args
    raw = json.loads((Path(__file__).parent/"fixtures/49_29_result_data_content.json").read_text(encoding="utf8"))
    with closing(sqlite3.connect(":memory:")) as db:
        packets = review.trigger(db,*args)["packets"]
        packet = packets["data"]
        review.collect(db,*args,role="data",binding=packet["binding"],reply=raw,journal_rejection=True)
        projection = {"source":{}, "coverage":[], "statistics":[], "limitations":[]}
        grant = dict(project_id=args[1],purpose="published_result_review_v1:data",packet_hash=seal(projection))
        key = seal([packet["evidence"]["identity"],"data",seal(projection)])
        db.execute("CREATE TABLE model_grants(grant_id,document)")
        db.execute("CREATE TABLE model_receipts(grant_id,request_key,input_document,result)")
        with db:
            db.execute("INSERT INTO model_grants VALUES ('g',?)",(json.dumps(grant),))
            db.execute("INSERT INTO model_receipts VALUES ('g',?,?,?)",(key,json.dumps(projection),
                json.dumps(dict(content=json.dumps(raw),understanding=raw,request_key=key,status="returned",budget_breach=False))))
        owner = (*args,"data","g")
        order = correction.reserve(db,*owner)
        assert order["invalid_positions"] == [0,1,2,3]
        reply = dict(raw,refs=["coverage","source"])
        if mode=="number":
            reply["opinion"] = raw["opinion"].replace("223","224")
        elif mode=="bad":
            reply=raw
        elif mode=="missing":
            reply["refs"]=["coverage"]
        with pytest.raises(ValueError,match="unbound"):
            correction.receive(db,*owner,"0"*64,reply)
        for _ in range(2):
            assert correction.receive(db,*owner,order["binding"],reply)==expected
        with pytest.raises(ValueError,match="no resend"):
            correction.reserve(db,*owner)
        assert review.status(db,*args)["roles"][0]["status"]=="rejected"
        if mode == "refs":
            review.collect(db,*args,role="method",binding=packets["method"]["binding"],
                           reply=dict(status="ok",opinion="fixed",refs=["statistics","limitations"],unresolved=["other issue"]))
            lead=review.summary_packet(db,*args)
            old=review.summarize(db,*args,binding=lead["binding"],reply=dict(
                answered=["statistics.0"],next_step=["review"],**lead["required"]))
            binding,_,_=correction.signoff(db,*owner)
            with pytest.raises(ValueError,match="unbound"):
                correction.apply_signoff(db,*owner,"stale","accept")
            new=correction.apply_signoff(db,*owner,binding,"accept")
            assert new["summary"]["answered"][:1]==old["summary"]["answered"]
            assert new["summary"]["limitations"]==old["summary"]["limitations"]
            assert new["summary"]["unresolved"]==["method：other issue"] and new["state"]=="partial"
            with pytest.raises(ValueError):
                correction.apply_signoff(db,*owner,binding,"accept")
