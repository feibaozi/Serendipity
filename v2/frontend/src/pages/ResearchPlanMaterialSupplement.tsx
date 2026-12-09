import {useRef, useState} from 'react';
import {writeLab} from '../api/researchLab';

export type PlanMaterialRequest={request_id:string;project:string;review_version:string;previous_summary:string;
  branch:string;prior_work:string;ref:string;recheck:string[];question:string};

const digest=(value:unknown):value is string=>typeof value==='string' && /^[a-f0-9]{64}$/.test(value);
export function validPlanMaterialRequest(request:PlanMaterialRequest,project:string,version:string,summary:string|null|undefined){
  return request && request.project===project && request.review_version===version && request.previous_summary===summary &&
    [request.request_id,request.review_version,request.previous_summary,request.branch,request.prior_work].every(digest) &&
    typeof request.ref==='string' && !!request.ref.trim() && request.ref!=='_question' &&
    typeof request.question==='string' && !!request.question.trim() && Array.isArray(request.recheck) &&
    request.recheck.length>0 && request.recheck.every(item=>typeof item==='string' && !!item.trim());
}

export default function ResearchPlanMaterialSupplement({request,decision,taskLabel,onAccepted,onRefresh}:{
  request:PlanMaterialRequest;decision:string;taskLabel:string;onAccepted:()=>void;onRefresh:()=>void;
}){
  const [value,setValue]=useState(''),[synthetic,setSynthetic]=useState(false),[official,setOfficial]=useState(false);
  const [busy,setBusy]=useState(false),[status,setStatus]=useState(''),[submitted,setSubmitted]=useState(false);
  const sending=useRef(false);
  async function submit(){
    if(sending.current || !synthetic || !official || !value.trim() || !digest(decision))return;
    sending.current=true;setBusy(true);setSubmitted(true);setStatus('');
    try{
      const result=await writeLab<{binding:string;resume:string;authorized_to_execute:false}>(
        `projects/${encodeURIComponent(request.project)}/team-review/plan-material-supplement`,{
          expected_version:request.review_version,expected_summary:request.previous_summary,
          expected_decision:decision,branch:request.branch,ref:request.ref,request_id:request.request_id,
          value:value.trim(),confirm_synthetic_projection:true,confirm_official_model:true,
        });
      if(!digest(result.binding) || !digest(result.resume) || result.authorized_to_execute!==false)
        throw new Error('无法核对补料许可回执');
      setStatus('补充材料已获准收件，等待原题负责人接回审阅。');onAccepted();
    }catch(error){setStatus('提交状态需核对：'+String(error)+' 请刷新记录，不会自动重试。');}
    finally{setBusy(false);}
  }
  return <article className="rl-turn">
    <p>{taskLabel} · {request.ref}</p>
    <ul>{request.recheck.map((item,index)=><li key={index}>{item}</li>)}</ul>
    <p>请只补充已审合成说明及必要来源信息。请勿填写原始序列、本机路径、旧回件或验收答案。没有可提供的材料时，保留等待即可。</p>
    <label>供团队审阅的合成材料<textarea maxLength={12000} value={value} disabled={submitted}
      onChange={event=>{setValue(event.target.value);setSynthetic(false);setOfficial(false);}}/></label>
    <label><input type="checkbox" checked={synthetic} disabled={submitted}
      onChange={event=>setSynthetic(event.target.checked)}/>确认内容是已审合成说明，未包含原始序列、本机路径、旧回件或验收答案。</label>
    <label><input type="checkbox" checked={official} disabled={submitted}
      onChange={event=>setOfficial(event.target.checked)}/>允许团队将这段材料用于本题的 DeepSeek 官方模型审阅。</label>
    <p>本次提交不批准或启动正式计算。</p>
    <button type="button" className="rl-command" disabled={submitted || busy || !value.trim() || !synthetic || !official || !digest(decision)}
      onClick={()=>void submit()}>提交材料供负责人接回</button>
    {status && <p role="status">{status}</p>}
    {submitted && <button type="button" className="rl-command" disabled={busy} onClick={onRefresh}>刷新接回状态</button>}
  </article>;
}
