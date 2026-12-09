import {useEffect,useRef,useState} from 'react';
import {Pause,Play} from 'lucide-react';
import {readWorkbench} from '../../api/workbench';
import PipelineLanes from './PipelineLanes';
import type {Topology,Activity as BaseActivity} from './liveProjection';
import {receiveTransitions,mergeMotions,transitionLabels,scopeLabels,auxiliaryStages,type Cursor,type Transition,type TransitionStream} from './liveTransitions';
type Activity=BaseActivity&{outcome?:string;channel?:string;shared_status?:string;targeted_status?:string;action?:string;task_count?:number};
type Snapshot={status:string;batch_id?:string;updated_at?:number;topology?:Topology;transitions?:TransitionStream|null;batch_activities?:Record<string,Activity>;health?:{write_failures?:number;dropped_updates?:number;transition_events_evicted?:number};articles:Array<{news_id:string;title:string;state:string;slot?:number;activities?:Record<string,Activity>}>};
const stages:Record<string,string>={collection:'采集批次',collection_source:'来源采集',intake:'入库清单已确认',processing_batch:'文章处理批次',batch_closeout:'批末收尾',archive:'归档',batch_outcome:'批次返回',targeted_branch:'对象分支',shared_branch:'共享分支',branch_join:'分支汇合',article_outcome:'文章覆盖状态',article_closeout:'文章收尾',source:'首次解析',shared_eligibility:'共享资格',shared:'共享解释',recall:'本地召回',screening:'筛选传播',navigation:'导航整理',consumption:'对象消费',account:'账户容量'};
const statusLabel=(value:string)=>({running:'执行中',waiting:'等待',returned:'已返回',succeeded:'成功',complete:'完成',partial:'部分完成',failed:'失败',interrupted:'中断',pending:'待完成',blocked:'受阻',related:'有关联',unrelated:'无关联',research:'待研究',not_applicable:'无需执行',empty:'空结果',retain:'保留',expired:'过期',no_proposal:'无共享提案',reused:'复用已有召回'}[value]||value);
export default function LiveWorkflow(){
  const [data,setData]=useState<Snapshot|null>(null),[paused,setPaused]=useState(false),[error,setError]=useState('');
  const [motions,setMotions]=useState<Transition[]>([]),[gap,setGap]=useState(false),[hidden,setHidden]=useState(document.hidden);
  const [observationEpoch,setObservationEpoch]=useState(0);
  const cursor=useRef<Cursor|null>(null),continuous=useRef(false),layoutBatch=useRef<string|null>(null);
  useEffect(()=>{
    if(paused)return;
    let timer:ReturnType<typeof setTimeout>;let controller:AbortController|undefined;let disposed=false;
    let requestNumber=0;
    const read=async()=>{if(document.hidden||disposed)return;controller=new AbortController();
      const ownController=controller,number=++requestNumber;
      try{const next=await readWorkbench<Snapshot>('live',ownController.signal);if(!disposed&&number===requestNumber&&!ownController.signal.aborted){
        const sameBatch=cursor.current?.batch===(next.batch_id||'');
        const accepted=receiveTransitions(cursor.current,next.batch_id||'',next.transitions,continuous.current);
        if(!sameBatch)setGap(false);
        if(accepted.gap)setGap(true);
        const canAnimate=continuous.current&&sameBatch&&!accepted.gap&&['active','finished'].includes(next.status);
        if((!continuous.current&&['active','finished'].includes(next.status))||layoutBatch.current!==(next.batch_id||'')||accepted.gap)setObservationEpoch(v=>v+1);
        layoutBatch.current=next.batch_id||'';
        const arrivals=accepted.events.filter(e=>['retry','fallback','hold','resume'].includes(e.kind));
        if(arrivals.length>128)setGap(true);
        setMotions(previous=>canAnimate?mergeMotions(previous,accepted.events):[]);
        cursor.current=accepted.cursor;continuous.current=['active','finished'].includes(next.status);setData(next);setError('');
      }}
      catch(e){if(!disposed&&number===requestNumber&&!ownController.signal.aborted){continuous.current=false;setError(String(e));}}
      finally{if(!disposed&&number===requestNumber)timer=setTimeout(read,1000);}};
    const visibility=()=>{clearTimeout(timer);requestNumber++;controller?.abort();continuous.current=false;setHidden(document.hidden);setMotions([]);if(!document.hidden)void read();};
    void read();document.addEventListener('visibilitychange',visibility);
    return()=>{disposed=true;continuous.current=false;clearTimeout(timer);controller?.abort();document.removeEventListener('visibilitychange',visibility);};
  },[paused]);
  const stream=data?.transitions?.contract==='news_transitions_v1'?data.transitions:null;
  const moving=!paused&&!error&&data?.status==='active';
  return <section style={{padding:20,width:'100%',boxSizing:'border-box',overflow:'auto'}} aria-label="实时新闻流水线">
    <style>{`.live-dot{display:inline-block}.live-dot.active{animation:live-pulse 1s ease-in-out infinite alternate}@keyframes live-pulse{from{opacity:.35;transform:scale(.8)}to{opacity:1;transform:scale(1.25)}}@media(prefers-reduced-motion:reduce){.live-dot.active{animation:none}}`}</style>
    <h2>实时新闻流水线</h2><button aria-label={paused?'恢复观察':'暂停观察'} title={paused?'恢复观察':'暂停观察'} onClick={()=>{if(paused)setMotions([]);setPaused(v=>!v);}}>{paused?<Play size={18}/>:<Pause size={18}/>}</button>
    {!!(data?.health?.write_failures || data?.health?.dropped_updates)&&<p role="alert">观测降级：写入失败 {data?.health?.write_failures||0} 次，未记录更新 {data?.health?.dropped_updates||0} 次。动画可能缺少中间状态，业务执行不受此提示控制。</p>}
    {(gap||!!data?.health?.transition_events_evicted)&&<p role="alert">近期转移记录存在缺口或裁剪；仅展示当前状态，不补造缺失轨迹。</p>}
    {data&&!stream&&<p role="status">本批尚未提供新转移记录；固定线路保留，不推测回退或恢复。</p>}
    <p role="status">{error?'观察断线，保留最后状态':paused?'观察已暂停':data?.status==='idle'?'暂无运行':data?.status==='stale'?'活动状态已过期，未确认仍在执行':data?.status==='interrupted'?'本批观察已结束，仍有未返回活动':data?.status==='awaiting_processing'?'入库清单已记录，尚未观察到处理启动':data?.status==='finished'?'本批观察已返回':data?'正在观察':'加载中'}</p>
    <p>批次：{data?.batch_id || '未记录'} · 工作位返回不代表消费成功</p>
    {data?.updated_at&&<small>更新时间 {new Date(data.updated_at*1000).toLocaleTimeString()}</small>}
    <PipelineLanes key={`${data?.batch_id||'idle'}:${observationEpoch}`} articles={data?.articles||[]} moving={!paused&&!hidden&&!error&&['active','finished'].includes(data?.status||'')} batchActivities={data?.batch_activities} topology={data?.topology} stream={stream} motions={motions}/>
    <section className="pipeline-issues" aria-label="异常待处理明细"><h3>异常待处理</h3>
      {!stream?.issues.length?<p>{stream?'暂无已记录的待处理异常':'尚无异常观测记录'}</p>:<div className="table-scroll"><table><thead><tr><th>新闻 / 范围</th><th>环节</th><th>原因</th><th>状态</th></tr></thead><tbody>{stream!.issues.map(issue=><tr key={issue.key} data-issue={issue.issue_id}>
        <td>{data?.articles.find(a=>a.news_id===issue.news_id)?.title||issue.news_id||'批次'} · {scopeLabels[issue.scope]}</td><td>{stages[issue.stage]||issue.stage}{!auxiliaryStages.some(r=>r.stage===issue.stage)?'（仅记录，不绘制转移）':''}</td><td>{issue.reason_code||'未记录原因'}</td><td>{issue.state==='recovering'?'恢复中，尚未确认成功':'等待明确恢复'}</td>
      </tr>)}</tbody></table></div>}
      {!!stream?.events.length&&<details><summary>近期转移记录</summary><div className="pipeline-event-list">{stream!.events.filter(e=>e.kind!=='attempt_started').slice(-30).reverse().map(e=><p key={e.event_id}>{transitionLabels[e.kind]} · {stages[e.stage]||e.stage} · {scopeLabels[e.scope]} · {data?.articles.find(a=>a.news_id===e.news_id)?.title||e.news_id||'批次'}{e.kind==='fallback'?` · ${e.from_provider||'未记录'} → ${e.to_provider||'未记录'}`:''}</p>)}</div></details>}
    </section>
    <details><summary>已记录状态明细</summary>
    <div aria-label="批次阶段">{Object.entries(data?.batch_activities||{}).map(([key,v])=><p key={key}>{stages[v.stage]||v.stage}{v.source_id?` · ${v.source_id}`:''} · {statusLabel(v.state)}{v.outcome?` · ${statusLabel(v.outcome)}`:''}</p>)}</div>
    <div style={{display:'grid',gridTemplateColumns:'repeat(3,minmax(180px,1fr))',gap:20,minWidth:580}}>
      {['queued','running','finished'].map((state,i)=><section key={state}><h3>{['等待进入','文章工作位','结束'][i]}</h3>
        {data?.articles.filter(a=>state==='finished'?!['collected','queued','running'].includes(a.state):state==='queued'?['collected','queued'].includes(a.state):a.state===state).map(a=><div key={a.news_id} style={{padding:'10px 0',borderBottom:'1px solid #ddd'}} title={a.title}>
          <span className={moving&&state==='running'?'live-dot active':'live-dot'} style={{color:a.state==='failed'?'#b64c43':state==='finished'?'#208371':'#247daa'}}>●</span> {a.title} {state==='running'&&a.slot!==undefined?` · 工作位 ${a.slot}`:''}{a.state==='failed'?' · 失败':''}
          {Object.entries(a.activities||{}).filter(([,v])=>['recall_result','recall_channel'].includes(v.stage)).map(([key,v])=><small key={key} style={{display:'block'}}>{v.channel?({name:'名称召回',business:'业务词召回',vector_raw:'原文向量召回',vector_event:'事件向量召回'}[v.channel]||v.channel):'召回返回'} · {statusLabel(v.outcome||v.state)}</small>)}
          {Object.entries(a.activities||{}).filter(([,v])=>['intake','branch_join','article_outcome','article_closeout'].includes(v.stage)&&v.state==='returned').map(([key,v])=><small key={key} style={{display:'block'}}>{stages[v.stage]} · {statusLabel(v.outcome||v.state)}{v.shared_status?` · 共享 ${statusLabel(v.shared_status)}`:''}{v.targeted_status?` · 对象 ${statusLabel(v.targeted_status)}`:''}{v.action?` · ${statusLabel(v.action)}`:''}</small>)}
          {Object.entries(a.activities||{}).filter(([,v])=>['running','queued','waiting','waiting_rate','failed'].includes(v.state)).map(([key,v])=><small key={key} style={{display:'block'}}>{v.stage==='http'?'HTTP/SDK请求':v.stage==='screening_packet'?'筛选包':stages[v.stage]||v.stage} · {['queued','waiting','waiting_rate'].includes(v.state)?v.state==='waiting_rate'?'等待速率':'等待':v.state==='failed'?'异常':'活动'}{v.account_alias!==undefined?` · 账户 ${v.account_alias}${v.request_slot!==undefined?` / 请求槽 ${v.request_slot}`:''}`:''}{v.parent_stage?` · ${stages[v.parent_stage]||v.parent_stage}`:''}{v.call_ref?` · 包 ${v.call_ref.slice(-8)} / ${v.operations?.map(o=>({entry:'入口',horizontal:'横向',vertical:'纵向',company:'公司终点'}[o]||o)).join('、')} / ${v.task_count}项`:''}</small>)}
        </div>)}
      </section>)}
    </div></details>
  </section>;
}
