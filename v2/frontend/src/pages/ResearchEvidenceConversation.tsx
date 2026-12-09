import {useState} from 'react';
import type {LabRunResult} from '../api/researchLab';

type Props = {detail: LabRunResult; onResult: () => void; onFollowup: () => void};
const missing = '本轮未记录';
const method = 'daily_metric_description_v1';
const metric = 'volume_ratio_20_mean_excl_current';
const object = (v: unknown): v is Record<string, unknown> =>
  v !== null && typeof v === 'object' && !Array.isArray(v);
const records = (v: unknown): Record<string, unknown>[] => Array.isArray(v) ? v.filter(object) : [];
const digest = (v: unknown) => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v);
const number = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

function supportsReading({dataset, result, bundle, provenance: p, metric_observation_refs}: LabRunResult) {
  if (!p?.project_id || !p.approval_id || !p.attempt_id || !digest(p.plan_hash) || !digest(p.source_hash) ||
      !digest(p.snapshot_sha256) || p.inputs?.['snapshot.parquet'] !== p.snapshot_sha256 ||
      dataset?.method !== method || dataset.lookback !== 20 || dataset.definition_ref?.metric_id !== metric ||
      !digest(dataset.definition_ref.definition_hash) || !digest(p.artifacts?.['result.json']) ||
      !digest(p.artifacts?.['observations.parquet']) || result?.schema_version !== 'daily_metric_description_result_v1' ||
      bundle?.schema_version !== 'research_description_bundle_v1' || !digest(result.scope_ref)) return false;
  const sameDefinition = (d: unknown) => object(d) && d.metric_id === metric &&
    d.version === dataset.definition_ref.version && d.definition_hash === dataset.definition_ref.definition_hash;
  for (const a of [result, bundle] as Record<string, unknown>[]) {
    if (a.method !== method || a.unit !== 'multiple' || a.sample_policy !== 'ratio_only' ||
        !sameDefinition(a.definition_ref) || a.scope_ref !== result.scope_ref ||
        !object(a.source_ref) || a.source_ref.snapshot_sha256 !== p.snapshot_sha256) return false;
  }
  const refs = records(metric_observation_refs).filter(r => r.method_id === method &&
    r.scope_ref === result.scope_ref && r.unit === 'multiple' && r.sample_policy === 'ratio_only');
  return refs.some(r => r.name === 'per_stock_statistics' && r.artifact_name === 'result.json' &&
    r.artifact_sha256 === p.artifacts['result.json'] && r.json_pointer === '/statistics') &&
    refs.some(r => r.name === 'volume_ratio' && r.artifact_name === 'observations.parquet' &&
      r.artifact_sha256 === p.artifacts['observations.parquet'] && r.column === 'value' && sameDefinition(r.definition_ref));
}

const fields = {median:'中位数', q25:'下四分位数', q75:'上四分位数', n:'有效样本数',
  coverage:'覆盖与排除原因', definition_ref:'指标定义', limitations:'研究限制'};
const gaps = {
  window:'新窗口的量比尚未统计。', group:'新分组的分布尚未统计。',
  scope:'新范围所需的样本和覆盖情况尚未核实。', outcome:'本轮描述不能回答收益预测或市场归因。',
  other:'所需数据、方法和可行性待明确。',
};
const goals: Record<keyof typeof gaps,string> = {
  window:'改变均量窗口', group:'改变分组', scope:'改变股票或时段', outcome:'研究收益或原因', other:'其他变化',
};

function FieldReading({result, stock, field}: {result: LabRunResult['result']; stock: string; field: keyof typeof fields}) {
  let path: string = field;
  let answer = missing;
  if (field === 'definition_ref') {
    answer = '定义：当日成交量相对此前 20 日均量的倍数，不含当日。';
    path = 'definition_ref.metric_id、unit';
  } else if (field === 'limitations') {
    const limits = Array.isArray(result.limitations) ? result.limitations.filter(v => typeof v === 'string') : [];
    if (limits.length) answer = '限制：' + limits.join(' ');
  } else {
    if (!stock) return <p>请选择股票。</p>;
    const table = field === 'coverage' ? 'coverage' : 'statistics';
    const rows = records(result[table]).filter(r => r.stock_code === stock);
    const row = rows.length === 1 ? rows[0] : undefined;
    path = `${table}[stock_code=${stock}].`;
    if (field === 'coverage') {
      path += 'candidate_count、valid_count、excluded';
      const exclusions = object(row?.excluded) ? Object.entries(row.excluded) : [];
      const labels: Record<string,string> = {insufficient_history:'历史不足', invalid_volume_window:'成交量窗口无效'};
      answer = `候选日：${number(row?.candidate_count) ? row.candidate_count : missing}；有效日：${number(row?.valid_count) ? row.valid_count : missing}；排除：` +
        (exclusions.map(([reason,n]) => `${labels[reason] || reason}（${reason}）：${number(n) ? n : missing}`).join('；') || missing);
    } else {
      path += field;
      const value = row?.[field];
      if (number(value)) answer = field === 'n' ? `${value} 个有效观测` :
        `${value.toFixed(3)} 倍（原值 ${value}）。这是该股相对此前 20 日均量的样本${fields[field]}，不是上涨概率或置信区间。`;
    }
  }
  return <div aria-live="polite"><p>{answer}</p><p>依据：<code>result.json · {path}</code></p></div>;
}

function Conversation({detail, onResult, onFollowup, readable}: Props & {readable:boolean}) {
  const [stock, setStock] = useState('');
  const [field, setField] = useState<keyof typeof fields | ''>('');
  const [draft, setDraft] = useState('');
  const [goal, setGoal] = useState<keyof typeof goals | ''>('');
  const [baseline, setBaseline] = useState('');
  const p = detail.provenance;
  if(detail.dataset.method==='registered_table_program_v1')return null;
  return <details className="rl-provenance"><summary>交付后续谈</summary>
    <h4>读本轮证据</h4>
    {readable ? <>
      <label>股票 <select value={stock} onChange={e => setStock(e.target.value)}>
        <option value="">请选择股票</option>
        {detail.dataset.symbols.map(s => <option key={s}>{s}</option>)}
      </select></label>{' '}
      <label>证据项 <select value={field} onChange={e => setField(e.target.value as typeof field)}>
        <option value="">请选择字段或口径</option>
        {Object.entries(fields).map(([k,v]) => <option key={k} value={k}>{v}</option>)}
      </select></label>
      {field && <FieldReading result={detail.result} stock={stock} field={field}/>}
    </> : <p>{missing}可核对的量比描述依据。仍可查看原结果或表达意愿。</p>}
    <h4>需澄清的比较基准</h4>
    <label>“高或低”要与什么比较？ <input value={baseline} onChange={e => setBaseline(e.target.value)}/></label>
    <p>{baseline.trim() ? '基准仅作草稿；本轮未据此比较。' : '基准待明确，不作高低判断。'}</p>
    <h4>待审意愿（未保存、未登记）</h4>
    <label>用户原话 <textarea value={draft} onChange={e => setDraft(e.target.value)}/></label>
    <label>目标变化 <select value={goal} onChange={e => setGoal(e.target.value as typeof goal)}>
      <option value="">尚未指定</option>
      {Object.entries(goals).map(([k,v]) => <option key={k} value={k}>{v}</option>)}
    </select></label>
    <p>未决条件：{goal ? gaps[goal] : '目标、窗口或范围未指定的部分待澄清。'}</p>
    <p>依附运行：<code>{p?.attempt_id || missing}</code>。草稿不占预算，不改变问题版本，不启动或结束研究。</p>
    <button type="button" disabled={!draft && !goal && !baseline}
      onClick={() => {setDraft(''); setGoal(''); setBaseline('');}}>取消草稿</button>
    <p>本面板不核验交接资格；可用动作以原“下一步”为准，草稿不能登记候选。</p>
    <button type="button" onClick={onResult}>查看结构化结果</button>{' '}
    <button type="button" onClick={onFollowup}>查看原下一步</button>
  </details>;
}

export default function ResearchEvidenceConversation(props: Props) {
  const p = props.detail.provenance;
  const readable = supportsReading(props.detail);
  const key = JSON.stringify([p?.project_id, p?.approval_id, p?.attempt_id, p?.plan_hash, p?.source_hash,
    p?.snapshot_sha256, p?.artifacts?.['result.json'], p?.artifacts?.['bundle.json'], p?.artifacts?.['observations.parquet'], readable]);
  return <Conversation key={key} {...props} readable={readable}/>;
}
