from types import SimpleNamespace
from pathlib import Path
import json

import pytest
import yaml
from openai.types.chat import ChatCompletion

from app.llm.task_router import V2LLMTaskRouter  # Establish the shared import root.
from app.db.connection import get_conn
from app.shared.llm.cost_tracker import CostTracker
from app.shared.llm.key_pool import KeyPool, KeySlot
from app.shared.llm.llm_gateway import LLMGateway
from app.shared.llm.task_router import LLMTask


TEXT = '## 复盘结论\n事实有限，仅依据已有保存记录进行复盘，不将未结算周期视为已经验证的结果。\n## 主要驱动\n仅依据已有记录。\n## 贡献个股\n已有两股。\n## 风险与数据缺口\n周期不足。\n## 后续观察\n查看结算。'


def task():
    return LLMTask(task_type='L5_research_event_report',domain_id='fixture',
                   messages=[{'role':'user','content':'fixture'}],max_tokens=4096)


def test_project_report_prefers_deepseek_without_changing_other_tasks(monkeypatch):
    path = Path(__file__).resolve().parents[3] / 'config/llm_routing.yaml'
    config = yaml.safe_load(path.read_text(encoding='utf-8'))
    for model in config['available_models'].values():
        if model.get('api_key_env'):
            monkeypatch.setenv(model['api_key_env'], 'fixture-key')
    pool = KeyPool(gateway=SimpleNamespace(models=config['available_models']),config_path=str(path))
    candidates = ['agnes-2.5-flash','deepseek-flash','glm-4.7-flash']
    slots = pool.eligible_slots('L5_research_event_report','ai_server',candidates)
    assert [slot.slot_id for slot in slots] == ['deepseek_flash','agnes_primary','glm_batch']
    assert pool.eligible_slots('L5_daily_brief','ai_server',candidates)[0].slot_id == 'agnes_primary'
    assert pool.eligible_slots('L5_governance_digest','ai_server',candidates)[0].slot_id == 'agnes_primary'


@pytest.mark.parametrize('budget', [4096,65500,393216])
def test_structured_gateway_keeps_empty_response_usage_and_disables_sdk_retry(monkeypatch,budget):
    captured = {}
    response = ChatCompletion(id='fixture',object='chat.completion',created=1,model='actual',
        choices=[{'index':0,'finish_reason':'length','message':{'role':'assistant','content':None}}],
        usage={'prompt_tokens':100,'completion_tokens':4096,'total_tokens':4196,
               'completion_tokens_details':{'reasoning_tokens':4096}})

    class Client:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def create(self, **kwargs):
            captured['request'] = kwargs
            return response

    monkeypatch.setattr('openai.OpenAI',Client)
    gateway = LLMGateway.__new__(LLMGateway)
    gateway.models = {'fixture':{'max_output':393216,'api_endpoint':'https://example.invalid/v1'}}
    gateway._resolve_api_key = lambda _: 'fixture-key'
    gateway.is_model_active = lambda _: True
    gateway.get_task_temperature = lambda *_: .1
    gateway._cost_month = 0
    gateway.cost_tracker = CostTracker()
    monkeypatch.setattr('app.shared.llm.llm_gateway.check_compatibility',lambda *_: [])
    reply = gateway.call_model_response('fixture',task().messages,task_id=task().task_type,max_tokens=budget)
    assert captured['max_retries'] == 0
    assert captured['request']['max_tokens'] == budget
    assert reply['finish_reason'] == 'length' and reply['content'] == ''
    assert reply['usage']['completion_tokens_details']['reasoning_tokens'] == 4096
    assert len(gateway.cost_tracker.calls) == 1


class Pool:
    def __init__(self):
        self.slots = [KeySlot(name,name) for name in ('a','b','c')]
    def eligible_slots(self, *_): return self.slots + [self.slots[0]]
    def get_selection_reason(self, *_): return 'fixture'


class Gateway:
    def __init__(self, replies):
        self.replies,self.calls,self.budgets = iter(replies),[],[]
        self.models = {'a':{'max_output':65500},'b':{'max_output':393216},'c':{'max_output':4096}}
    def get_task_chain(self, *_): return ['a','b','c']
    def call_model_response(self, model, *args, **kwargs):
        self.calls.append(model)
        self.budgets.append(kwargs['max_tokens'])
        result = next(self.replies)
        if isinstance(result,Exception): raise result
        return {'model':model,'sent_max_tokens':kwargs['max_tokens'],**result}
    def chat(self, *_args, **_kwargs): pytest.fail('No automatic gateway fallback')


def run(gateway, validator=lambda _: None):
    from app.llm.report_runner import run_report_task
    router = SimpleNamespace(gateway=gateway,pool=Pool(),runtime={'default_timeout_sec':1})
    return run_report_task(router,task(),validator)


@pytest.mark.parametrize(('finish','content','category'),[
    ('length',TEXT,'output_truncated'),('stop','','empty_response'),(None,TEXT,'incomplete_response')])
def test_noncomplete_reply_stops_without_fallback_and_preserves_receipt(finish,content,category):
    gateway = Gateway([{'finish_reason':finish,'content':content,'usage':{'completion_tokens':4096}}])
    result = run(gateway)
    assert result['status']=='failed' and result['error_category']==category
    assert gateway.calls==['a']
    with get_conn() as conn:
        row=conn.execute('SELECT status,output_text,output_json FROM llm_task_run_v2').fetchone()
    assert row['status']=='failed' and row['output_text']==content
    assert '4096' in row['output_json']


def test_bad_application_output_is_never_a_success_or_hidden_retry():
    gateway=Gateway([{'finish_reason':'stop','content':'Missing chapters','usage':{'completion_tokens':5}}])
    def reject(_): raise ValueError('required_sections_missing')
    result=run(gateway,reject)
    assert result['status']=='failed' and result['error_category']=='invalid_report'
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM llm_task_run_v2 WHERE status='success'").fetchone()[0]==0
    assert gateway.calls==['a']


def test_transport_failures_try_each_explicit_model_once_and_stop():
    class Unavailable(Exception): status_code=402
    gateway=Gateway([Unavailable(),Unavailable(),Unavailable()])
    assert run(gateway)['status']=='failed'
    assert gateway.calls==['a','b','c']
    assert gateway.budgets==[65500,393216,4096]
    with get_conn() as conn:
        receipts = [json.loads(row[0])['response_receipt'] for row in
                    conn.execute('SELECT output_json FROM llm_task_run_v2 ORDER BY task_run_id')]
    assert [r['requested_max_tokens'] for r in receipts]==[65500,393216,4096]


def test_transport_failure_can_recover_on_next_explicit_model():
    class Unavailable(Exception): status_code=402
    gateway=Gateway([Unavailable(),{'finish_reason':'stop','content':TEXT,'usage':{'completion_tokens':100}}])
    result=run(gateway)
    assert result['status']=='success' and gateway.calls==['a','b']
    with get_conn() as conn:
        assert [r[0] for r in conn.execute('SELECT status FROM llm_task_run_v2 ORDER BY task_run_id')]==['failed','success']


def test_old_generic_report_route_is_not_an_escape_hatch():
    router=V2LLMTaskRouter.__new__(V2LLMTaskRouter)
    with pytest.raises(ValueError,match='validated_report'):
        router.run_task(task())


def test_report_ignores_unvalidated_old_router_cache():
    from app.llm import task_store
    old = task_store.insert_run(task(),model='a',key_slot='a',status='running')
    task_store.update_run(old,status='success',output_text='Incomplete old answer')
    gateway=Gateway([{'finish_reason':'stop','content':TEXT,'usage':{'completion_tokens':100}}])
    assert run(gateway)['status']=='success'
    assert gateway.calls==['a']


def test_saved_report_is_the_only_success_cache_and_repeated_call_uses_no_model(monkeypatch):
    from app.db.connection import init_db
    from app.research import event_report
    from app.shared.llm.task_router import llm_error_label
    init_db()
    with get_conn() as conn:
        conn.execute("""INSERT INTO research_event_v2
            (research_event_id,event_time,event_type,domain_id,theme_id,status,metadata_json,created_at)
            VALUES ('re-cache','2026-09-30','theme_push','fixture','fixture','active','{}','2026-10-29')""")
        conn.commit()
    facts={'research_event_id':'re-cache','event':{'domain_id':'fixture'},'source_dates':['2026-09-30']}
    monkeypatch.setattr(event_report,'_facts_from_event',lambda _: facts)
    gateway=Gateway([{'finish_reason':'stop','content':TEXT,'usage':{'completion_tokens':100}}])
    router=V2LLMTaskRouter.__new__(V2LLMTaskRouter)
    router.gateway,router.pool,router.runtime=gateway,Pool(),{}
    monkeypatch.setattr(event_report,'load_shared_router',lambda:(LLMTask,lambda:router,llm_error_label))
    first=event_report.run_research_event_report('re-cache')
    second=event_report.run_research_event_report('re-cache')
    assert first['ok'] and second['ok']
    assert first['data']['report_id']==second['data']['report_id']
    assert first['data']['content']==TEXT and gateway.calls==['a']
    with get_conn() as conn:
        assert conn.execute('SELECT COUNT(*) FROM research_event_ai_report_v2').fetchone()[0]==1
        assert conn.execute('SELECT COUNT(*) FROM llm_task_run_v2').fetchone()[0]==1
