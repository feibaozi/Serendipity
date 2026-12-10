"""Explicit derived table projection, never an automatic full-result release."""
from copy import deepcopy
import json
import sqlite3
import pytest
from pydantic import TypeAdapter,ValidationError
from app.api import research_result_transport as transport
from app.research_lab import result_team_review as review,chain_budget,model_channel
from app.research_lab.planning import canonical,seal
from test_registered_table_run_results import table_result,env


def consent_for(e,**changes):
    return transport.TableProjectionConsent.model_validate(dict(confirm_projection=True,
        max_calls=None,max_tokens=None,max_cost_micros=None,confirm_table_projection=True,
        plan_hash=e.plan['plan_hash'],program_hash=seal(e.plan['execution_spec']['program']),
        table_columns=['other'],table_row_limit=600)|changes)


@pytest.fixture
def result_case(table_result):
    e=table_result
    e.f.access.live_enabled=True
    e.chain=chain_budget.ResearchChain(e.ws).create(e.project,chain_budget.TEAM_OBSERVATION_LIMITS,
        confirmed_by=e.f.owner,ttl_seconds=600,mode='live',team_authorization='a'*64)
    with e.ws.connection() as db:
        record=json.loads(db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.approval,)).fetchone()[0])
        record['attempt_binding']={key:e.attempt[key] for key in ('attempt_id','fingerprint','inputs')}
        record.update(chain_id=e.chain,round_number=1,mode='live')
        db.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(canonical(record),e.approval))
        db.execute('INSERT INTO flow_proposals VALUES(?,?,?,?,?)',('fixed-formal-proposal',e.project,0,e.plan['source_hash'],
            canonical(dict(understanding=dict(original_text='Fixed engineering table review.')))))
    return e


def reserved(e):
    with e.ws.connection() as db:return review.trigger(db,e.ws.root,e.project,e.approval)


def test_new_table_consent_has_no_default_scope_or_model_budget_limits():
    raw=dict(confirm_projection=True,max_calls=None,max_tokens=None,max_cost_micros=None,
        confirm_table_projection=True,plan_hash='a'*64,program_hash='b'*64,table_columns=['named'],table_row_limit=0)
    assert isinstance(TypeAdapter(transport.ResultProjectionConsent).validate_python(raw),transport.TableProjectionConsent)
    for key in ('confirm_table_projection','plan_hash','program_hash','table_columns','table_row_limit'):
        missing=deepcopy(raw);missing.pop(key)
        with pytest.raises(ValidationError):transport.TableProjectionConsent.model_validate(missing)
    for change in (dict(confirm_table_projection=1),dict(table_columns=['named','named']),dict(table_row_limit=-1),dict(max_calls=3)):
        with pytest.raises(ValidationError):transport.TableProjectionConsent.model_validate(raw|change)


def test_generic_facts_are_metadata_only_and_use_the_approved_plan_source(result_case):
    e=result_case
    assert e.f.read(e.project)['dataset_id'] is None
    reservation=reserved(e)
    assert reservation['created'] and reservation['view']['state']=='pending'
    facts=reservation['packets']['data']['evidence']['facts']
    assert set(facts)=={'source','program','output','limitations','sample_footer'}
    assert facts['output']['rows']==600
    text=canonical(facts)
    assert 'preview' not in text and 'values' not in text
    assert '599.0' not in text and 'snapshot.parquet' not in text


def test_explicit_exact_columns_use_all_actual_rows_and_real_opinions(result_case,monkeypatch):
    e=result_case
    reservation=reserved(e)
    original=deepcopy(reservation['packets'])
    wires=[]
    def sender(route,packet,output,*,before_send,build_messages):
        before_send();wires.append(deepcopy(packet))
        if 'choices' in packet:
            raw={key:list(value) for key,value in packet['choices'].items()}
        else:
            role='data' if len(wires)==1 else 'method'
            assert packet['output']['rows']==600
            assert packet['output']['projected_columns']==['other']
            assert len(packet['output']['values'])==600
            assert packet['output']['values'][-1]==dict(other=599.0)
            raw=dict(status='ok',opinion=role+' actual scoped opinion.',
                refs=['source','output'] if role=='data' else ['program','output','limitations'],
                unresolved=['Actual unresolved point.'] if role=='method' else [])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(model_channel,'send_once',sender)
    provider=transport.ResultTransport(e.f,e.project,e.approval,consent_for(e),e.chain,1)
    for role in ('data','method'):
        packet=reservation['packets'][role]
        raw=provider.role(role,packet)
        with e.ws.connection() as db:
            review.collect(db,e.ws.root,e.project,e.approval,role=role,binding=packet['binding'],reply=raw)
    with e.ws.connection() as db:summary=review.summary_packet(db,e.ws.root,e.project,e.approval)
    assert any('data actual scoped opinion.' in x for x in summary['choices']['answered'].values())
    assert any('method actual scoped opinion.' in x for x in summary['choices']['answered'].values())
    assert any('Actual unresolved point.' in x for x in summary['choices']['unresolved'].values())
    raw=provider.summary(summary)
    with e.ws.connection() as db:
        view=review.summarize(db,e.ws.root,e.project,e.approval,binding=summary['binding'],reply=raw)
    assert view['state']=='partial' and len(wires)==3
    assert reservation['packets']==original
    with e.ws.connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM model_receipts WHERE json_extract(result,\'$.status\')=\'returned\'').fetchone()[0]>=3


@pytest.mark.parametrize('denial',['old','rows','plan','program','column','tamper','source'])
def test_missing_or_wrong_table_scope_never_sends_values(result_case,monkeypatch,denial):
    e=result_case
    packet=reserved(e)['packets']['data']
    consent=consent_for(e)
    if denial=='old':consent=transport.ObservationProjectionConsent(confirm_projection=True,max_calls=None,max_tokens=None,max_cost_micros=None)
    elif denial=='rows':consent=consent_for(e,table_row_limit=599)
    elif denial=='plan':consent=consent_for(e,plan_hash='f'*64)
    elif denial=='program':consent=consent_for(e,program_hash='f'*64)
    elif denial=='column':consent=consent_for(e,table_columns=['not-output'])
    monkeypatch.setattr(model_channel,'send_once',lambda *a,**k:pytest.fail('Unauthorized table values sent'))
    with pytest.raises(ValueError):
        provider=transport.ResultTransport(e.f,e.project,e.approval,consent,e.chain,1)
        if denial=='tamper':(e.directory/'published/result_table.parquet').write_bytes(b'changed')
        elif denial=='source':e.f.register_dataset(e.f._source(e.plan['dataset_id']).model_copy(update={'research_allowed':False}))
        provider.role('data',packet)



def test_table_reference_correction_uses_its_own_required_evidence(result_case,monkeypatch):
    from app.research_lab import result_ref_correction as correction
    e=result_case
    packet=reserved(e)['packets']['data']
    raw=dict(status='ok',opinion='Actual opinion stays unchanged.',refs=['wrong'],unresolved=[])
    def sender(route,packet,output,*,before_send,build_messages):
        before_send()
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(model_channel,'send_once',sender)
    provider=transport.ResultTransport(e.f,e.project,e.approval,consent_for(e,allow_ref_correction=True),e.chain,1)
    actual=provider.role('data',packet)
    with e.ws.connection() as db:
        view=review.collect(db,e.ws.root,e.project,e.approval,role='data',binding=packet['binding'],reply=actual,journal_rejection=True)
    assert view['roles'][0]['status']=='rejected'
    with e.ws.connection() as db:
        order=correction.reserve(db,e.ws.root,e.project,e.approval,'data',provider.role_grants['data'])
    assert order['required_refs']==['output','source']
    with e.ws.connection() as db:
        assert correction.receive(db,e.ws.root,e.project,e.approval,'data',provider.role_grants['data'],
            order['binding'],dict(raw,refs=['source','output']))=='accepted_refs_only'
