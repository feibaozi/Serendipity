import {useEffect,useState,useRef} from 'react';
import {readLab,type LabFollowup} from '../api/researchLab';
import ResearchChainBinding,{useTaskBinding,type TaskBinding} from './ResearchChainBinding';
import ResearchProposalContext from './ResearchProposalContext';
import ResearchActionHistory from './ResearchActionHistory';
import ResearchRoundPreview from './ResearchRoundPreview';
import ResearchStepHandoff from './ResearchStepHandoff';

interface ProposalPanel {
  attempt_id:string;
  preview:{
    request_hash:string;
    handoff_hash:string;
    model:string;endpoint:string;mode:{type?:string}|null;budget_ceiling_micros:number;
    messages:Array<{role:string;content:string}>;
  } | null;
  dispatch?:{enabled:boolean;grant_id:string|null;status:string;grant_binding?:TaskBinding|null};
  live_dispatch?:{enabled:boolean;permit_id:string|null;permission:string;grant_id:string|null;status:string;
    permit_binding:TaskBinding|null;grant_binding:TaskBinding|null};
  receipts:Array<{
    request:{request_hash:string;attempt_id:string};
    origin:'fixed_fixture'|'live_channel';
    status:'validated'|'rejected_format'|'rejected_binding'|'transport_unknown';
    semantic_review:'not_reviewed';
    assessment:LabFollowup|null;
    current_assessment:LabFollowup|null;
  }>;
}

export default function ResearchProposalPanel({path,attempt,onEvidence}:{
  path:string;attempt:string;onEvidence:()=>void;
}) {
  const [data,setData]=useState<ProposalPanel|null>(null);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const locked=useRef(false);
  const [revision,setRevision]=useState(0);
  const selection=useTaskBinding(path.split('/')[1],attempt,
    data?.live_dispatch?.permit_binding||data?.live_dispatch?.grant_binding||data?.dispatch?.grant_binding||null);
  async function operate(operation:'confirm'|'send'|'live/permit'|'live/confirm'|'live/send'|'live/revoke') {
    if(locked.current || !data?.preview || (operation!=='live/revoke'&&!selection.ready))return;
    locked.current=true;setBusy(true);setError('');
    try {
      const response=await fetch('/api/v2/research-lab/'+path+'/'+operation,{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({request_hash:data.preview.request_hash,...selection.binding})});
      if(!response.ok)throw new Error('操作未完成，请刷新核对记录；不会自动重发。');
      setData(await response.json());
    }catch(e){setError(String(e));}
    finally{locked.current=false;setBusy(false);}
  }
  useEffect(()=>{
    const controller=new AbortController();
    setData(null);setError('');
    readLab<ProposalPanel>(path,controller.signal).then(result=>{
      if(controller.signal.aborted)return;
      if(result.attempt_id!==attempt || result.receipts.some(item=>item.request.attempt_id!==attempt))
        throw new Error('提案与本次运行不匹配。');
      setData(result);
    }).catch(e=>{if(!controller.signal.aborted)setError(String(e));});
    return ()=>controller.abort();
  },[path,attempt,revision]);
  return <section aria-labelledby="rl-model-proposals">
    <h3 id="rl-model-proposals">模型提案</h3>
    <p>仅提案 · {data?.live_dispatch?.permission==='active'?'本包许可有效 · 非研究执行授权':'外发关闭'}</p>
    <ResearchProposalContext key={path+attempt} path={path} onConfirmed={()=>setRevision(n=>n+1)}/>
    <ResearchActionHistory key={'history'+path+attempt} path={path} onRecorded={()=>setRevision(n=>n+1)}/>
    <ResearchRoundPreview key={'round'+path+attempt} path={path} revision={revision}/>
    <ResearchStepHandoff key={'step'+path+attempt} path={path} attempt={attempt} revision={revision} onEvidence={onEvidence}/>
    {error ? <p role="alert">{error}</p> : !data ? <p role="status">读取提案记录…</p> : <>
      {data.preview ? <details>
        <summary>发送预览（未发送）</summary>
        <p>{data.preview.model} · {data.preview.endpoint} · 最高 {(data.preview.budget_ceiling_micros/1e6).toFixed(2)} 元</p>
        <pre className="rl-payload">{JSON.stringify(data.preview.messages,null,2)}</pre>
      </details> : <p>当前渠道或预算不可用，未生成发送预览。</p>}
      {data.dispatch?.enabled && data.preview && <div>
        <ResearchChainBinding selection={selection} disabled={busy}/>
        <p>隔离固定运输 · 非真实模型调用 · {data.dispatch.status}</p>
        <button disabled={busy || !selection.ready || !!data.dispatch.grant_id} onClick={()=>operate('confirm')}>确认这份预览</button>
        <button disabled={busy || !selection.ready || data.dispatch.status!=='confirmed'} onClick={()=>operate('send')}>发送一次</button>
        {data.dispatch.status==='unknown' && <p>发送结果未知，已保留预留记录，不自动重试。</p>}
      </div>}
      {data.live_dispatch?.enabled && data.preview && <div>
        <ResearchChainBinding selection={selection} disabled={busy}/>
        <p>单包外发许可：{data.live_dispatch.permission} · 发送状态：{data.live_dispatch.status}</p>
        <button disabled={busy || !selection.ready || data.live_dispatch.permission!=='missing'}
          onClick={()=>operate('live/permit')}>仅允许外发这份预览</button>
        <button disabled={busy || !selection.ready || data.live_dispatch.permission!=='active' || !!data.live_dispatch.grant_id}
          onClick={()=>operate('live/confirm')}>确认本包费用上限</button>
        <button disabled={busy || !selection.ready || data.live_dispatch.permission!=='active' || data.live_dispatch.status!=='confirmed'}
          onClick={()=>operate('live/send')}>发送已许可单包一次</button>
        <button disabled={busy || data.live_dispatch.permission!=='active'}
          onClick={()=>operate('live/revoke')}>撤销本包外发许可</button>
        {data.live_dispatch.status==='unknown' && <p>发送结果未知，保留预留，不自动重发。</p>}
      </div>}
      {!data.receipts.length && <p>暂无模型提案回执。</p>}
      {data.receipts.map(item=><div key={item.origin+item.request.request_hash}>
        <h4>{item.origin==='fixed_fixture'?'隔离验收回执 · 非真实模型结果':'模型渠道回执'}</h4>
        {item.status!=='validated' || !item.assessment ? <p>{item.status==='rejected_binding'?
          '证据绑定未通过，未生成可用动作。':item.status==='transport_unknown'?
          '运输结果未知，保留原记录，不自动重试。':'结构校验未通过，未生成可用动作。'}</p> : <>
          <p>结构与绑定已通过 · 语义未审阅 · 未获准执行</p>
          {!item.assessment.actions.length && <p>无新增动作。</p>}
          {(item.current_assessment||item.assessment).actions.map((action,index)=><div key={index}>
            <strong>{action.blockers.includes('user_input_required')?'待澄清':
              action.blockers.includes('new_plan_required')?'新实验提案 · 需新计划和预算':'只读复核'}</strong>
            <p>{action.proposal.target_question}</p>
            <p>{action.proposal.reason}</p>
            <p>{action.proposal.decision_use}</p>
            {action.can_execute && <button type="button" onClick={onEvidence}>查看已有结构化证据</button>}
          </div>)}
        </>}
      </div>)}
    </>}
  </section>;
}
