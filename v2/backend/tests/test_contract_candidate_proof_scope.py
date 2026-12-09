"""One offline reservation candidate shares history proof for its whole transaction."""
from threading import local
import json

from app.research_lab import team_owner_work as owner,team_dispatch_summary as summary
from test_owner_reserved_contract_settlement import env
from test_owner_reserved_contract_settlement import test_reserved_original_is_settled_after_producer_exit_then_same_job_resumes as _run


def test_actual_reserved_candidate_reuses_one_transaction_proof_scope(env,monkeypatch):
    active=local();observed=[]
    candidate=owner.contract_upgrade_candidate
    prove=summary._issued_proof
    issued=summary.require_issued
    def count_proof(db,version,row):
        current=getattr(active,'value',None)
        if current is not None:
            key=(id(db),db.total_changes,row['binding'])
            current['proofs'][key]=current['proofs'].get(key,0)+1
        return prove(db,version,row)
    def count_reads(db,*args,**kwargs):
        current=getattr(active,'value',None)
        if current is not None:
            scope=summary._summary_proof_call.get()
            current['scopes'].append(id(scope) if scope is not None else None)
        return issued(db,*args,**kwargs)
    def inspect(*args,**kwargs):
        previous=getattr(active,'value',None)
        facts=dict(scopes=[],proofs={})
        active.value=facts
        try:
            result=candidate(*args,**kwargs)
            if result is not None:observed.append(facts)
            return result
        finally:active.value=previous
    monkeypatch.setattr(owner,'contract_upgrade_candidate',inspect)
    monkeypatch.setattr(summary,'require_issued',count_reads)
    monkeypatch.setattr(summary,'_issued_proof',count_proof)
    _run(env,monkeypatch,phase='reserved')
    assert observed,'normal reconciliation must construct the actual obsolete-contract candidate'
    (env.ws.root.parent/'contract-candidate-proof-scope.json').write_text(json.dumps([
        dict(require_issued_calls=len(item['scopes']),scope_count=len(set(item['scopes'])),
            missing_scope=None in item['scopes'],proof_calls=[dict(db=key[0],changes=key[1],binding=key[2],count=count)
                for key,count in item['proofs'].items()]) for item in observed],indent=2),encoding='utf-8')
    for facts in observed:
        assert len(facts['scopes'])>1
        assert None not in facts['scopes'] and len(set(facts['scopes']))==1
        assert facts['proofs'] and max(facts['proofs'].values())==1
