"""Public, task-specific route options backed by the existing executors."""
import yaml

from app.db.connection import get_project_root
from app.llm.profile_store import RECOMMENDED_NODE_HINTS
from app.llm.prompts.registry import get_prompt_contract
from app.llm.slot_health import get_llm_slot_health
from app.news_policy import driver_eligibility, event_profile, market_drivers, navigation, research
from app.news_policy.model_transport import jev_keys, numbered_keys, settings
from app.news_policy.research_routes import route_options
from app.news_policy.screening_route import CONTRACTS, screening_default
from app.object_graph.cards import VERSION as CARD_VERSION


ROUTED_TASKS = (
    'L0a_domain_wizard', 'L0b_preview_chat', 'object_identity_resolve_v1',
    'object_profile_extract_v1', 'object_relation_proposal_v1',
    'object_edge_role_classify_v1',
    'research_synthesis_v1', 'L5_research_event_report', 'L5_daily_brief_comment',
    'knowledge_patch_v1', 'impact_mechanism_v1', 'L1_exception_evidence_review',
    'L0b_v2_data_source_audit_smoke',
)


def option(route, model, mode, configured, *, contract, provider_policy, mode_scope,
           validation='adopted'):
    return {'id':route,'model':model,'mode':mode,'configured':configured,
            'contract':contract,'provider_policy':provider_policy,'mode_scope':mode_scope,
            'validation':validation,
            'validation_ref':'config/llm_routing.yaml' if validation == 'configured' else
                '2026-10-30-news-text-reading-cost-convergence-plan.md#s2-23-routing-closeout'}


def workflow_routes(conn):
    config = settings()
    routing = yaml.safe_load((get_project_root()/'config/llm_routing.yaml').read_text(encoding='utf-8'))
    runtime = routing['llm_runtime']
    models = routing['available_models']
    slots = {slot['slot_id']:slot for slot in runtime['key_slots']}
    def available(model_id):
        model = models.get(model_id) or {}
        key = model.get('api_key_env')
        return bool(model.get('active') and key and (config.get(key) or '').strip())

    catalog = {}
    def task(task_id, current, choices, *, config_source, execution_scope, editable=False):
        catalog[task_id] = {'current':current,'options':choices,'editable':editable,
                            'config_source':config_source,'execution_scope':execution_scope}

    for task_id in ROUTED_TASKS:
        order = runtime.get('task_preferences',{}).get(task_id,{}).get('preferred_slots',[])
        if not order:
            order = [slot_id for slot_id,slot in slots.items()
                     if task_id in slot.get('task_types',[]) or 'L0b' == task_id.split('_',1)[0]
                     and 'L0b_preview_chat' in slot.get('task_types',[])]
        preferred = list(dict.fromkeys(slots[key]['model'] for key in order if key in slots))
        label = preferred[0] if preferred else '现有任务路由'
        contract = get_prompt_contract(task_id)
        task(task_id,'configured',[{**option('configured',label,'按任务路由配置',
            any(available(model) for model in preferred),
            contract=f'{contract.prompt_version} / {contract.schema_version}',
            provider_policy='通用任务路由，渠道以执行回执为准',
            mode_scope='各渠道按原配置执行',validation='configured'), 'route_order':preferred}],
            config_source='config/llm_routing.yaml · llm_runtime',
            execution_scope='沿用通用任务路由与既有任务缓存')

    deepseek = bool(numbered_keys(config,'DEEPSEEK_API_KEY')) and available('deepseek-flash')
    versions = {'source':f'{event_profile.VERSION} / {event_profile.SCHEMA_VERSION}',
                'eligibility':driver_eligibility.VERSION,'navigation':navigation.VERSION,
                'shared':f'{market_drivers.PROMPT_VERSION} / {market_drivers.SCHEMA_VERSION}',
                'card':CARD_VERSION}
    for task_id, contract in versions.items():
        task(task_id,'deepseek',[option('deepseek','DeepSeek Flash',
            '低推理' if task_id == 'source' else '按模型配置',deepseek,
            contract=contract,provider_policy='DeepSeek 官方 → 既有方舟异常路径',
            mode_scope='官方固定 enabled + low；方舟按部署' if task_id == 'source'
                       else '官方按 YAML；方舟按部署')],
            config_source='专用执行器 · model_transport / config/llm_routing.yaml',
            execution_scope='既有成功任务复用，不重做历史判断')
    task('screening',screening_default(conn),[
        option('deepseek','DeepSeek Flash','关闭',deepseek,contract=CONTRACTS['deepseek'],
               provider_policy='DeepSeek 官方独立筛选',mode_scope='固定 disabled'),
        option('jev','Typesafe JEV','不适用',bool(jev_keys(config)),contract=CONTRACTS['jev'],
               provider_policy='Typesafe 官方',mode_scope='决策接口，无独立思考开关')],
        config_source='V2 · news_screening_route_v2；无记录时 NEWS_SCREENING_PROVIDER',
        execution_scope='新文章处理范围采用默认；已有同范围任务固定原路线',editable=True)
    routes = route_options(conn)
    task('research',routes['default_route'],[
        option(item['id'],item['model'],'关闭' if item['id']=='qwen' else '按模型配置',item['configured'],
               contract=research.VERSION,
               provider_policy='百炼 Qwen' if item['id']=='qwen' else 'DeepSeek 官方直连',
               mode_scope='固定 enable_thinking=false' if item['id']=='qwen' else '官方按 YAML')
        for item in routes['routes']],
        config_source='V2 · news_research_route_v2；无记录时 Qwen',
        execution_scope='新对话采用默认或显式选择；追问固定父对话路线',editable=True)
    task('quant_copilot', 'deepseek', [
        option('deepseek', 'DeepSeek Flash', '按凭证配置', deepseek,
               contract='quant_copilot_v1', provider_policy='UI 凭证池优先，回落 .env',
               mode_scope='由所选凭证的 max_tokens 与 Thinking 开关决定')],
        config_source='UI 凭证池 / .env 兜底 · copilot_gateway',
        execution_scope='量化工作坊 AI 副驾四件套（Paper-to-Factor / 投委会诊断 / Alpha-Evolve / BL 草案）')
    task('single_agent_lab', 'deepseek', [
        option('deepseek', 'DeepSeek Flash', '按凭证配置', deepseek,
               contract='single_agent_v1', provider_policy='UI 凭证池优先，回落 .env',
               mode_scope='由所选凭证的 max_tokens 与 Thinking 开关决定')],
        config_source='UI 凭证池 / .env 兜底 · research_lab/model_channel',
        execution_scope='单 Agent 量化研究实验室规划与代码探索')
    return {'tasks':catalog,'slot_health':get_llm_slot_health(conn),
            'recommended_hints':RECOMMENDED_NODE_HINTS,
            'configured_scope':'仅检查本地配置，不代表余额、权限或接口健康',
            'execution_source':'实际模型、渠道与模式以任务执行回执为准；本目录不读取执行记录'}
