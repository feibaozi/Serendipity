import json
from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.object_graph.creation import ObjectProposal, initialize_saved_domain_objects
from app.object_graph.manual import Decision, decide, review
from app.object_graph.repository import create_object
from app.object_graph.models import ObjectDraft
from app.object_graph.service import domain_context
from app.db import connection
from test_object_graph_workflow import graph_world, save_domain, initialize, runtime
from app.object_graph import workflow


def test_single_definition_derived_not_independently_supplied():
    proposal=ObjectProposal(kind='product_technology',name='Memory',definition='Memory product',identity={'scope':'All given uses'})
    body=proposal.object_draft([{'source_kind':'user_confirmation','source_ref':'test','statement':'Given product'}])
    assert body.definition==body.identity['definition']
    with pytest.raises(ValidationError):
        ObjectProposal.model_validate({**proposal.model_dump(),'identity':{'definition':'Different product','scope':'All given uses'}})


def test_saved_node_description_comes_from_master_definition(creation_stock_registry):
    from app.domains.configuration import validate_domain_draft
    from test_domain_configuration import _draft
    yaml_text,json_text=_draft()
    result=validate_domain_draft('demo_domain',yaml_text,json_text)
    assert result['passed'],result['issues']
    saved=json.loads(result['normalized_chain_json'])
    for layer in saved['layers']:
        for node in layer['nodes']:
            assert node['description']==node['object_identity']['proposal']['definition']
    saved['layers'][0]['nodes'][0]['description']='Different object supplied independently'
    invalid=validate_domain_draft('demo_domain',yaml_text,json.dumps(saved))
    assert not invalid['passed']
    assert any(i['code']=='OBJECT_DEFINITION_CONFLICT' for i in invalid['issues'])


@pytest.mark.parametrize('action',['new','reuse'])
def test_manual_decision_atomic_repeat_and_no_identity_model(graph_world,monkeypatch,action):
    root,calls=graph_world
    save_domain(root,'alpha',[('Power','Power supply units')])
    selected=None
    if action=='reuse':
        selected=create_object(ObjectDraft(kind='product_technology',name='Existing power',definition='Power supply units',
            identity={'definition':'Power supply units','scope':'Power supply units'},
            evidence=[{'source_kind':'user_confirmation','source_ref':'fixture','statement':'Original identity'}]))['object']['object_id']
    state=review('alpha');assert len(state['items'])==1
    request=Decision(domain_id='alpha',node_id='n0',config_hash=state['config_hash'],expected_binding_id=None,
                     action=action,object_id=selected,confirm=True)
    result=decide(request)
    assert result['created']
    assert decide(request)['created'] is False
    assert initialize_saved_domain_objects('alpha')['llm_calls']==0
    assert not calls['identity']
    assert review('alpha')['items']==[]
    wrong=request.model_copy(update={'config_hash':'changed'})
    with pytest.raises(ValueError,match='configuration_changed'):decide(wrong)
    with pytest.raises(ValidationError):Decision.model_validate({**request.model_dump(),'confirm':False})


def test_metadata_new_source_does_not_change_stock_identity_or_graph(graph_world):
    root,calls=graph_world
    save_domain(root,'alpha',[('Power','Power supply units')],stock=True)
    initialize('alpha');first=workflow.complete_domain_graph('alpha');before=deepcopy(calls)
    conn=connection.get_conn()
    conn.execute("UPDATE stock_basic_v2 SET fetched_at='2026-11-04',raw_hash='new hash'")
    conn.execute("INSERT INTO stock_basic_v2(stock_code,stock_name,ts_code,exchange,source_id,fetched_at) VALUES('600000','Fixture company','600000.SH','SSE','new_provider','2026-11-04')")
    conn.commit();conn.close()
    assert workflow.domain_graph_readiness('alpha')['status']=='ready'
    assert workflow.complete_domain_graph('alpha')['network_id']==first['network_id']
    assert calls==before
    conn=connection.get_conn()
    conn.execute("UPDATE stock_basic_v2 SET exchange='SZSE' WHERE source_id='new_provider'")
    conn.commit();conn.close()
    assert workflow.domain_graph_readiness('alpha')['error_code']=='stock_record_exchange_mismatch'
