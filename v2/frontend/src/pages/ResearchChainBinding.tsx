import {useEffect,useState} from 'react';
import {readLab} from '../api/researchLab';

export interface TaskBinding {chain_id:string|null;round_number:number|null}
interface ChainState {membership_required?:boolean;parent_chain_id?:string|null;
  chain:{chain_id:string;effective_state:string;team_authorization?:string;limits:{rounds:number|null};usage:{unknown:boolean}}|null}

export function useTaskBinding(project:string,revision:unknown,locked:TaskBinding|null=null){
  const [status,setStatus]=useState<ChainState|null>(null);
  const [round,setRound]=useState('');
  const [error,setError]=useState('');
  useEffect(()=>{
    const c=new AbortController();setStatus(null);setRound('');setError('');
    readLab<ChainState>(`projects/${project}/chain`,c.signal).then(result=>{
      if(c.signal.aborted)return;
      if(!Object.prototype.hasOwnProperty.call(result,'chain'))throw new Error('研究链状态不完整');
      setStatus(result);
    }).catch(e=>{if(!c.signal.aborted)setError(String(e));});
    return ()=>c.abort();
  },[project,revision]);
  const chain=status?.chain;
  const binding:TaskBinding=locked||{chain_id:chain?.chain_id||null,round_number:round?Number(round):null};
  const matches=!!status && (chain?binding.chain_id===chain.chain_id:binding.chain_id===null&&binding.round_number===null);
  const usageBlocks=!!chain?.usage.unknown&&!chain.team_authorization;
  const ready=matches && !status?.membership_required && (!chain || (chain.effective_state==='active'&&!usageBlocks&&
    binding.round_number!==null&&Number.isInteger(binding.round_number)&&binding.round_number>=1&&
    (chain.limits.rounds===null||binding.round_number<=chain.limits.rounds)));
  return {status,chain,binding,ready,locked:locked!==null,error,round,setRound};
}

export default function ResearchChainBinding({selection,disabled,onChange,lockedLabel}:{
  selection:ReturnType<typeof useTaskBinding>;disabled:boolean;onChange?:()=>void;lockedLabel?:string;
}){
  const {status,chain,binding,locked,error}=selection;
  const confirmed=locked && lockedLabel ? <p>{lockedLabel}：{binding.round_number}</p> : null;
  if(error)return <>{confirmed}<p role="alert">{error}；不能按未入链继续提交。</p></>;
  if(!status)return <>{confirmed}<p role="status">读取任务链绑定…</p></>;
  if(status.membership_required)return <>{confirmed}<p role="alert">候选尚未明确加入父研究链 {status.parent_chain_id}，不能省略绑定或另开额度。</p></>;
  if(!chain)return <>{confirmed}<p>本课题未入链 · 本次不使用整轮额度</p></>;
  return <div>
    <p>研究链：{chain.chain_id} · {chain.effective_state}{chain.usage.unknown?' · 消耗待核清':''}</p>
    {locked?(confirmed || <p>已保存绑定：{binding.chain_id||'未入链'} · 轮次 {binding.round_number??'无'}</p>):
      <label>本次显式轮次<input aria-label="本次显式轮次" type="number" min="1" max={chain.limits.rounds??undefined} step="1"
        disabled={disabled||chain.effective_state!=='active'||(chain.usage.unknown&&!chain.team_authorization)} value={selection.round}
        onChange={e=>{selection.setRound(e.target.value);onChange?.();}}/>{chain.limits.rounds===null?'（轮数仅观测）':`（1—${chain.limits.rounds}）`}</label>}
    {!selection.ready&&<p>未选择有效轮次或绑定不可用，不能提交新任务。</p>}
  </div>;
}
