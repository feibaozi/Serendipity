import {useEffect,useState,useRef} from 'react';
import {ChevronLeft,ChevronRight,RefreshCw,Pause,Play} from 'lucide-react';
import {readWorkbench, type WorkbenchGraph} from '../../api/workbench';
import './workflowView.css';

type Attempt={status:string|null;started_at:number|null;finished_at:number|null};
type Stage={key:string;title:string;status:string;created_at:number|null;decided_at:number|null;counts:Record<string,number>;note:string};
export type Trace={run_key:string;news_id:string;observed_at:string;news:{title:string;published_at:string;fetched_at:string}|null;
  article:WorkbenchGraph['article'];activity:{active_leases:number;expired_leases:number;unverified_running:number;auto_refresh:boolean;note:string};
  stages:Stage[];source_attempts:Attempt[];events:Array<{event_id:string;claim:string;mode:string}>;
  shared:{status:string;note:string;created_at?:number|null;decided_at?:number|null;attempts:Attempt[];drivers:Array<{driver_key:string;status:string;decided_at:number|null;attempts:Attempt[]}>};
  tasks:{total:number;declared:number;missing:number;offset:number;limit:number;statuses:Record<string,number>;operations:Record<string,number>;
    items:Array<{task_key:string;status:string;operation:string;edge_kind:string|null;edge_id:string|null;source_id:string|null;event_id:string;source_name:string|null;target_name:string|null;target_id:string;decision:string|null;created_at:number;decided_at:number|null;predates_scope:boolean;attempts:Attempt[]}>};
  navigation_jobs:Array<{job_id:string;status:string;created_at:number;decided_at:number|null;object_count:number;attempt_records:number;source_run_key:string;referenced_from_other_scope:boolean}>;
  consumption_receipts:Array<{receipt_id:number;status:string;created_at:number;object_counts:Record<string,number>;objects:Array<{object_id:string;status:string;job_id:string|null;decided_at:number|null}>}>;
  screening_packet_records:number|null;mixed_scope_packets:number;missing:string[]};
const names:Record<string,string>={not_recorded:'未记录',scope_mismatch:'范围不一致',retained:'已保留',succeeded:'成功',success:'成功',complete:'完成',partial:'部分完成',pending:'待完成',running:'运行中',queued:'排队',failed:'失败',expired:'租约过期',no_entry:'无入口候选',not_required:'无需执行',include:'纳入',exclude:'排除',related:'已关联',unknown:'待研究',excluded:'已排除',missing:'未生成',entry:'入口',horizontal:'横向',vertical:'纵向',company:'公司终点'};
const counts:Record<string,string>={articles:'文章',events:'事件',attempt_records:'尝试记录',entry_objects:'入口对象',declared_tasks:'声明判断项',task_records:'已有判断项',successful_tasks:'成功判断项',candidate_objects:'最终候选对象',successful_objects:'成功对象',job_records:'任务记录',receipt_records:'消费回执'};
const label=(value:string|null)=>value ? names[value] || value : '未记录';
function time(value:number|string|null|undefined){if(value==null || value==='')return '未记录';const d=new Date(typeof value==='number'?value*1000:value);return Number.isNaN(d.getTime())?'未记录':d.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false});}
function Attempts({rows}:{rows:Attempt[]}){return rows.length ? <ol className="wf-attempts">{rows.map((a,i)=><li key={i}>{label(a.status)} · 开始 {time(a.started_at)} · 结束 {time(a.finished_at)}</li>)}</ol> : <p>尝试时间未记录</p>;}

export default function WorkflowView({runKey,onObject,offset,setOffset,onTask,graph,onSnapshot}:{runKey:string;onObject:(id:string)=>void;offset:number;setOffset:(value:number)=>void;onTask:(key:string,id:string)=>void;graph:WorkbenchGraph|null;onSnapshot:(article:WorkbenchGraph['article'])=>void}){
  const [data,setData]=useState<Trace|null>(null),[error,setError]=useState('');
  const [paused,setPaused]=useState(false),[hidden,setHidden]=useState(document.hidden),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0);
  const callback=useRef(onSnapshot);callback.current=onSnapshot;
  const cache=useRef<{key:string;data:Trace}|null>(null);
  useEffect(()=>{const changed=()=>setHidden(document.hidden);document.addEventListener('visibilitychange',changed);return()=>document.removeEventListener('visibilitychange',changed);},[]);
  useEffect(()=>{
    const key=`${runKey}/${offset}`;const previous=cache.current?.key===key?cache.current.data:null;
    setData(previous);setError('');setBusy(false);if(!runKey||hidden)return;
    const controller=new AbortController();let timer:ReturnType<typeof setTimeout>|undefined;
    async function refresh(){setBusy(true);try{
      const next=await readWorkbench<Trace>(`trace?${new URLSearchParams({run_key:runKey,offset:String(offset)})}`,controller.signal);
      if(controller.signal.aborted)return;
      cache.current={key,data:next};setData(next);setError('');callback.current(next.article);
      if(next.activity.auto_refresh&&!paused)timer=setTimeout(refresh,3000);
    }catch(e){if(!controller.signal.aborted)setError(String(e));}finally{if(!controller.signal.aborted)setBusy(false);}}
    if(!paused||!previous)void refresh();
    return ()=>{controller.abort();clearTimeout(timer);};
  },[runKey,offset,paused,hidden,revision]);
  if(!runKey)return <div className="wf-empty">未选择新闻</div>;
  if(!data)return <div><p role={error?'alert':'status'}>{error|| (hidden?'页面隐藏，读取已暂停':'读取历史回执…')}</p>{error&&<button onClick={()=>setRevision(v=>v+1)}>重新读取</button>}</div>;
  const currentGraph=graph?{...graph,article:data.article}:null;
  return <div className="workflow-view">
    <div className="wf-refresh"><button title="刷新已存状态" aria-label="刷新已存状态" disabled={busy||hidden} onClick={()=>{setPaused(false);setRevision(v=>v+1);}}><RefreshCw size={16}/></button>
      <button title={paused?'恢复观察':'暂停观察'} aria-label={paused?'恢复观察':'暂停观察'} onClick={()=>setPaused(v=>!v)}>{paused?<Play size={16}/>:<Pause size={16}/>}</button>
      <span>{hidden?'页面隐藏，已暂停':paused?'观察已暂停':error?'读取失败，保留上次快照':busy?'正在读取':data.activity.auto_refresh?'存在有效租约，自动观察':'未核实到有效活动租约，自动刷新已停止'}</span>
      <details><summary>活动依据</summary><p>有效租约 {data.activity.active_leases} · 已过期 {data.activity.expired_leases} · 未核实运行标记 {data.activity.unverified_running}</p><p>{data.activity.note}</p></details>
    </div>{error&&<p role="alert">{error}；未更新快照，请手动刷新重连。</p>}
    <header><h2>{data.news?.title || '原文未保留'}</h2><p>发布 {time(data.news?.published_at)} · 抓取 {time(data.news?.fetched_at)}</p>
      <p>历史记录快照 · 读取于 {time(data.observed_at)}（北京时间）</p></header>
    <ol className="wf-stages" aria-label="历史阶段快照">{data.stages.map(s=><li key={s.key}>
      <h3>{s.title}</h3><strong>{label(s.status)}</strong>{Object.entries(s.counts ?? {}).map(([k,v])=><span key={k}>{counts[k]||k}：{v}</span>)}
      <small>登记 {time(s.created_at)}</small><small>完成/决定 {time(s.decided_at)}</small>
    </li>)}</ol>
    <details className="wf-section"><summary>阶段依据与缺失字段</summary>{data.stages.filter(s=>s.note).map(s=><p key={s.key}>{s.title}：{s.note}</p>)}
      {data.missing.map(m=><p key={m}>{m}</p>)}<p>早于本范围的成功回执不代表本次重新调用；这里不是按历史截点重建的执行动画。</p>
      <h3>首次解析尝试</h3><Attempts rows={data.source_attempts}/>
    </details>
    <section className="wf-section"><h3>并行分支 · 宏观共享资格</h3><p>{label(data.shared.status)} · {data.shared.note}</p>
      <p>登记 {time(data.shared.created_at)} · 决定 {time(data.shared.decided_at)}</p>
      {data.shared.status==='succeeded' && !data.shared.drivers.length && <p>资格结果未纳入权重节点；共享解释无需执行。</p>}
      <details><summary>资格尝试与共享解释回执</summary><Attempts rows={data.shared.attempts}/>{data.shared.drivers.map(d=><div key={d.driver_key}><h4>{d.driver_key} · {label(d.status)}</h4><p>决定 {time(d.decided_at)}</p><Attempts rows={d.attempts}/></div>)}</details>
    </section>
    <section className="wf-section"><h3>筛选判断项</h3><p>声明 {data.tasks.declared} · 回执 {data.tasks.total} · 缺失 {data.tasks.missing} · 同范围调用包记录 {data.screening_packet_records ?? '未记录'} · 跨范围包 {data.mixed_scope_packets}（不分摊）</p>
      <p>{Object.entries(data.tasks?.operations ?? {}).map(([k,v])=>`${label(k)} ${v}`).join(' · ')}；按登记时间排列，不表示传播轮次。</p>
      <div className="wf-table-scroll"><table><thead><tr><th>阶段 / 事件</th><th>判断路径</th><th>结果</th><th>任务回执</th></tr></thead><tbody>{data.tasks.items.map(t=><tr key={t.task_key}>
        <td>{label(t.edge_kind||t.operation)}<details><summary>{t.event_id}</summary>{data.events.find(e=>e.event_id===t.event_id)?.claim || '事件材料未记录'}</details></td>
        <td>{t.source_name && <>{t.source_name} → </>}<button className="wf-target" onClick={()=>onObject(t.target_id)}>{t.target_name||t.target_id}</button></td>
        <td>{label(t.status)} / {label(t.decision)}{t.predates_scope && <small>早于本范围登记</small>}</td>
        <td><button onClick={()=>onTask(t.task_key,t.target_id)}>定位判断</button><details><summary>{t.attempts.length}条尝试记录</summary><p>登记 {time(t.created_at)}<br/>决定 {time(t.decided_at)}</p><Attempts rows={t.attempts}/></details></td>
      </tr>)}</tbody></table></div>
      <div className="wb-paging"><button aria-label="上一页判断项" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-data.tasks.limit))}><ChevronLeft size={18}/></button>
        <span>{data.tasks.total ? offset+1 : 0}—{Math.min(offset+data.tasks.limit,data.tasks.total)} / {data.tasks.total}</span>
        <button aria-label="下一页判断项" disabled={offset+data.tasks.limit>=data.tasks.total} onClick={()=>setOffset(offset+data.tasks.limit)}><ChevronRight size={18}/></button></div>
    </section>
    <section className="wf-section"><h3>轻量解读任务</h3>{!data.navigation_jobs.length && <p>未记录任务</p>}{data.navigation_jobs.map(j=><details key={j.job_id}><summary>{label(j.status)} · {j.object_count}个当前范围对象 · {j.referenced_from_other_scope?'引用其他范围任务':'本范围任务'}</summary><p>{j.job_id}</p><p>登记 {time(j.created_at)} · 决定 {time(j.decided_at)} · {j.attempt_records}条尝试记录（非请求数）</p></details>)}</section>
    <section className="wf-section"><h3>消费回执历史</h3>{!data.consumption_receipts.length && <p>未记录</p>}{data.consumption_receipts.map(r=><p key={r.receipt_id}>#{r.receipt_id} · {label(r.status)} · {time(r.created_at)} · {Object.entries(r.object_counts ?? {}).map(([k,v])=>`${label(k)} ${v}`).join(' · ')}</p>)}</section>
    <section className="wf-section"><h3>最终结果与消费映射</h3>{!currentGraph?.article ? <p>该范围结果未加载</p> : currentGraph.article.objects.map(o=><details key={o.object_id}><summary>{o.object_name} · {label(o.status)}</summary>
      <p>最近消费回执：{label(data.consumption_receipts[data.consumption_receipts.length-1]?.objects?.find(c=>c.object_id===o.object_id)?.status||null)}</p>
      {o.groups.map((g,i)=><p key={i}>{({positive:'正向',negative:'负向',neutral:'中性',uncertain:'不确定'} as Record<string,string>)[g.direction]||g.direction} · {g.path}{g.condition && `；条件：${g.condition}`}</p>)}
      <button onClick={()=>onObject(o.object_id)}>查看对象</button>
      <p>以下为冻结图的显式研究映射，不代表各页面已生成评分或已写入知识库。</p>
      {!currentGraph.bindings_recorded ? <p>历史映射未记录</p> : currentGraph.bindings.filter(b=>b.object_id===o.object_id).map(b=><p key={`${b.domain_id}/${b.node_id}`}>{b.domain_id} / {b.node_id}</p>)}
    </details>)}</section>
  </div>;
}
