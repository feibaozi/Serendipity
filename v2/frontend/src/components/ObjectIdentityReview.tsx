import {useEffect, useState, useRef} from 'react';
import {GitMerge} from 'lucide-react';
import {AdminTaskDrawer} from './admin/AdminTaskDrawer';
import {readIdentityReview, decideObjectIdentity} from '../api/client';

export function ObjectIdentityReview({domainId,onSubmitted}: {domainId:string;onSubmitted:(runId?:string)=>void}) {
  const [open,setOpen]=useState(false);
  const [data,setData]=useState<Awaited<ReturnType<typeof readIdentityReview>>|null>(null);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [selected,setSelected]=useState<Record<string,string>>({});
  const scope=useRef(domainId);
  useEffect(()=>{scope.current=domainId;setOpen(false);setData(null);setError('');setSelected({});setBusy(false);},[domainId]);
  useEffect(()=>{
    if(!open)return;
    let active=true;setData(null);setError('');
    readIdentityReview(domainId).then(value=>{if(active)setData(value);},reason=>{if(active)setError(String(reason));});
    return()=>{active=false;};
  },[open,domainId]);
  async function confirm(node: NonNullable<typeof data>['items'][number]) {
    if(!data||busy||!selected[node.node_id]||!window.confirm('确认本次身份选择，并继续构建画像、简卡和匹配网络？'))return;
    const choice=selected[node.node_id];setBusy(true);setError('');
    try{
      const result=await decideObjectIdentity({domain_id:domainId,node_id:node.node_id,config_hash:data.config_hash,
        expected_binding_id:node.expected_binding_id,action:choice==='__new'?'new':'reuse',
        object_id:choice==='__new'?null:choice,confirm:true});
      if(scope.current!==domainId)return;
      onSubmitted(result.run_id);
      const refreshed=await readIdentityReview(domainId);
      if(scope.current!==domainId)return;
      setData(refreshed);
      if(result.continuation_error)setError(result.continuation_error);
    }catch(reason){if(scope.current===domainId)setError(String(reason));}finally{if(scope.current===domainId)setBusy(false);}
  }
  async function markStructuralGroup(node: NonNullable<typeof data>['items'][number]) {
    if(!data||busy||!window.confirm(`确认将「${node.name}」转为结构参考分组（structural_group），并继续发布新闻匹配网络？`))return;
    setBusy(true);setError('');
    try{
      const result=await decideObjectIdentity({domain_id:domainId,node_id:node.node_id,config_hash:data.config_hash,
        expected_binding_id:node.expected_binding_id,action:'structural_group',
        object_id:null,confirm:true});
      if(scope.current!==domainId)return;
      onSubmitted(result.run_id);
      const refreshed=await readIdentityReview(domainId);
      if(scope.current!==domainId)return;
      setData(refreshed);
      if(result.continuation_error)setError(result.continuation_error);
    }catch(reason){if(scope.current===domainId)setError(String(reason));}finally{if(scope.current===domainId)setBusy(false);}
  }
  return <>
    <button type="button" className="quiet-button" disabled={!domainId} onClick={()=>setOpen(true)}><GitMerge size={14}/>处理对象身份</button>
    <AdminTaskDrawer open={open} title="对象身份确认" subtitle={domainId} onClose={()=>{if(!busy)setOpen(false);}}>
      {error&&<p role="alert">{error}</p>}
      {!data&&!error&&<p role="status">读取中…</p>}
      {data&&!data.items.length&&<p>没有待确认的对象身份。</p>}
      {data?.items.map(node=><section key={node.node_id}>
        <h3>{node.name}</h3><p>{node.definition||node.reason}</p>
        {!node.can_decide?<div style={{display:'grid',gap:8}}>
          <p>定义尚不明确（未生成独立对象提案）。若该节点仅作海外/非 A 股对标参考分组，可直接转为结构参考分组并继续发布：</p>
          <button type="button" className="quiet-button" disabled={busy} onClick={()=>markStructuralGroup(node)}>转为结构参考分组并继续发布</button>
        </div>:<>
          <label>身份选择<select aria-label={`${node.name}身份选择`} value={selected[node.node_id]||''}
            disabled={busy} onChange={event=>setSelected({...selected,[node.node_id]:event.target.value})}>
            <option value="">请选择</option><option value="__new">单独创建</option>
            {node.candidates.map(candidate=><option key={candidate.object_id} value={candidate.object_id}>复用：{candidate.name} · {candidate.definition}</option>)}
          </select></label>
          <button type="button" className="primary-button" disabled={busy||!selected[node.node_id]} onClick={()=>confirm(node)}>确认并继续</button>
        </>}
      </section>)}
    </AdminTaskDrawer>
  </>;
}
