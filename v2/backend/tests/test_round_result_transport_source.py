"""Current approved-plan source identity, without granting any model send."""
import json

import pytest

from app.api import research_result_transport as transport
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import canonical,seal
from test_registered_table_run_results import table_result,env


@pytest.mark.parametrize('change',['none','epoch','source_permission','approval','plan'])
def test_unbound_session_review_uses_actual_approved_plan_source_and_rechecks_authority(table_result,change):
    e=table_result
    assert e.f.read(e.project)['dataset_id'] is None
    e.f.access.live_enabled=True
    chain=ResearchChain(e.ws).create(e.project,TEAM_OBSERVATION_LIMITS,confirmed_by=e.f.owner,
        ttl_seconds=600,mode='live',team_authorization='a'*64)
    consent=transport.TableProjectionConsent(confirm_projection=True,confirm_table_projection=True,
        max_calls=None,max_tokens=None,max_cost_micros=None,plan_hash=e.plan['plan_hash'],
        program_hash=seal(e.plan['execution_spec']['program']),
        table_columns=['order','value','other'],table_row_limit=600)
    before=e.ws.db_path.read_bytes()
    provider=transport.ResultTransport(e.f,e.project,e.approval,consent,chain,1)
    assert provider.dataset==e.plan['dataset_id']
    assert provider.release()['dataset']==e.plan['dataset_id']
    assert e.ws.db_path.read_bytes()==before and e.f.read(e.project)['dataset_id'] is None
    if change=='none':
        provider._guard(None)
        return
    if change=='epoch':
        e.f.answer(e.project,'Changed intent.',expected_epoch=0,targets=['population'])
    elif change=='source_permission':
        e.f.register_dataset(e.f._source(provider.dataset).model_copy(update={'research_allowed':False}))
    else:
        table='flow_v2_approvals' if change=='approval' else 'flow_v2_plans'
        field='approval_id' if change=='approval' else 'project_id'
        key=e.approval if change=='approval' else e.project
        with e.ws.connection() as db:
            document=json.loads(db.execute(f'SELECT document FROM {table} WHERE {field}=?',(key,)).fetchone()[0])
            document['epoch']=100
            db.execute(f'UPDATE {table} SET document=? WHERE {field}=?',(canonical(document),key))
    with pytest.raises(ValueError):provider._guard(None)
    assert e.f.read(e.project)['dataset_id'] is None
