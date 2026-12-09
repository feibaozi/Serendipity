"""Use existing paid preview diagnostics to expose the pre-prototype purpose boundary.

These are fixed engineering evidence chains, not prototype execution or plan-input tests.
"""
from contextlib import closing
import getpass
import json
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.api import research_intraday_plan
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import intraday_catalogue, intraday_selection, team_consultation as peer, team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_prototype_core import spec as prototype_spec


def _exercise_source_chain(env,tmp_path,monkeypatch,*,layers,mixed,prototype=False):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：核设计诊断的用途边界。',env.d['dataset_id'])
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(intraday_catalogue,'SOURCE_ROOT',tmp_path)
    directory=tmp_path/'cn_sw_index/index_info/full'
    directory.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=['801780.SI'],index_name=['合成目录'],index_type=['L1'])),directory/'all.parquet')
    intraday_selection.select(root,project,[('industry_directory','all')])
    chain=ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=600,
                                      mode='live',team_authorization='f'*64)
    question,materials,version,path=rounds.context(root,project)
    first=compile_jobs(question,dict(initial_answer='先核设计工具诊断的适用范围。',minimum_delivery='保留设计依据和限制。',
        assignments=[dict(task_ref='source',role='data',goal='核设计诊断与观测的边界。',completion_criteria='保留真实来源。',
                          refs=['dataset','intraday_catalogue'],depends_on=[])]),review_version=version,allowed_refs=materials)
    task_id=first['assignments'][0]['task_id']
    with closing(sqlite3.connect(path)) as db,db:
        dispatch.start(db,version,question=question,materials=materials,first_reply=first)
        parent=dispatch.dispatch(db,version,task_id)
    state=dict(calls=[],parent_ref=None,nested_ref=None,tool_ref=None)
    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        state['calls'].append(slot)
        if slot=='data':
            if state['parent_ref'] is None:
                raw=dict(ask_role=dict(role='method',question=('核对合成样例支持哪些设计判断。' if prototype else '核对预检拒绝回执说明了什么。'),
                    decision_use='据此保留设计限制。',refs=['intraday_catalogue'],continuation=None))
            else:
                raw=dict(observed=('合成样例通过证明正式研究观测结果已成立。' if prototype else '预检的参数拒绝证明正式研究观测结果已成立。'),
                         refs=[state['parent_ref']]+(['dataset'] if mixed else []),limits=[])
        elif slot=='method':
            intent=(dict(op='prototype_run',prototype=prototype_spec()) if prototype else dict(op='preview_recipe',recipe=dict(operations=[])))
            raw=(dict(tool_request=intent) if state['nested_ref'] is None else
                 dict(status='supported',finding=('同事复查了合成样例，尚不证明真实研究效果。' if prototype else '同事复查了设计诊断。'),refs=[state['nested_ref']]+(['dataset'] if mixed else [])))
        elif slot=='tool_method':
            receipt=json.loads(messages[-1]['content'])
            if prototype:
                assert receipt['local_tool_receipt']['status']=='matched'
                assert receipt['local_tool_receipt']['sample_scope']=='synthetic_only'
                assert receipt['local_tool_receipt']['execution']['kind']=='executed'
            else:
                assert receipt['local_tool_receipt']['status']=='rejected'
            state['tool_ref']=receipt['source_ref']
            raw=(dict(status='supported',finding=('该合成样例的实际输出符合预期，仅支持设计复查。' if prototype else '参数预检拒绝了空操作清单。'),refs=[state['tool_ref']]+(['dataset'] if mixed else []))
                 if layers==1 else dict(ask_role=dict(role='observer',question='复查这份设计诊断的限制。',
                     decision_use='据回信保留方法设计限制。',refs=[state['tool_ref']],continuation=None)))
        else:
            assert slot=='observer'
            raw=dict(status='supported',finding=('样例只证明这份合成输入下的行为，不能推出真实效果。' if prototype else '诊断只说明设计参数不合合同。'),refs=[state['tool_ref']]+(['dataset'] if mixed else []))
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    provider=transport.team_provider(root,project,confirm_external=True,review_version=version)
    ask=provider.role('data',parent)
    with closing(sqlite3.connect(path)) as db,db:
        request=peer.submit_task(db,version,parent['binding'],ask['ask_role'])
        helper=dispatch.dispatch(db,version,request['task_id'])
    intent=provider.role('method',helper)
    result=tools.accept(root,project,version,helper['task_id'],helper['binding'],chain,1,intent,turn=0)
    reply=provider.tool_turn('method',helper,0,result)
    producer=transport.confirm_tool_completion(root,project,version,chain,helper,0,reply)
    if layers==2:
        with closing(sqlite3.connect(path)) as db,db:
            nested=peer.submit_task(db,version,helper['binding'],reply['ask_role'])
            nested_packet=dispatch.dispatch(db,version,nested['task_id'])
        nested_reply=provider.role('observer',nested_packet)
        with closing(sqlite3.connect(path)) as db,db:
            dispatch.collect(db,version,nested_packet['task_id'],binding=nested_packet['binding'],reply=nested_reply)
            state['nested_ref']='peer:'+nested['request_id']
            helper=dispatch.dispatch(db,version,request['task_id'])
        reply=provider.role('method',helper)
        producer=None
    with closing(sqlite3.connect(path)) as db,db:
        dispatch.collect(db,version,helper['task_id'],binding=helper['binding'],reply=reply,producer=producer)
        state['parent_ref']='peer:'+request['request_id']
        resumed=dispatch.dispatch(db,version,task_id)
    observation=provider.role('data',resumed)
    with closing(sqlite3.connect(path)) as db,db:
        source=tools.validate_source(db,version,state['tool_ref'])
        assert source['evidence_kind']==('synthetic_prototype' if prototype else 'capability_diagnostic')
        roots=peer.evidence_roots(db,version,state['parent_ref'])
        assert roots[state['tool_ref']]==source['evidence_kind']
        assert peer.has_material_basis(db,version,state['parent_ref']) is False
        if mixed:
            assert roots['dataset']=='availability_evidence'
        # The tool operation and helpers are legitimate; only observational use is denied.
        with pytest.raises(ValueError,match='source|diagnostic|observational|prototype|design'):
            dispatch.collect(db,version,task_id,binding=resumed['binding'],reply=observation)
    assert state['calls']==['data','method','tool_method']+(['observer','method'] if layers==2 else [])+['data']
    if prototype:
        assert state['tool_ref'].startswith('prototype:')
        for ref in (state['tool_ref'],state['tool_ref'].removeprefix('prototype:')):
            with pytest.raises(ValueError):
                research_intraday_plan.preview(root,project=project,chain=chain,round_number=1,review_version=version,
                    result_refs=[ref],anchor='000001.XSHE',peers=['000002.XSHE'],minimum_coverage=1.0)
        assert ResearchChain(env.ws).read(chain)['usage']['compute_attempts']==0


@pytest.mark.parametrize('layers,mixed', [(1,False),(1,True),(2,True)])
def test_paid_design_diagnostic_cannot_become_observation_through_peer(env,tmp_path,monkeypatch,layers,mixed):
    _exercise_source_chain(env,tmp_path,monkeypatch,layers=layers,mixed=mixed)


@pytest.mark.parametrize('layers,mixed', [(1,False),(1,True),(2,True)])
def test_actual_prototype_source_cannot_become_observation_or_plan_input(env,tmp_path,monkeypatch,layers,mixed):
    _exercise_source_chain(env,tmp_path,monkeypatch,layers=layers,mixed=mixed,prototype=True)
