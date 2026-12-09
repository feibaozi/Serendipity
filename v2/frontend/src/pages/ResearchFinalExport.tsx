import {useEffect, useRef, useState} from 'react';

export type ExportBinding = {project:string; epoch:number; manifest_hash:string; receipt_hash:string};
const format = 'html', template_version = 'research_project_final_html_v1';
const object = (v:unknown):v is Record<string,unknown> => !!v && typeof v==='object' && !Array.isArray(v);
const hash = (v:unknown):v is string => typeof v==='string' && /^[a-f0-9]{64}$/.test(v);
type Status = {state:'unpublished'|'pending_verification'|'recovery_ready'} |
  {state:'published'; sha:string; bytes:number; at:string};
type Action = 'status'|'generate'|'check_recovery'|'recover'|'read';

async function sha256(bytes:ArrayBuffer) {
  if (!crypto.subtle) throw new Error('当前浏览器上下文不支持 SHA-256 核验。');
  const sum=await crypto.subtle.digest('SHA-256',bytes);
  return Array.from(new Uint8Array(sum),b=>b.toString(16).padStart(2,'0')).join('');
}

// Publication uses canonical sorted JSON for these flat sets of scalar fields.
async function seal(fields:Record<string,unknown>) {
  return sha256(new TextEncoder().encode(JSON.stringify(fields,Object.keys(fields).sort())).buffer);
}

async function verify(raw:unknown,b:ExportBinding,action:Exclude<Action,'read'>):Promise<Status> {
  const key={project_id:b.project,epoch:b.epoch,receipt_hash:b.receipt_hash,format,template_version};
  const bound={...key,manifest_hash:b.manifest_hash};
  const matches=(v:unknown)=>object(v) && Object.entries(bound).every(([k,x])=>v[k]===x);
  if (!object(raw) || !matches(raw)) throw new Error('导出状态与当前锁版不一致。');
  if (action==='status' && (raw.state==='unpublished' || raw.state==='pending_verification') && raw.receipt===null)
    return {state:raw.state};
  if (action==='check_recovery' && raw.state==='recovery_ready' && raw.receipt===null)
    return {state:'recovery_ready'};
  const r=raw.receipt;
  if (raw.state!=='published' || !object(r) || !matches(r) || !hash(r.report_sha256) ||
      typeof r.byte_count!=='number' || !Number.isSafeInteger(r.byte_count) || r.byte_count<=0 ||
      typeof r.published_at!=='string' || !Number.isFinite(Date.parse(r.published_at)) ||
      r.export_key!==await seal(key) || r.export_receipt_hash!==await seal({...bound,export_key:r.export_key,
        report_sha256:r.report_sha256,byte_count:r.byte_count,published_at:r.published_at}))
    throw new Error('发布回执或报告绑定无法核对。');
  return {state:'published',sha:r.report_sha256,bytes:r.byte_count,at:r.published_at};
}

export default function ResearchFinalExport(binding:ExportBinding) {
  const [status,setStatus]=useState<Status|null>(null), [error,setError]=useState('');
  const [busy,setBusy]=useState(false), [html,setHtml]=useState<string|null>(null);
  const pending=useRef<AbortController|null>(null);
  useEffect(()=>()=>{pending.current?.abort();},[]);
  const base='projects/'+encodeURIComponent(binding.project)+'/final-export';
  const url='/api/v2/research-lab/'+base+'/'+encodeURIComponent(binding.receipt_hash);

  async function act(action:Action) {
    if (pending.current || (action==='generate' && status?.state!=='unpublished') ||
        (action==='check_recovery' && status?.state!=='pending_verification') ||
        (action==='recover' && status?.state!=='recovery_ready') ||
        (action==='read' && status?.state!=='published')) return;
    const c=new AbortController();
    pending.current=c;setBusy(true);setError('');setHtml(null);setStatus(null);
    try {
      if (action==='read') {
        if (status?.state!=='published') return;
        const response=await fetch(url+'/report',{signal:c.signal,cache:'no-store'});
        if (!response.ok || response.headers.get('Content-Type')?.split(';')[0].trim()!=='text/html')
          throw new Error('最终报告不可读。');
        const bytes=await response.arrayBuffer();
        if (bytes.byteLength!==status.bytes || await sha256(bytes)!==status.sha) throw new Error('最终报告与发布回执不一致。');
        const text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
        if (!c.signal.aborted) {setStatus(status);setHtml(text);}
      } else {
        let raw:unknown;
        if (action==='status') {
          const response=await fetch(url,{signal:c.signal,cache:'no-store'});
          if (!response.ok) throw new Error('无法读取导出状态（'+response.status+'）。');
          raw=await response.json();
        } else {
          const response=await fetch('/api/v2/research-lab/'+base,{
            method:'POST',signal:c.signal,headers:{'Content-Type':'application/json'},
            body:JSON.stringify({receipt_hash:binding.receipt_hash,format,template_version,operation:action,confirm_export:true}),
          }).catch(()=>{throw new Error('未收到导出操作回包。');});
          if (!response.ok) {
            if (action==='check_recovery' && response.status===409) {
              const failure:unknown=await response.json().catch(()=>null);
              if (object(failure) && failure.detail==='export_evidence_conflict')
                throw new Error('冻结证据损坏或归属不符，不能恢复。');
              if (object(failure) && failure.detail==='export_recovery_busy')
                throw new Error('未取得导出写锁，无法核实恢复条件。');
            }
            throw new Error('导出操作未成功（'+response.status+'）。');
          }
          raw=await response.json().catch(()=>{throw new Error('无法核对导出操作回包。');});
        }
        const next=await verify(raw,binding,action);
        if (!c.signal.aborted) setStatus(next);
      }
    } catch (e) {
      if (!c.signal.aborted) setError(e instanceof Error ? e.message : '导出结果未知。');
    } finally {
      if (!c.signal.aborted) {pending.current=null;setBusy(false);}
    }
  }
  return <section aria-label="最终报告导出"><details><summary>课题最终报告</summary>
    <button type="button" disabled={busy} onClick={()=>void act('status')}>查询导出状态</button>
    {busy && <p role="status">正在核对导出…</p>}
    {error && <p role="alert">{error} 状态待核实，请手动查询；不会自动重试。</p>}
    {status?.state==='unpublished' && <><p>尚未发布最终报告。</p>
      <button type="button" onClick={()=>void act('generate')}>生成最终 HTML</button></>}
    {status?.state==='pending_verification' && <><p>发现未发布的暂存，恢复条件尚未核实。</p>
      <button type="button" onClick={()=>void act('check_recovery')}>核实恢复条件</button></>}
    {status?.state==='recovery_ready' && <><p>恢复条件已核实。恢复时仍须重新核对写锁和冻结证据。</p>
      <button type="button" onClick={()=>void act('recover')}>恢复最终 HTML 导出</button></>}
    {status?.state==='published' && <><p>已发布 · {status.at} · {status.bytes} 字节</p>
      <p>报告 SHA-256：<code>{status.sha}</code></p>
      {html===null ? <button type="button" onClick={()=>void act('read')}>阅读最终报告</button> :
        <><button type="button" onClick={()=>setHtml(null)}>关闭最终报告</button>
          <iframe title="课题最终 HTML" className="rl-report" sandbox="" referrerPolicy="no-referrer"
            srcDoc={'<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'+html}/></>}
    </>}
  </details></section>;
}
