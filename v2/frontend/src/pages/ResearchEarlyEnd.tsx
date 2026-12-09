import {useEffect,useRef,useState} from 'react';
import {readLab,writeLab} from '../api/researchLab';
import ResearchExitBrief,{type Brief,frozenBrief,validBrief} from './ResearchExitBrief';

type Binding={review_version:string;summary_receipt:string;decision_binding:string};
type Preview={project_id:string;manifest_hash:string;preview_hash:string;exit_review:Binding;
  exit_brief:Brief;can_close:boolean;blockers:string[];exclusions:unknown[]};
type Status={project_id:string;closed:boolean;manifest:null|{project_id:string;original_question:string;manifest_hash:string;run_count:number};
  receipt:null|{project_id:string;receipt_hash:string;manifest_hash:string;preview_hash:string;exit_review?:Binding}};
const digest=(s:unknown)=>typeof s==='string' && /^[a-f0-9]{64}$/.test(s);

export default function ResearchEarlyEnd({project,version,summary,decision,evidenceBinding}:{
  project:string;version:string;summary:string;decision:string;evidenceBinding:string}){
  const path='projects/'+encodeURIComponent(project)+'/closure-';
  const [preview,setPreview]=useState<Preview|null>(null),[message,setMessage]=useState('');
  const [frozen,setFrozen]=useState<Brief|null>(null);
  const [ready,setReady]=useState(false),[busy,setBusy]=useState(false);
  const active=useRef(false),locked=useRef(false);
  const binding={review_version:version,summary_receipt:summary,decision_binding:decision};
  const matches=(b?:Binding)=>b?.review_version===version && b.summary_receipt===summary && b.decision_binding===decision;
  function readFrozen(s:Status){
    if(s.receipt?.project_id!==project || s.manifest?.project_id!==project || !digest(s.receipt.receipt_hash) ||
       !digest(s.receipt.manifest_hash) || s.receipt.manifest_hash!==s.manifest.manifest_hash)throw Error();
    return frozenBrief(s.receipt,s.manifest);
  }
  useEffect(()=>{
    active.current=true;
    const c=new AbortController();
    readLab<Status>(path+'status',c.signal).then(s=>{
      if(c.signal.aborted)return;
      if(s.project_id!==project || typeof s.closed!=='boolean' || (!s.closed && (s.receipt!==null || s.manifest!==null)))throw Error();
      setReady(!s.closed);
      if(s.closed){setFrozen(readFrozen(s));setMessage('课题已结束。');}
    }).catch(()=>{if(!c.signal.aborted)setMessage('无法核对课题状态。');});
    return ()=>{active.current=false;c.abort();};
  },[path,project]);
  async function review(){
    if(!ready || locked.current)return;
    locked.current=true;setBusy(true);setMessage('');setPreview(null);
    try{
      const m=await readLab<{project_id:string;manifest_hash:string;run_count:number;original_question:string}>(path+'manifest');
      if(!active.current)return;
      if(m.project_id!==project || !digest(m.manifest_hash) || m.run_count!==0)throw Error();
      const p=await writeLab<Preview>(path+'preview',{manifest_hash:m.manifest_hash,exclusions:[],exit_review:binding});
      if(!active.current)return;
      if(p.project_id!==project || p.manifest_hash!==m.manifest_hash || !matches(p.exit_review) ||
        !digest(p.preview_hash) || !Array.isArray(p.exclusions) || p.exclusions.length!==0)throw Error();
      if(!validBrief(p.exit_brief,evidenceBinding) || typeof p.exit_brief.question!=='string' ||
        p.exit_brief.question!==m.original_question ||
        typeof p.can_close!=='boolean' || !Array.isArray(p.blockers) || !p.blockers.every(b=>typeof b==='string'))throw Error();
      setPreview(p);
      if(!p.can_close || p.blockers.length)setMessage('尚不可结束：'+p.blockers.join('、'));
    }catch{if(active.current)setMessage('当前简报或清单无法核对，请重新审阅。');}
    finally{locked.current=false;if(active.current)setBusy(false);}
  }
  async function confirm(){
    if(!preview?.can_close || preview.blockers.length || !ready || locked.current)return;
    locked.current=true;setBusy(true);setReady(false);setPreview(null);
    try{
      const s=await writeLab<Status>(path+'confirmation',{manifest_hash:preview.manifest_hash,exclusions:[],
        exit_review:binding,preview_hash:preview.preview_hash,confirm_close:true});
      if(s.project_id!==project || !s.closed || s.receipt?.preview_hash!==preview.preview_hash ||
         !matches(s.receipt.exit_review) || !digest(s.receipt.receipt_hash))throw Error();
      const brief=readFrozen(s);
      if(!brief || brief.question_binding!==evidenceBinding || s.receipt.manifest_hash!==preview.manifest_hash)throw Error();
      if(active.current){setFrozen(brief);setMessage('已按现状结束，未生成计算报告。');}
    }catch{if(active.current)setMessage('未能确认锁版结果。请刷新核对，不会自动再提交。');}
    finally{locked.current=false;if(active.current)setBusy(false);}
  }
  return <section aria-label="按现状结束"><button type="button" disabled={!ready||busy} onClick={()=>void review()}>预览按现状结束</button>
    {preview && <ResearchExitBrief brief={preview.exit_brief} binding={evidenceBinding} mode="preview" stopped>
      <p>本课题没有已启动的运行。确认后将锁定这份退出简报，不生成计算报告。</p>
      {preview.can_close && !preview.blockers.length &&
        <button type="button" disabled={!ready||busy} onClick={()=>void confirm()}>确认按现状结束课题</button>}
    </ResearchExitBrief>}
    {frozen && <ResearchExitBrief mode="frozen" brief={frozen} binding={frozen.question_binding} stopped/>}
    {message && <p role="status">{message}</p>}</section>;
}
