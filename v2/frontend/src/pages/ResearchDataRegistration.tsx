import {useEffect,useRef,useState} from 'react';
import {Check,ClipboardCheck} from 'lucide-react';
import {readLab,writeLab,type LabMaterial,type LabSourceSemantics,type LabRegistrationPreview,type LabDataDetail,type LabSourceConfirmation} from '../api/researchLab';
import ResearchQDCReview from './ResearchQDCReview';

const blank:LabSourceSemantics={source_label:'',source_basis:'',confirmed:false,research_allowed:false,
  volume_unit:'unknown',adjustment:'unknown',available_time:'unknown',availability_basis:''};
export default function ResearchDataRegistration({onRegistered}:{onRegistered:()=>void}) {
  const [items,setItems]=useState<LabMaterial[]>([]);const [loaded,setLoaded]=useState(false);
  const [id,setId]=useState('');const [sem,setSem]=useState<LabSourceSemantics>(blank);
  const [sources,setSources]=useState<LabSourceConfirmation[]>([]);const [reuseId,setReuseId]=useState('');
  const [sourcesLoading,setSourcesLoading]=useState(false);
  const [preview,setPreview]=useState<LabRegistrationPreview|null>(null);
  const [result,setResult]=useState<LabDataDetail|null>(null);const [approved,setApproved]=useState(false);
  const [busy,setBusy]=useState(false);const lock=useRef(false);const [error,setError]=useState('');
  useEffect(()=>{const c=new AbortController();
    readLab<{items:LabMaterial[]}>('registration-materials',c.signal).then(v=>{setItems(v.items);setLoaded(true);})
      .catch(e=>{if(!c.signal.aborted)setError(String(e));});return ()=>c.abort();},[]);
  useEffect(()=>{
    const c=new AbortController();setSources([]);
    if(!id){setSourcesLoading(false);return ()=>c.abort();}
    setSourcesLoading(true);
    readLab<{items:LabSourceConfirmation[]}>(`registration-materials/${encodeURIComponent(id)}/source-confirmations`,c.signal)
      .then(v=>{setSources(v.items);setSourcesLoading(false);})
      .catch(e=>{if(!c.signal.aborted){setError(String(e));setSourcesLoading(false);}});
    return ()=>c.abort();
  },[id]);
  const material=items.find(m=>m.material_id===id);
  function reset(){setPreview(null);setResult(null);setApproved(false);setError('');}
  function selectMaterial(value:string){setId(value);setReuseId('');setSources([]);setSem({...blank});reset();}
  async function acceptMaterial(value:string){
    const v=await readLab<{items:LabMaterial[]}>('registration-materials');
    setItems(v.items);setLoaded(true);selectMaterial(value);
  }
  function change<K extends keyof LabSourceSemantics>(key:K,value:LabSourceSemantics[K]){setSem(v=>({...v,[key]:value}));reset();}
  async function submit(confirm=false){
    if(lock.current || !material || (confirm && (!preview?.can_confirm || !approved)))return;
    lock.current=true;setBusy(true);setError('');
    try {
      if(confirm && preview){
        const v=await writeLab<LabDataDetail>('registration-confirm',{material_id:id,preview_hash:preview.preview_hash,request_hash:preview.request_hash,confirm_registration:true});
        setResult(v);setApproved(false);onRegistered();
      } else {
        setPreview(null);setResult(null);setApproved(false);
        setPreview(await writeLab<LabRegistrationPreview>('registration-preview',reuseId?
          {material_id:id,reuse_source_dataset_id:reuseId}:{material_id:id,semantics:sem}));
      }
    } catch(e){setError(String(e));setApproved(false);}finally{lock.current=false;setBusy(false);}
  }
  return <section className="rl-registration" aria-label="受控数据登记">
    <ResearchQDCReview onMaterial={acceptMaterial} disabled={busy}/>
    <h2>待登记材料</h2>
    {error && <p role="alert" className="rl-warning">{error}</p>}
    {!loaded ? <p role="status">读取材料目录…</p> : !items.length ? <p className="rl-empty">暂无已准备的受控材料</p> : <>
      <fieldset disabled={busy} className="rl-registration-fields">
        <label>材料<select aria-label="材料" value={id} onChange={e=>selectMaterial(e.target.value)}>
          <option value="">选择材料</option>{items.map(m=><option key={m.material_id} value={m.material_id}>{m.label}</option>)}
        </select></label>
        {material && <>
          <dl className="rl-quote"><dt>材料编号</dt><dd><code>{id}</code></dd><dt>快照SHA-256</dt><dd><code>{material.sha256}</code></dd>
            <dt>大小</dt><dd>{material.bytes} 字节 · 文件未复检</dd><dt>证券</dt><dd>{material.symbols.join('、')}</dd>
            <dt>声明日历</dt><dd>{material.calendar[0]} — {material.calendar[material.calendar.length-1]} · {material.calendar.length}日</dd>
            <dt>日历依据</dt><dd>{material.calendar_basis}</dd></dl>
          {sourcesLoading && <p role="status">核对已有来源确认…</p>}
          {!!sources.length && <label>来源声明方式<select aria-label="来源声明方式" value={reuseId} onChange={e=>{
            setReuseId(e.target.value);setSem(sources.find(s=>s.dataset_id===e.target.value)?.semantics || {...blank});reset();
          }}><option value="">填写并确认新声明</option>{sources.map(s=><option key={s.dataset_id} value={s.dataset_id}>
            沿用：{s.semantics.source_label}（{s.confirmed_by}）</option>)}</select></label>}
          <fieldset disabled={!!reuseId} className="rl-registration-fields">
          <label>来源名称<input required maxLength={300} value={sem.source_label} onChange={e=>change('source_label',e.target.value)}/></label>
          <label>来源依据<textarea required maxLength={2000} value={sem.source_basis} onChange={e=>change('source_basis',e.target.value)}/></label>
          <div className="rl-registration-grid">
            <label>成交量单位<select aria-label="成交量单位" value={sem.volume_unit} onChange={e=>change('volume_unit',e.target.value as LabSourceSemantics['volume_unit'])}>
              <option value="unknown">未知</option><option value="lot">手</option><option value="share">股</option></select></label>
            <label>复权语义<select aria-label="复权语义" value={sem.adjustment} onChange={e=>change('adjustment',e.target.value as LabSourceSemantics['adjustment'])}>
              <option value="unknown">未知</option><option value="close_times_factor">收盘价 × 复权因子</option></select></label>
          </div>
          <label>历史可得时间<select aria-label="历史可得时间" value={sem.available_time} onChange={e=>change('available_time',e.target.value as LabSourceSemantics['available_time'])}>
            <option value="unknown">未知 · 仅限事后研究</option><option value="source_verified">按来源核实</option><option value="rule_inferred">按来源规则推定</option></select></label>
          <label>时间依据<textarea maxLength={2000} value={sem.availability_basis} onChange={e=>change('availability_basis',e.target.value)}/></label>
          <label className="rl-check"><input type="checkbox" checked={sem.research_allowed} onChange={e=>change('research_allowed',e.target.checked)}/>来源许可允许本地研究</label>
          {!reuseId && <label className="rl-check"><input type="checkbox" checked={sem.confirmed} onChange={e=>change('confirmed',e.target.checked)}/>我已核对上述来源、单位与复权声明</label>}
          </fieldset>
          {!!reuseId && <p>沿用已有明确确认 · {sources.find(s=>s.dataset_id===reuseId)?.confirmed_by}</p>}
          <p>外发：关闭</p>
          <button className="rl-command" disabled={sourcesLoading || !sem.source_label.trim() || !sem.source_basis.trim() || (sem.available_time!=='unknown' && !sem.availability_basis.trim())}
            onClick={()=>void submit()}><ClipboardCheck size={16}/>{busy?'处理中…':'检查并生成预览'}</button>
        </>}
      </fieldset>
      {preview && <section className="rl-registration-preview" aria-label="本次登记预览">
        <h3>本次登记预览</h3>
        <p className={preview.can_confirm?'rl-feedback':'rl-warning'}>{preview.can_confirm?'数据登记条件满足（不等于方法可执行）':'登记条件未满足'}</p>
        {preview.source_reuse && <p>已沿用来源确认：{preview.source_reuse.confirmed_by} · {preview.source_reuse.dataset_id}</p>}
        <dl className="rl-quote"><dt>预览指纹</dt><dd><code>{preview.preview_hash}</code></dd>
          <dt>数据ID</dt><dd><code>{preview.detail.dataset_id}</code></dd>
          <dt>程序质量</dt><dd>{preview.detail.diagnostics?.quality_ready?'通过':'未通过'}</dd>
          <dt>来源声明</dt><dd>{sem.confirmed?'已确认（非程序认证）':'待确认'}</dd>
          <dt>行数</dt><dd>{preview.detail.diagnostics?.rows ?? '未检查'}</dd>
          <dt>缺失字段</dt><dd>{preview.detail.diagnostics?.missing_fields.join('、') || '无'}</dd>
          <dt>面板缺行</dt><dd>{preview.detail.diagnostics?.missing_rows ?? '未检查'}</dd></dl>
        <details><summary>完整程序诊断</summary><dl className="rl-quote">{[
          ['重复键',preview.detail.diagnostics?.duplicate_keys],['无效键行',preview.detail.diagnostics?.invalid_key_rows],
          ['非法日期',preview.detail.diagnostics?.invalid_dates],['日历外记录',preview.detail.diagnostics?.out_of_calendar_rows],
          ['成交量异常',preview.detail.diagnostics?.invalid_numbers?.volume],['收盘价异常',preview.detail.diagnostics?.invalid_numbers?.close],
          ['复权因子异常',preview.detail.diagnostics?.invalid_numbers?.adj_factor],
        ].map(([k,v])=><div className="rl-binding" key={String(k)}><dt>{k}</dt><dd>{v ?? '未检查'}</dd></div>)}</dl>
          <p>字段类型问题：{preview.detail.diagnostics?.invalid_types.join('、') || '无'}</p></details>
        {!preview.can_confirm && <p className="rl-warning">请核对数据检查、来源确认、单位、复权及研究许可；当前不能登记。</p>}
        {sem.available_time==='unknown' && <p className="rl-warning">历史可得时间未知，仅限事后研究，不代表历史预测可用。</p>}
        {!result && <><label className="rl-check"><input type="checkbox" disabled={busy || !preview.can_confirm} checked={approved} onChange={e=>setApproved(e.target.checked)}/>
          我已审阅本次诊断、来源声明与预览指纹，确认登记</label>
          <button className="rl-command" disabled={busy || !approved || !preview.can_confirm} onClick={()=>void submit(true)}><Check size={16}/>确认登记此版本</button></>}
      </section>}
      {result && <p role="status" className="rl-feedback">登记完成 · {result.dataset_id} · 外发关闭 · 未批准或启动研究</p>}
    </>}
  </section>;
}
