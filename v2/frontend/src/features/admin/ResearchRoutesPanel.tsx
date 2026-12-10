import { useEffect, useState } from 'react';
import { ArrowRight, GitBranch, RotateCcw, Save } from 'lucide-react';
import { readWorkflowRoutes, saveWorkflowRoutes, type WorkflowRouteChanges,
  type WorkflowRoutes } from '../../api/client';
import { LlmSlotHealthCard } from '../../components/admin/LlmSlotHealthCard';
import './workflowRoutes.css';

type Node = {title:string; detail?:string; task?:string};
type Lane = {title:string; from?:string; nodes:Node[]};
type Workflow = {title:string; lanes:Lane[]};
const workflows: Workflow[] = [
  {title:'新闻处理',lanes:[
    {title:'每日新闻',nodes:[
      {title:'采集与去重',detail:'按水位拉取，合并同源重复'},
      {title:'事件解析',task:'source'},
      {title:'多通道召回',detail:'词法、向量与图谱索引'},
      {title:'图谱筛选',detail:'入口、横向、纵向、个股终点',task:'screening'},
      {title:'文章轻导航',task:'navigation'},
      {title:'研究页展示',detail:'展示关联与待研究结果'},
    ]},
    {title:'宏观分支',from:'事件解析 → 研究页展示',nodes:[
      {title:'宏观资格',task:'eligibility'}, {title:'宏观共享解释',task:'shared'},
    ]},
    {title:'用户主动发起',from:'研究页展示',nodes:[
      {title:'按需精读',task:'research'},
      {title:'知识变更集',detail:'预览后由用户采纳'},
    ]},
  ]},
  {title:'领域与图谱建设',lanes:[
    {title:'领域与对象建设',nodes:[
      {title:'对话生成领域与产业链',task:'L0a_domain_wizard'},
      {title:'身份消歧',task:'object_identity_resolve_v1'},
      {title:'对象画像',task:'object_profile_extract_v1'},
      {title:'对象简卡',task:'card'},
      {title:'关系提案',task:'object_relation_proposal_v1'},
      {title:'发布与索引',detail:'验证绑定、出处和画像版本'},
    ]},
    {title:'按需协作与预览',nodes:[
      {title:'市场发现配置协作',task:'L0a_domain_wizard'},
      {title:'题材预览问答',task:'L0b_preview_chat'},
    ]},
  ]},
  {title:'研究与知识',lanes:[
    {title:'研究结果',nodes:[{title:'已保存研究事实',detail:'读取事件、归因和收益记录'},
      {title:'研究事件报告',task:'L5_research_event_report'}]},
    {title:'简报阅读',nodes:[{title:'每日简报',detail:'程序组织结构化数据'},
      {title:'简报点评',task:'L5_daily_brief_comment'}]},
    {title:'综合研究',nodes:[{title:'研究综合',task:'research_synthesis_v1'},
      {title:'知识变更集',detail:'预览后由用户采纳'}]},
    {title:'证据整理',nodes:[{title:'影响机制解释',task:'impact_mechanism_v1'},
      {title:'知识摘要提案',task:'knowledge_patch_v1'}]},
    {title:'系统诊断',nodes:[
      {title:'异常证据复核',task:'L1_exception_evidence_review'},
    ]},
    {title:'数据源探针',nodes:[
      {title:'模型 JSON 连通测试',task:'L0b_v2_data_source_audit_smoke'},
    ]},
  ]},
];

const modelNames: Record<string,string> = {
  'qwen3.7-flash':'Qwen3.7-Flash','deepseek-flash':'DeepSeek Flash',
  'ark-deepseek':'DeepSeek（方舟）','agnes-2.5-flash':'Agnes 2.5 Flash','glm-4.7-flash':'GLM-4.7-Flash',
};
const modelName = (id:string) => modelNames[id]||id;

export function ResearchRoutesPanel() {
  const [data,setData]=useState<WorkflowRoutes|null>(null);
  const [changes,setChanges]=useState<WorkflowRouteChanges>({});
  const [tab,setTab]=useState(0);
  const [saving,setSaving]=useState(false);
  const [error,setError]=useState('');
  const [saved,setSaved]=useState(false);
  const dirty=Object.keys(changes).length>0;
  useEffect(()=>{
    let active=true;
    readWorkflowRoutes().then(value=>{if(active)setData(value);}, reason=>{if(active)setError(String(reason));});
    return ()=>{active=false;};
  },[]);
  async function save(event:React.FormEvent) {
    event.preventDefault();
    if(!dirty||saving)return;
    setSaving(true);setError('');
    try {setData(await saveWorkflowRoutes(changes));setChanges({});setSaved(true);}
    catch(reason){setError(String(reason));}
    finally{setSaving(false);}
  }
  function change(task:'research'|'screening', value:string, current:string) {
    setSaved(false);
    setChanges(old=>{
      const next={...old};
      if(value===current) delete next[task];
      else if(task==='research'&&(value==='qwen'||value==='deepseek')) next.research=value;
      else if(task==='screening'&&(value==='jev'||value==='deepseek')) next.screening=value;
      return next;
    });
  }
  return <section className="route-workspace" aria-labelledby="route-heading">
    <h3 id="route-heading">任务路由与槽位体检</h3>
    <LlmSlotHealthCard />
    <nav className="route-tabs" aria-label="工作流">
      {workflows.map((flow,i)=><button key={flow.title} type="button" aria-pressed={tab===i}
        onClick={()=>setTab(i)}>{flow.title}</button>)}
    </nav>
    {error&&<p role="alert">{error}</p>}
    {!data&&!error&&<p role="status">正在读取任务路由…</p>}
    {data&&<form onSubmit={save}>
      <div className="route-catalog-status">
        <small>配置状态：{data.configured_scope}</small>
        <small>执行记录：{data.execution_source}</small>
      </div>
      {workflows[tab].lanes.map(lane=><section key={lane.title} className="route-lane" aria-label={lane.title}>
        <header><h4>{lane.title}</h4>{lane.from&&<small><GitBranch size={14}/>{lane.from}</small>}</header>
        <ol className="route-flow">
          {lane.nodes.map((node,i)=>{
            const task=node.task ? data.tasks[node.task] : undefined;
            const key=task?.editable&&(node.task==='screening'||node.task==='research') ? node.task : null;
            const value=(key&&changes[key])||task?.current;
            const option=task?.options.find(item=>item.id===value);
            return <li key={node.title} className={task?'route-node route-node-model':'route-node'}>
              {i>0&&<ArrowRight className="route-arrow" size={15} aria-hidden="true"/>}
              <h5>{node.title}</h5>
              {node.detail&&<small>{node.detail}</small>}
              {task&&<>
                <small>{key?'可编辑默认路线':'配置管理 · 只读'}</small>
                <label>{key?'默认模型':'配置模型'}<select aria-label={node.title+'模型'} value={value} disabled={saving||!key}
                  onChange={e=>{if(key)change(key,e.target.value,task.current);}}>
                  {!option&&<option value={value} disabled>未识别的路线</option>}
                  {task.options.map(item=><option key={item.id} value={item.id} disabled={!item.configured}>
                    {modelName(item.model)}{!item.configured?'（未配置）':''}</option>)}
                </select></label>
                {option?.mode==='不适用' ? <small>路线固定模式：不适用</small> :
                  option&&<label>路线固定模式<select aria-label={node.title+'思考模式'} value={option.mode} disabled>
                    <option>{option.mode}</option></select></label>}
                {option&&<small>{option.configured?'已配置（未探测）':'未配置'}</small>}
                {value!==task.current&&<small className="route-draft">未保存默认 · 已保存 {modelName(task.options.find(item=>item.id===task.current)?.model||task.current)}</small>}
                {option&&<details><summary>路线元信息</summary><dl className="route-metadata">
                  <dt>配置归属</dt><dd>{task.config_source}</dd>
                  <dt>生效范围</dt><dd>{task.execution_scope}</dd>
                  <dt>契约</dt><dd>{option.contract}</dd>
                  <dt>渠道规则</dt><dd>{option.provider_policy}</dd>
                  <dt>模式归属</dt><dd>{option.mode_scope}</dd>
                  <dt>验证状态</dt><dd>{option.validation==='adopted'?'既有验收已采用':'现行配置，非替代模型验收'}</dd>
                  <dt>依据</dt><dd>{option.validation_ref}</dd>
                  {option.route_order&&<><dt>配置优先顺序</dt>
                    <dd>{option.route_order.length?option.route_order.map(modelName).join(' → '):'未登记'}</dd></>}
                </dl></details>}
              </>}
            </li>;
          })}
        </ol>
      </section>)}
      <footer className="action-row route-actions">
        <button className="quiet-button" type="submit" disabled={!dirty||saving}><Save size={15}/>{saving?'保存中…':'保存设置'}</button>
        {dirty&&<button className="quiet-button" type="button" disabled={saving} onClick={()=>setChanges({})}><RotateCcw size={15}/>撤销修改</button>}
        <small role="status">{dirty?'有未保存的默认路线':saved?'默认已保存；既有任务和对话不变':''}</small>
      </footer>
    </form>}
  </section>;
}
