import {useEffect, useRef, useState} from 'react';
import {readLab, type LabRunResult} from '../api/researchLab';
import type {DecisionCard} from './ResearchDecisionCard';

const assets = {'report.html':'本次运行原报告', 'bundle.json':'结构化报告',
  'result.json':'统计及图表数源', 'observations.parquet':'观测底稿'};
const missing = '未记录';
const object = (v:unknown): v is Record<string,unknown> => !!v && typeof v === 'object' && !Array.isArray(v);
const text = (v:unknown): v is string => typeof v === 'string' && !!v.trim();
const hash = (v:unknown): v is string => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v);
const value = (v:unknown) => typeof v === 'number' && Number.isFinite(v) ? String(v) : missing;
const rows = (v:unknown): Record<string,unknown>[] => Array.isArray(v) ? v.filter(object) : [];
const symbols = (v:unknown): v is string[] => Array.isArray(v) && v.length > 0 &&
  v.every(text) && new Set(v).size === v.length;

function evidenceIssues({dataset, result, bundle, provenance:p, metric_observation_refs:refs}:LabRunResult) {
  const issues:string[] = [];
  if (![p?.project_id,p?.approval_id,p?.attempt_id].every(text)) issues.push('运行归属缺失');
  if (!hash(p?.plan_hash) || !hash(p?.source_hash)) issues.push('计划或来源指纹缺失');
  if (!hash(p?.snapshot_sha256) || p.inputs?.['snapshot.parquet'] !== p.snapshot_sha256) issues.push('输入快照不一致');
  for (const name of Object.keys(assets)) {
    if (!hash(p?.artifacts?.[name])) issues.push(name + ' 缺少产物指纹');
  }
  for (const ref of refs ?? []) {
    if (Object.keys(assets).includes(ref.artifact_name) && ref.artifact_sha256 !== p?.artifacts?.[ref.artifact_name])
      issues.push(ref.artifact_name + ' 引用指纹不一致');
  }
  if (dataset?.method !== 'daily_metric_description_v1' || dataset.lookback !== 20 ||
      dataset.definition_ref?.metric_id !== 'volume_ratio_20_mean_excl_current' ||
      !hash(dataset.definition_ref.definition_hash) || result?.schema_version !== 'daily_metric_description_result_v1' ||
      bundle?.schema_version !== 'research_description_bundle_v1') return [...issues,'不是可核对的量比描述结果'];
  for (const [name,a] of [['result.json',result],['bundle.json',bundle]] as const) {
    const artifact: Record<string,unknown> = a;
    const source = artifact.source_ref, scope = artifact.scope, def = artifact.definition_ref;
    if (!object(source) || source.snapshot_sha256 !== p?.snapshot_sha256 ||
        !hash(p?.execution_code_ref) || source.execution_code_ref !== p.execution_code_ref ||
        ('source_hash' in source && source.source_hash !== p.source_hash)) issues.push(name + ' 来源或快照不一致');
    if (artifact.method !== dataset.method || artifact.unit !== 'multiple' || !object(def) ||
        def.metric_id !== dataset.definition_ref.metric_id || def.version !== dataset.definition_ref.version ||
        def.definition_hash !== dataset.definition_ref.definition_hash) issues.push(name + ' 指标口径不一致');
    if (!object(scope) || !symbols(scope.symbols) || !symbols(dataset.symbols) ||
        scope.symbols.length !== dataset.symbols.length || !scope.symbols.every(s => dataset.symbols.includes(s)) ||
        !Array.isArray(scope.calendar) || !scope.calendar.length || scope.calendar.length !== dataset.calendar_count ||
        scope.calendar[0] !== dataset.start || scope.calendar[scope.calendar.length-1] !== dataset.end ||
        !hash(result.scope_ref) || artifact.scope_ref !== result.scope_ref) issues.push(name + ' 范围不一致或含重复股票');
  }
  for (const key of ['statistics','coverage']) {
    const codes = rows(result[key]).map(r => r.stock_code);
    if (new Set(codes).size !== codes.length || codes.some(c => typeof c !== 'string' || !Array.isArray(dataset.symbols) || !dataset.symbols.includes(c)))
      issues.push(key + ' 股票代码重复或不在范围内');
  }
  return issues;
}

function cardIssue(card:DecisionCard, p:LabRunResult['provenance']) {
  if (card?.project_id !== p.project_id || card?.approval_id !== p.approval_id || card?.attempt_id !== p.attempt_id)
    return '决策卡的课题、批准或执行回执不一致';
  for (const key of ['plan_hash','source_hash','snapshot_sha256','execution_code_ref'] as const)
    if (key in card && (card as unknown as Record<string,unknown>)[key] !== p[key]) return '决策卡来源不一致：' + key;
  const q = card.question_version;
  if (q?.state === 'stale') return '问题版本已失效（stale）';
  if (!q || !(q.state === 'original' ? /^original:[0-9a-f]{64}$/.test(q.version_key) :
      q.state === 'confirmed' && hash(q.version_key)) || !text(q.question) || !text(q.original_question) ||
      (q.state === 'original' && q.original_question !== q.question)) return '无法核对问题版本';
  if ((q.state === 'original' && 'handoff_hash' in card && q.version_key !== 'original:' + card.handoff_hash) ||
      (q.state === 'confirmed' && 'context_hash' in card && q.version_key !== card.context_hash))
    return '问题版本指纹不一致';
  if (!hash(card.suggestion_hash) || !text(card.decision) || typeof card.round_stop_preview !== 'boolean' ||
      typeof card.research_problem_solved !== 'boolean' || !Array.isArray(card.unresolved_questions) ||
      !card.unresolved_questions.every(u => u && text(u.action_key) && typeof u.remaining_question === 'string'))
    return '建议或未决状态缺失';
  return '';
}

function Preview({detail,issues}:{detail:LabRunResult;issues:string[]}) {
  const {provenance:p,result,dataset} = detail;
  const [card,setCard] = useState<DecisionCard|null>(null);
  const [status,setStatus] = useState('');
  const requested = useRef(false);
  const pending = useRef<AbortController|null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  async function load() {
    if (pending.current || issues.length) return;
    const controller = new AbortController();
    requested.current = true;
    pending.current = controller;
    setCard(null); setStatus('读取决策卡中');
    try {
      const next = await readLab<DecisionCard>(`projects/${encodeURIComponent(p.project_id)}/runs/${encodeURIComponent(p.approval_id)}/followup/decision-card`,controller.signal);
      if (controller.signal.aborted) return;
      const issue = cardIssue(next,p);
      if (!issue) setCard(next);
      setStatus(issue);
    } catch {
      if (!controller.signal.aborted) setStatus('决策卡不可用');
    } finally {
      pending.current = null;
    }
  }
  const statistics = new Map(rows(result?.statistics).map(r => [r.stock_code,r]));
  const coverage = new Map(rows(result?.coverage).map(r => [r.stock_code,r]));
  const limits = Array.isArray(result?.limitations) ? result.limitations.filter(text) : [];
  if(dataset.method==='registered_table_program_v1')return null;
  return <details className="rl-provenance" data-testid="research-closure-preview"
    onToggle={e => {if (e.currentTarget.open && !requested.current) void load();}}>
    <summary>结项范围只读预览</summary>
    <p>只列当前一次运行，不代表课题全部历史。不是最终报告，也不是结项凭据。</p>
    <p>本页未保存的续谈不会进入清单。其他运行不纳入。</p>
    <h5>运行与证据版本</h5>
    <dl>{Object.entries({'课题':p?.project_id,'批准':p?.approval_id,'执行回执':p?.attempt_id,
      '计划指纹':p?.plan_hash,'来源指纹':p?.source_hash,'快照指纹':p?.snapshot_sha256}).map(([k,v]) =>
      <div className="rl-binding" key={k}><dt>{k}</dt><dd><code>{v || missing}</code></dd></div>)}</dl>
    <ul>{Object.entries(assets).map(([name,use]) => <li key={name}>{use}：{name} · <code>{p?.artifacts?.[name] || missing}</code></li>)}</ul>
    {issues.length ? <p role="status">静态证据不可完整核对：{issues.join('；')}。原报告仍可从原入口查看。</p> : <>
      <h5>本次范围与统计</h5>
      <p>{dataset.start} 至 {dataset.end}；相对此前 20 日均量，不含当日，单位为倍。有效股票日：{value(result.observation_count)}。</p>
      <div style={{overflowX:'auto'}}><table><thead><tr>{['股票','候选日','有效日','样本数 n','Q25（倍）','中位数（倍）','Q75（倍）'].map(s => <th key={s}>{s}</th>)}</tr></thead>
        <tbody>{dataset.symbols.map(s => {const r=statistics.get(s), c=coverage.get(s);
          return <tr key={s}><th scope="row">{s}</th>{[c?.candidate_count,c?.valid_count,r?.n,r?.q25,r?.median,r?.q75].map((v,i) => <td key={i}>{value(v)}</td>)}</tr>;
        })}</tbody></table></div>
      <h5>研究限制</h5>{limits.length ? <ul>{limits.map((l,i) => <li key={i}>{l}</li>)}</ul> : <p>{missing}</p>}
    </>}
    <h5>问题版本与未决状态</h5>
    <button type="button" disabled={!!issues.length || status === '读取决策卡中'} onClick={() => void load()}>刷新决策卡</button>
    {!card ? <p role="status">状态未知{status && '：' + status}。未形成完整清单。</p> : <>
      <p>原题：{card.question_version.original_question}</p><p>当前问题：{card.question_version.question}</p>
      <p>问题版本：<code>{card.question_version.version_key}</code></p>
      <p>建议指纹：<code>{card.suggestion_hash}</code></p>
      <p>本轮可停：{card.round_stop_preview ? '是' : '否'}；{card.research_problem_solved ? '回执标记问题已解决' : '未宣称问题已解决'}。</p>
      {card.unresolved_questions.length ? <ul>{card.unresolved_questions.map(u =>
        <li key={u.action_key}>未决：{u.remaining_question || '详情未记录'}</li>)}</ul> : <p>未登记未决事项</p>}
    </>}
  </details>;
}

export default function ResearchClosurePreview({detail}:{detail:LabRunResult}) {
  if(detail.dataset.method==='registered_table_program_v1')return null;
  const issues = evidenceIssues(detail);
  const p = detail.provenance;
  const key = JSON.stringify([p?.project_id,p?.approval_id,p?.attempt_id,p?.plan_hash,p?.source_hash,
    p?.snapshot_sha256,p?.execution_code_ref,p?.artifacts,issues]);
  return <Preview key={key} detail={detail} issues={issues}/>;
}
