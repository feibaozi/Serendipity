import {useEffect,useRef,useState} from 'react';
import {ClipboardCheck,RefreshCw} from 'lucide-react';
import {readLab,writeLab} from '../api/researchLab';

type Review={
  purpose:string;symbols:string[];start:string;end:string;sessions:number;
  reads:{path:string;columns:string[];bytes:number;rows:number;sha256:string}[];
  source_bytes:number;source_rows:number;snapshot_rows:number;snapshot_bytes:number;
  read_manifest_sha256:string;snapshot_sha256:string;review_hash:string;
  budget:{max_input_file_bytes:number;max_input_file_rows:number;max_snapshot_rows:number;max_snapshot_bytes:number;
    threads:number;execution_time_budget_seconds:number;model_calls:number};
};
const mib=(bytes:number)=>(bytes/1024**2).toFixed(2);

export default function ResearchQDCReview({onMaterial,disabled}:{onMaterial:(id:string)=>Promise<void>;disabled:boolean}){
  const [review,setReview]=useState<Review|null>(null);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [checked,setChecked]=useState(false);
  const [done,setDone]=useState(false);
  const [stale,setStale]=useState(false);
  const [error,setError]=useState('');
  const lock=useRef(false);
  async function load(signal?:AbortSignal){
    setLoading(true);setChecked(false);setDone(false);setError('');
    try{const v=await readLab<{preview:Review|null}>('qdc-read-review',signal);setReview(v.preview);setStale(false);}
    catch{if(!signal?.aborted){setStale(true);setError('无法读取 QDC 审阅预览。');}}
    finally{if(!signal?.aborted)setLoading(false);}
  }
  useEffect(()=>{const c=new AbortController();void load(c.signal);return ()=>c.abort();},[]);
  async function confirm(){
    if(!review||!checked||done||stale||disabled||lock.current)return;
    lock.current=true;setBusy(true);setError('');
    try{
      const result=await writeLab<{material_id:string}>('qdc-read-review/confirm',{review_hash:review.review_hash,confirm_handoff:true});
      setDone(true);
      try{await onMaterial(result.material_id);}
      catch{setError('材料已交接，目录刷新失败。可重新打开数据页面查看。');}
    }catch{setStale(true);setError('未确认交接结果。请重新读取预览，核对来源和快照指纹。');}
    finally{lock.current=false;setChecked(false);setBusy(false);}
  }
  return <div aria-label="QDC 读取审阅">
    <h3>QDC 读取审阅</h3>
    {error&&<p className="rl-warning" role="alert">{error}</p>}
    {loading?<p role="status">读取 QDC 预览…</p>:!review?<p className="rl-empty">暂无已准备的 QDC 读取预览</p>:<>
      <dl className="rl-quote">
        <dt>用途</dt><dd>{review.purpose}</dd>
        <dt>标的与日期</dt><dd>{review.symbols.join('、')} · {review.start} 至 {review.end} · {review.sessions} 日</dd>
        <dt>输入预算</dt><dd>{mib(review.source_bytes)} / {mib(review.budget.max_input_file_bytes)} MiB · {review.source_rows} / {review.budget.max_input_file_rows} 行</dd>
        <dt>快照预算</dt><dd>{review.snapshot_rows} / {review.budget.max_snapshot_rows} 行 · {review.snapshot_bytes} / {review.budget.max_snapshot_bytes} 字节</dd>
        <dt>构建约束</dt><dd>{review.budget.threads} 线程 · {review.budget.execution_time_budget_seconds} 秒验收阈值 · {review.budget.model_calls} 次模型调用</dd>
        <dt>来源清单 SHA-256</dt><dd><code>{review.read_manifest_sha256}</code></dd>
        <dt>快照 SHA-256</dt><dd><code>{review.snapshot_sha256}</code></dd>
        <dt>审阅指纹</dt><dd><code>{review.review_hash}</code></dd>
      </dl>
      <details><summary>读取分卷与字段（{review.reads.length}）</summary>
        <dl className="rl-quote">{review.reads.map(file=><div className="rl-binding" key={file.path}>
          <dt>分卷</dt><dd><code>{file.path}</code><br/>{file.columns.join('、')} · {file.rows} 行 · {file.bytes} 字节<br/><code>{file.sha256}</code></dd>
        </div>)}</dl>
      </details>
      {done?<p className="rl-feedback" role="status">已交接至待登记材料。尚未登记、批准或启动研究。</p>:<>
        <label className="rl-check"><input type="checkbox" checked={checked} disabled={stale||busy||loading||disabled} onChange={e=>setChecked(e.target.checked)}/>
          我已审阅读取范围、指纹与用途，同意交给待登记材料</label>
        <button className="rl-command" disabled={!checked||stale||busy||loading||disabled} onClick={()=>void confirm()}><ClipboardCheck size={16}/>{busy?'核对并交接中…':'确认并交接'}</button>
      </>}
    </>}
    <button className="rl-command" disabled={busy||loading||disabled} onClick={()=>void load()}><RefreshCw size={16}/>重新读取预览</button>
  </div>;
}
