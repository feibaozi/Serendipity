import {useRef, useState} from 'react';
import {writeLab} from '../api/researchLab';

export type UserDeliveryIntent={binding:string;previous_summary_receipt:string;minimum_delivery:string;
  source_kind:'authenticated_owner_intent'|'manual_developer_transcription';source_message_id:string;
  question:string;stage_minimum_delivery:string};

const digest=(value:unknown):value is string=>typeof value==='string' && /^[a-f0-9]{64}$/.test(value);
const text=(value:unknown):value is string=>typeof value==='string' && !!value.trim();
export function validUserDeliveryIntent(value:UserDeliveryIntent){
  return value && digest(value.binding) && digest(value.previous_summary_receipt) &&
    text(value.minimum_delivery) && value.minimum_delivery.length<=2000 && digest(value.source_message_id) &&
    ['authenticated_owner_intent','manual_developer_transcription'].includes(value.source_kind) &&
    text(value.question) && text(value.stage_minimum_delivery);
}

export default function ResearchUserDeliveryIntent({path,version,summary,onAccepted,onRefresh}:{
  path:string;version:string;summary:string;onAccepted:()=>void;onRefresh:()=>void;
}){
  const [draft,setDraft]=useState(''),[confirmed,setConfirmed]=useState(false);
  const [status,setStatus]=useState(''),[busy,setBusy]=useState(false),[submitted,setSubmitted]=useState(false);
  const sending=useRef(false),sourceId=useRef<string|null>(null);
  async function submit(){
    const value=draft.trim();
    if(sending.current || submitted || !confirmed || !value || value.length>2000 || !digest(version) || !digest(summary))return;
    sending.current=true;setBusy(true);setSubmitted(true);setStatus('');
    try{
      sourceId.current ??= Array.from(crypto.getRandomValues(new Uint8Array(32)),byte=>byte.toString(16).padStart(2,'0')).join('');
      const receipt=await writeLab<{binding:string;state:string;authorized_to_execute:false}>(path+'/delivery-intent',{
        review_version:version,summary_receipt:summary,source_message_id:sourceId.current,
        minimum_delivery:value,confirm_official_model:true,source_kind:'authenticated_owner_intent',
      });
      if(!digest(receipt.binding) || !['recorded','unchanged'].includes(receipt.state) || receipt.authorized_to_execute!==false)
        throw new Error('无法核对交付要求收件回执');
      if(receipt.state==='unchanged'){
        sourceId.current=null;sending.current=false;setSubmitted(false);setConfirmed(false);
        setStatus('与已记录交付要求相同，未新增派发。');onRefresh();
      }else{
        setStatus('交付要求已收件，等待原题负责人接回审阅。');onAccepted();
      }
    }catch(error){setStatus('提交状态需核对：'+String(error)+' 请刷新记录，不会自动重发。');}
    finally{setBusy(false);}
  }
  return <section aria-label="补充本题交付要求" className="rl-turn">
    <h4>补充本题交付要求</h4>
    <p>这是你主动补充希望本题最终交付什么，无需等待负责人提问。既有答复和阶段成果继续保留，由负责人决定如何接续工作。</p>
    <label>本题希望达到的最低交付<textarea maxLength={2000} value={draft} disabled={submitted}
      onChange={event=>{setDraft(event.target.value);setConfirmed(false);}}/></label>
    <p>只填写研究意图，请勿填写原始数据、文件路径或旧回件。本次补充不授予正式计算、启动或原始数据外发权限。</p>
    <label><input type="checkbox" checked={confirmed} disabled={submitted}
      onChange={event=>setConfirmed(event.target.checked)}/>允许团队将这段交付意图用于本题的 DeepSeek 官方模型审阅。</label>
    <button type="button" className="rl-command" disabled={submitted || busy || !confirmed || !draft.trim() || draft.trim().length>2000}
      onClick={()=>void submit()}>提交交付要求供负责人审阅</button>
    {status && <p role="status">{status}</p>}
    {submitted && <button type="button" className="rl-command" disabled={busy} onClick={onRefresh}>刷新接回状态</button>}
  </section>;
}
