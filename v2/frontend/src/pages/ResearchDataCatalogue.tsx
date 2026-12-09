import {useEffect,useState} from 'react';
import {Database,Eye,RefreshCw} from 'lucide-react';
import {readLab,type LabDataCatalogue,type LabDataDetail} from '../api/researchLab';
import ResearchDataRegistration from './ResearchDataRegistration';

const statuses:Record<string,string>={ready_for_registration:'数据登记条件满足',ready_for_current_method:'原关联法登记状态（历史）',data_not_ready:'数据条件不足',
  needs_confirmation:'来源语义待确认',research_not_allowed:'未获研究许可',registration_incomplete:'登记不完整',not_assessed:'未保存登记诊断'};
const factsStates:Record<string,string>={missing:'缺失',current:'绑定有效',stale:'来源绑定已失效',preview_only:'仅预览'};
const units:Record<string,string>={lot:'手',share:'股',unknown:'未知'};
const availability:Record<string,string>={unknown:'未知 · 仅限事后研究',source_verified:'来源声明已核实',rule_inferred:'按来源规则推定'};
const pending:Record<string,string>={source_semantics_not_confirmed:'来源语义尚未确认',volume_unit_unknown:'成交量单位未知',adjustment_unknown:'复权语义未知'};
const count=(v:number|null|undefined)=>v==null?'未检查':String(v);

export default function ResearchDataCatalogue() {
  const [catalogue,setCatalogue]=useState<LabDataCatalogue|null>(null);
  const [mode,setMode]=useState('datasets');
  const [selected,setSelected]=useState('');
  const [detail,setDetail]=useState<LabDataDetail|null>(null);
  const [tab,setTab]=useState('diagnostics');
  const [error,setError]=useState('');
  const [detailError,setDetailError]=useState('');
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    const c=new AbortController();setError('');
    setCatalogue(null);setDetail(null);
    Promise.all([
      readLab<LabDataCatalogue>('data-catalogue',c.signal),
      readLab<{schema_version:string;items:Array<{method_id:string;calculation_available:boolean}>}>('method-catalogue',c.signal),
    ]).then(([data,methods])=>{
      if(methods.schema_version!=='research_method_catalogue_v1' ||
        !methods.items.some(m=>m.method_id==='daily_metric_description_v1' && m.calculation_available===true))
        throw new Error('数据目录服务版本未对齐，请重启V2后端后刷新。');
      setCatalogue(data);
    })
      .catch(e=>{if(!c.signal.aborted)setError(String(e));});
    return ()=>c.abort();
  },[revision]);
  const rows=mode==='datasets'?catalogue?.items:mode==='previews'?catalogue?.previews:undefined;
  const active=rows?.find(r=>(mode==='datasets'?r.dataset_id:r.preview_hash)===selected) || rows?.[0];
  const id=active && (mode==='datasets'?active.dataset_id:active.preview_hash);
  useEffect(()=>{
    const c=new AbortController();setDetail(null);setDetailError('');
    if(id)readLab<LabDataDetail>(`data-catalogue/${mode==='datasets'?'datasets':'previews'}/${encodeURIComponent(id)}`,c.signal)
      .then(setDetail).catch(e=>{if(!c.signal.aborted)setDetailError(String(e));});
    return ()=>c.abort();
  },[id,mode,revision]);
  function switchMode(next:string){setMode(next);setSelected('');setTab(next==='datasets'?'diagnostics':'preview');}
  const p=detail?.diagnostics;
  return <section className="rl-catalogue" aria-label="数据能力目录">
    <div className="rl-catalogue-toolbar"><div className="rl-tabs" role="tablist" aria-label="数据目录类别">
      <button role="tab" aria-selected={mode==='datasets'} onClick={()=>switchMode('datasets')}>已登记数据 {catalogue?.items.length ?? ''}</button>
      <button role="tab" aria-selected={mode==='previews'} onClick={()=>switchMode('previews')}>登记预览 {catalogue?.previews.length ?? ''}</button>
      <button role="tab" aria-selected={mode==='materials'} onClick={()=>switchMode('materials')}>登记材料</button>
    </div><button className="rl-command" onClick={()=>setRevision(v=>v+1)} title="只读刷新数据目录" aria-label="刷新数据目录"><RefreshCw size={16}/></button></div>
    {mode==='materials' ? <ResearchDataRegistration onRegistered={()=>setRevision(v=>v+1)}/> : error ? <p className="rl-message" role="alert">{error}</p> : !catalogue ? <p className="rl-message" role="status">加载数据目录…</p> :
      <div className="rl-catalogue-layout"><aside className="rl-catalogue-list" aria-label="数据条目">
        {!rows?.length ? <p className="rl-empty">{mode==='datasets'?'暂无已登记数据':'暂无已保存预览'}</p> : rows.map(r=>{
          const key=mode==='datasets'?r.dataset_id:r.preview_hash!;
          return <button key={key} className="rl-catalogue-row" aria-pressed={id===key} data-dataset-id={r.dataset_id}
            onClick={()=>setSelected(key)}>
            <strong>{mode==='datasets'?<Database size={15}/>:<Eye size={15}/>} {r.source_label || '未记录来源名称'}</strong>
            <span>{r.symbols.length}股 · {r.calendar_count}日 · {r.start} — {r.end}</span>
            <span>{statuses[r.status] || r.status}</span><code title={r.dataset_id}>{r.dataset_id}</code>
          </button>;
        })}
      </aside><div className="rl-catalogue-detail">
        {detailError ? <p className="rl-message" role="alert">{detailError}</p> : !id ? <p className="rl-empty">暂无数据条目</p> : !detail ?
          <p role="status">读取已保存元信息…</p> : <>
          <h2>{detail.semantics?.source_label || '数据能力'}</h2>
          <p className="rl-data-identity"><code>{detail.dataset_id}</code></p>
          <div className="rl-summary"><strong>{statuses[detail.status] || detail.status}</strong>
            <span>{detail.kind==='saved_preview'?(detail.registered?'同版本已登记':'未登记 · 保存的预览'):'已登记'}</span>
            <span>研究许可：{detail.source.research_allowed?'允许':'未允许'}</span><span>外发：{detail.source.external_allowed?'允许':'关闭'}</span>
          </div>
          <div className="rl-tabs" role="tablist" aria-label="数据能力详情">
            <button role="tab" aria-selected={tab==='diagnostics'} onClick={()=>setTab('diagnostics')}>程序诊断</button>
            <button role="tab" aria-selected={tab==='semantics'} onClick={()=>setTab('semantics')}>来源声明</button>
            <button role="tab" aria-selected={tab==='preview'} onClick={()=>setTab('preview')}>登记预览</button>
          </div>
          {tab==='diagnostics' ? <section role="tabpanel" aria-label="程序诊断">
            {!p ? <p className="rl-warning">未保存程序诊断</p> : <>
              <p className={p.quality_ready?'rl-feedback':'rl-warning'}>程序质量：{p.quality_ready?'通过':'未通过'} · 行检查{p.checks_complete?'已完成':'未完成'}</p>
              <dl className="rl-quote">{[
                ['文件行数',String(p.rows)],['文件字节数',String(p.bytes)],['重复键',count(p.duplicate_keys)],
                ['无效键行',count(p.invalid_key_rows)],['非法日期',count(p.invalid_dates)],['日历外记录',count(p.out_of_calendar_rows)],
                ['缺失面板行',count(p.missing_rows)],['成交量异常',count(p.invalid_numbers?.volume)],
                ['收盘价异常',count(p.invalid_numbers?.close)],['复权因子异常',count(p.invalid_numbers?.adj_factor)],
                ['缺失字段',p.missing_fields.join('、') || '无'],['类型问题',p.invalid_types.join('、') || '无'],
                ['实际证券',p.actual_symbols?.join('、') || (p.actual_symbols?'无有效证券':'未检查')],
              ].map(([label,value])=><div className="rl-binding" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
              <h3>字段</h3><p>{p.fields.join(' · ')}</p>
            </>}
            <dl className="rl-quote"><dt>能力记录</dt><dd>{factsStates[detail.facts_state] || detail.facts_state}</dd>
              <dt>原关联法质量记录</dt><dd>{detail.facts?.quality_ready===true?'条件满足':detail.facts?.quality_ready===false?'条件未满足':'未记录'}</dd>
              <dt>当前登记检查</dt><dd>{detail.registration_admission.ready?'条件满足':'条件未满足或未核验'}</dd>
              <dt>文件完整性</dt><dd>{detail.current_file_checked?'hash已核验，未重做行检查':'当前文件未复检'}</dd></dl>
            <h3>指标窗口与方法准入</h3>
            <dl className="rl-quote">{detail.metric_capabilities.map(m=><div className="rl-binding" key={m.metric_id}>
              <dt>{m.metric_id==='volume_ratio_20_mean_excl_current'?'20日量比':m.metric_id==='adjusted_close_return_5'?'5日复权收益':'量比≥2'}</dt>
              <dd>{m.ready?'结构条件满足':'结构条件未满足'} · 窗口候选 {m.potential_observations} · 有效观测未计算</dd>
            </div>)}</dl>
            {detail.method_admissions.map(m=><div key={m.method_id}>
              <h4>{m.method_id==='daily_metric_description_v1'?'量比分布描述':'放量与5日收益关联'}</h4>
              <p className={m.ready?'rl-feedback':'rl-warning'}>{m.ready?'结构准入通过':'结构准入未通过'} · {m.execution_available?'已有执行实现，仍需计划确认与明确启动':'描述计算与发布已就绪；计划入口未接通，不可启动'}</p>
              {!!m.blockers.length && <p className="muted">阻断：{m.blockers.join(' · ')}</p>}
            </div>)}
          </section> : tab==='semantics' ? <section role="tabpanel" aria-label="来源声明">
            <p className={detail.semantics?.confirmed?'rl-feedback':'rl-warning'}>{detail.semantics?detail.semantics.confirmed?'来源声明已确认（非程序独立认证）':'来源声明待确认':'未保存来源确认记录'}</p>
            <dl className="rl-quote">{[
              ['来源名称',detail.semantics?.source_label || '未记录'],['来源依据',detail.semantics?.source_basis || '未记录'],
              ['成交量单位',units[detail.source.volume_unit] || detail.source.volume_unit],
              ['复权语义',detail.source.adjustment==='close_times_factor'?'收盘价 × 复权因子':'未知'],
              ['历史可得时间',availability[detail.source.available_time] || detail.source.available_time],
              ['时间依据',detail.source.availability_basis || '未记录'],['日历依据',detail.calendar_basis || '未记录'],
              ['声明研究许可',detail.semantics?(detail.semantics.research_allowed?'允许':'未允许'):'未记录'],
            ].map(([label,value])=><div className="rl-binding" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
            {!!detail.pending_confirmations.length && <ul className="rl-warning">{detail.pending_confirmations.map(c=><li key={c}>{pending[c] || c}</li>)}</ul>}
          </section> : <section role="tabpanel" aria-label="保存的登记预览">
            {!detail.preview ? <p className="rl-warning">未保存登记预览</p> : <>
              <p className="rl-feedback">只读预览 · {detail.kind==='saved_preview'?(detail.registered?'同版本已登记':'尚未登记'):'登记时保存'} · 当前文件{detail.current_file_checked?'hash已核验':'未复检'}</p>
              <dl className="rl-quote">{[
                ['数据ID',detail.preview.dataset_id],['预览指纹',detail.preview.preview_hash],['快照SHA-256',detail.preview.snapshot_sha256],
                ['来源指纹',detail.preview.source_hash],['能力指纹',detail.preview.facts_hash],
                ['预期证券',detail.source.symbols.join('、')],['预期范围',`${detail.source.calendar[0]} — ${detail.source.calendar[detail.source.calendar.length-1]} · ${detail.source.calendar.length}日`],
                ['评估范围','日频数据登记；指标与方法分别检查'],
              ].map(([label,value])=><div className="rl-binding" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
            </>}
          </section>}
          {!!detail.warnings.length && <ul className="rl-warning">{detail.warnings.map(w=><li key={w}>{w==='historical_availability_unknown_retrospective_only'?'历史可得时间未知，仅限事后研究，不代表历史预测可用。':w}</li>)}</ul>}
        </>}
      </div></div>}
  </section>;
}
