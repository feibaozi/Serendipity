import type {LabRunResult} from '../api/researchLab';

const missing = '未记录';
const method = 'daily_metric_description_v1';
const metric = 'volume_ratio_20_mean_excl_current';
const record = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v);
const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const count = (v: unknown) => finite(v) ? String(v) : missing;
const ratio = (v: unknown) => finite(v) ? v.toFixed(3) : missing;
const reasons: Record<string, string> = {
  insufficient_history: '历史不足', invalid_volume_window: '成交量窗口无效',
};

export default function ResearchDescriptionEvidence({detail}: {detail: LabRunResult}) {
  const {dataset, bundle, result, provenance} = detail;
  const snapshot = provenance?.snapshot_sha256;
  if (!provenance?.project_id || !provenance.approval_id || !provenance.attempt_id || !snapshot ||
      dataset?.method !== method || dataset.definition_ref?.metric_id !== metric ||
      bundle?.schema_version !== 'research_description_bundle_v1' ||
      result?.schema_version !== 'daily_metric_description_result_v1') return null;

  // Both artifacts must describe the metric and snapshot of the selected run.
  for (const artifact of [result, bundle] as Record<string, unknown>[]) {
    const def = artifact.definition_ref;
    if (artifact.method !== method || artifact.unit !== 'multiple' ||
        !record(def) || def.metric_id !== metric || def.version !== dataset.definition_ref.version ||
        def.definition_hash !== dataset.definition_ref.definition_hash ||
        !record(artifact.source_ref) || artifact.source_ref.snapshot_sha256 !== snapshot) return null;
  }
  if (!Array.isArray(result.statistics)) return null;
  const rows = result.statistics.filter(record);
  if (!rows.length) return null;
  const coverage = new Map((Array.isArray(result.coverage) ? result.coverage : [])
    .filter(record).filter(r => typeof r.stock_code === 'string').map(r => [r.stock_code, r]));
  const high = Math.max(1, ...rows.flatMap(r => [r.q25, r.median, r.q75].filter(finite)));
  const x = (value: number) => 8 + value / high * 184;
  const limitations = Array.isArray(result.limitations)
    ? result.limitations.filter((v): v is string => typeof v === 'string') : [];
  const binding = [provenance.project_id, provenance.approval_id, provenance.attempt_id, snapshot].join(':');
  return <section key={binding} aria-label="量比分布证据">
    <h4>量比分布：相对此前 20 日均量</h4>
    <p>线段为中间 50% 的观测，圆点为中位数；虚线为 1 倍，即此前均量。</p>
    <div style={{overflowX: 'auto'}}>
      <table style={{width: '100%', fontVariantNumeric: 'tabular-nums'}}>
        <thead><tr>{['股票代码', '量比区间（倍）', 'n', 'Q25（倍）', '中位数（倍）', 'Q75（倍）']
          .map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
        <tbody>{rows.map(({stock_code, n, q25, median, q75}, i) => <tr key={i}>
          <th scope="row">{typeof stock_code === 'string' ? stock_code : missing}</th>
          <td style={{minWidth: 130}}>
            <svg viewBox="0 0 200 28" width="100%" height="30" role="img"
              aria-label={`Q25：${ratio(q25)}，中位数：${ratio(median)}，Q75：${ratio(q75)}（倍）`}>
              <line x1="8" x2="192" y1="14" y2="14" stroke="currentColor" opacity=".24"/>
              <line x1={x(1)} x2={x(1)} y1="1" y2="27" stroke="currentColor" strokeDasharray="3 2"/>
              {finite(q25) && finite(q75) && <line x1={x(q25)} x2={x(q75)} y1="14" y2="14"
                stroke="#338779" strokeWidth="6"/>}
              {finite(median) && <circle cx={x(median)} cy="14" r="4" fill="currentColor"/>}
            </svg>
          </td>
          <td>{count(n)}</td><td>{ratio(q25)}</td><td>{ratio(median)}</td><td>{ratio(q75)}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <details><summary>计算明细</summary>
      <p>有效股票日合计：{count(result.observation_count)}；单位：倍（{String(result.unit)}）；
        分位插值：{typeof result.quantile_interpolation === 'string' ? result.quantile_interpolation : missing}</p>
      <dl>{rows.map(({stock_code}, i) => {
        const row = coverage.get(stock_code);
        const exclusions = record(row?.excluded) ? Object.entries(row.excluded) : [];
        return <div key={i}><dt>{typeof stock_code === 'string' ? stock_code : missing}</dt>
          <dd>候选：{count(row?.candidate_count)}；有效：{count(row?.valid_count)}；
            排除：{exclusions.map(([reason, n]) => `${reasons[reason] ?? reason}：${count(n)}`).join('、') || missing}</dd>
        </div>;
      })}</dl>
      <p>研究限制：{limitations.join(' ') || missing}</p>
    </details>
  </section>;
}
