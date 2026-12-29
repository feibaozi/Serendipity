import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, Check, CheckCircle2, ChevronDown, Compass, Flame, LayoutGrid, Layers3, ListChecks, Pause, Play, RefreshCw, Send, ShieldAlert, ShieldCheck, Sparkles, X } from 'lucide-react';
import {
  createMarketDiscoveryAnomalyRun,
  createMarketDiscoveryCandidate,
  createMarketDiscoveryJointCandidate,
  createQdcBoardCandidate,
  fetchMarketDiscoveryAnomalySnapshots,
  fetchMarketDiscoveryCandidate,
  fetchMarketDiscoveryCandidateCollaboration,
  fetchMarketDiscoveryHistoricalComparison,
  fetchMarketDiscoveryHistoricalEvaluation,
  fetchMarketDiscoveryReadiness,
  fetchMarketDiscoveryCandidateValidation,
  fetchMarketDiscoveryCandidates,
  fetchQdcSectorRotation,
  fetchQdcWatermarks,
  fetchSchedulerRun,
  governMarketDiscoveryCandidate,
  sendMarketDiscoveryCandidateChat,
  type MarketDiscoveryAnomalyFactor,
  type MarketDiscoveryCandidate,
  type MarketDiscoveryCandidateCollaboration,
  type MarketDiscoveryHistoricalEvaluation,
  type MarketDiscoveryHistoricalComparison,
  type MarketDiscoveryCandidateMessage,
  type MarketDiscoveryReadiness,
  type MarketDiscoveryAnomalySnapshot,
  type MarketDiscoveryAnomalySnapshotList,
  type PipelineRun,
  type QdcRotationSortKey,
  type QdcSectorRotationData,
} from '../api/client';
import { DomainCreationWorkbench } from './DomainCreationWorkbench';
import { EastmoneySectorWorkbench } from './discovery/EastmoneySectorWorkbench';
import { SectorRotationHeatmap } from './discovery/SectorRotationHeatmap';
import { DataAuditBadge, FluidTabs } from './ui';
import { useMarketDiscoveryBoardState } from '../features/discovery/useMarketDiscoveryBoardState';

const ChipInstRadarStrip = lazy(() => import('./discovery/ChipInstRadarStrip'));
const SectorRotationDynamicsPanel = lazy(() => import('./discovery/SectorRotationDynamicsPanel'));

const FACTOR_LABELS: Record<string, string> = {
  relative_strength: '相对强度',
  breadth: '上涨广度',
  turnover_expansion: '成交扩张',
  persistence: '持续性',
  leader_consistency: '龙头一致性',
  dispersion: '上涨分散度',
};

const CAPITAL_FACTOR_LABELS: Record<string, string> = {
  net_flow_strength: '净流入强度',
  flow_turnover_ratio: '净流入/成交额',
  flow_persistence: '资金连续性',
  flow_breadth: '资金参与广度',
  leader_flow_consistency: '龙头资金一致性',
  price_flow_divergence: '价格-资金关系',
};

const EVALUATION_PROFILE_OPTIONS = [
  { id: 'market_confirmation', label: '市场确认' },
  { id: 'capital_driven', label: '资金驱动' },
  { id: 'industrial_spread', label: '产业扩散' },
  { id: 'conservative', label: '保守确认' },
];

const CHOICE_SECTOR_SOURCE_ID = 'choice/sector' as const;

function localDate(): string {
  const now = new Date();
  const offset = now.getTimezoneOffset() * 60_000;
  return new Date(now.getTime() - offset).toISOString().slice(0, 10);
}

function shiftDate(value: string, days: number): string {
  const parsed = new Date(`${value}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return value;
  parsed.setDate(parsed.getDate() + days);
  const offset = parsed.getTimezoneOffset() * 60_000;
  return new Date(parsed.getTime() - offset).toISOString().slice(0, 10);
}

function textValue(value: unknown, fallback = '-'): string {
  if (value === null || value === undefined || value === '') return fallback;
  return String(value);
}

function numberValue(value: unknown, digits = 2): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-';
  return value.toFixed(digits);
}

function jsonValue(value: unknown): string {
  if (value === null || value === undefined) return '-';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function statusLabel(status: string): string {
  return ({ passed: '完整', partial: '部分', blocked: '阻断', empty: '已核验空集', not_applicable: '不适用', succeeded: '完成', queued: '排队', running: '运行中', failed: '失败' } as Record<string, string>)[status] || status;
}

function statisticalComparisonLabel(status?: string): string {
  return ({ significant_positive: '正向差异', significant_negative: '负向差异', not_significant: '证据不足', insufficient: '样本不足', exploratory: '探索性', reference: '参考性' } as Record<string, string>)[status ?? ''] || '未检验';
}

function pValueValue(value: unknown): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-';
  return value < 0.0001 ? '<0.0001' : numberValue(value, 4);
}

function candidateTypeLabel(candidateType: string): string {
  return ({ candidate_theme: '候选题材', candidate_chain: '候选产业链', candidate_domain: '候选领域' } as Record<string, string>)[candidateType] || candidateType;
}

function factorDetails(snapshot: MarketDiscoveryAnomalySnapshot): MarketDiscoveryAnomalyFactor[] {
  return snapshot.components?.factor_details ?? [];
}

function capitalFactorDetails(snapshot: MarketDiscoveryAnomalySnapshot): MarketDiscoveryAnomalyFactor[] {
  return snapshot.components?.capital_factor_details ?? [];
}

function recordValue(record: Record<string, unknown>, key: string): unknown {
  return record[key];
}

function recordList(record: Record<string, unknown>, key: string): Array<Record<string, unknown>> {
  const value = recordValue(record, key);
  return Array.isArray(value) ? value.filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object')) : [];
}

function attributionValue(snapshot: MarketDiscoveryAnomalySnapshot, key: string): unknown {
  const attribution = snapshot.components?.attribution;
  return attribution && typeof attribution === 'object' ? attribution[key] : undefined;
}

function attributionList(snapshot: MarketDiscoveryAnomalySnapshot, key: string): Array<Record<string, unknown>> {
  const value = attributionValue(snapshot, key);
  return Array.isArray(value) ? value.filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object')) : [];
}

function runProgress(run: PipelineRun | null): { processed: number; total: number; status: string } {
  const progress = (run?.summary?.market_discovery_progress ?? {}) as Record<string, unknown>;
  const processed = Number(progress.processed_count ?? 0);
  const total = Number(progress.total_count ?? 0);
  return {
    processed: Number.isFinite(processed) ? processed : 0,
    total: Number.isFinite(total) ? total : 0,
    status: textValue(progress.status, run?.status ?? 'queued'),
  };
}

function AnomalyRow({ snapshot, rank, selected, onSelect, onToggleSelect }: { snapshot: MarketDiscoveryAnomalySnapshot; rank: number; selected: boolean; onSelect: (snapshot: MarketDiscoveryAnomalySnapshot) => void; onToggleSelect: (snapshotId: string) => void }) {
  const score = snapshot.anomaly_score;
  const scoreClass = score === null || score === undefined ? 'missing' : score >= 70 ? 'hot' : score >= 50 ? 'watch' : 'quiet';
  return (
    <div className={`market-discovery-row-wrap${selected ? ' is-selected' : ''}`}>
      <label className="market-discovery-row-select" title="选择后参与联合候选">
        <input type="checkbox" checked={selected} onChange={() => onToggleSelect(snapshot.snapshot_id)} />
        <span>联合</span>
      </label>
      <button type="button" className="market-discovery-row" aria-expanded={selected} onClick={() => onSelect(snapshot)}>
        <span className="market-discovery-rank">{snapshot.anomaly_score === null || snapshot.anomaly_score === undefined ? '—' : rank}</span>
        <span className="market-discovery-row-main">
          <strong>{textValue(snapshot.sector_name, snapshot.sector_code)}</strong>
          <small>{snapshot.sector_type === 'industry' ? '行业' : '概念'} · {snapshot.sector_code}</small>
        </span>
        <span className="market-discovery-row-scores">
          <b className={`market-discovery-score ${scoreClass}`}>{numberValue(score)}</b>
          <small>资金 {numberValue(snapshot.capital_score)}</small>
        </span>
        <span className={`coverage-status coverage-status-${snapshot.quality_status}`}>{statusLabel(snapshot.quality_status)}</span>
        <ChevronDown size={15} />
      </button>
    </div>
  );
}

function SnapshotDetail({ snapshot, candidate, candidateLoading, candidateMessage, onCreateCandidate, onClose }: { snapshot: MarketDiscoveryAnomalySnapshot; candidate?: MarketDiscoveryCandidate; candidateLoading: boolean; candidateMessage: string | null; onCreateCandidate: () => void; onClose: () => void }) {
  const input = snapshot.components?.input_summary ?? {};
  const capitalInput = snapshot.components?.capital_input_summary ?? {};
  const attributionInput = snapshot.components?.attribution_input_summary ?? {};
  const domainMatches = attributionList(snapshot, 'domain_matches');
  const attributionEvidence = snapshot.components?.attribution_evidence ?? [];
  return (
    <article className="market-discovery-detail">
      <div className="market-discovery-detail-head">
        <div>
          <span className="workspace-zone-kicker">异动证据</span>
          <h3>{textValue(snapshot.sector_name, snapshot.sector_code)}</h3>
          <small>{snapshot.sector_type} · {snapshot.sector_code} · {snapshot.trade_date}</small>
        </div>
        <button type="button" className="quiet-button" onClick={onClose}>收起</button>
      </div>
      <div className="market-discovery-fact-strip">
        <span><b>{numberValue(snapshot.anomaly_score)}</b><small>异动分</small></span>
        <span><b>{numberValue(snapshot.capital_score)}</b><small>资金行为分</small></span>
        <span><b>{numberValue(snapshot.cause_confidence)}</b><small>原因可信度</small></span>
        <span><b>{numberValue(snapshot.components?.used_weight ? Number(snapshot.components.used_weight) * 100 : null, 1)}%</b><small>已用权重</small></span>
        <span><b>{numberValue(snapshot.components?.capital_used_weight ? Number(snapshot.components.capital_used_weight) * 100 : null, 1)}%</b><small>资金已用权重</small></span>
        <span><b>{textValue(input.target_member_count, '0')}</b><small>目标成员</small></span>
        <span><b>{textValue(input.target_stock_daily_observed_count, '0')}</b><small>行情观测</small></span>
      </div>
      <div className="market-discovery-factor-list">
        {factorDetails(snapshot).map((factor) => {
          const value = typeof factor.normalized_value === 'number' ? factor.normalized_value : null;
          return (
            <div className="market-discovery-factor" key={factor.factor}>
              <div className="market-discovery-factor-head">
                <strong>{FACTOR_LABELS[factor.factor] ?? factor.factor}</strong>
                <span>{numberValue(value)} · 权重 {numberValue(factor.weight ? Number(factor.weight) * 100 : null, 1)}%</span>
              </div>
              <div className="market-discovery-factor-track"><i style={{ width: `${Math.max(0, Math.min(100, value ?? 0))}%` }} /></div>
              <small>{factor.status === 'passed' ? '数据可用' : '数据不完整，未补零'} · 贡献 {numberValue(factor.contribution)}</small>
            </div>
          );
        })}
      </div>
      <div className="market-discovery-capital-section">
        <div className="market-discovery-section-head"><strong>主力资金行为</strong><span>{textValue(snapshot.capital_data_mode)} · 观测 {textValue(capitalInput.target_flow_observed_count, '0')} / {textValue(capitalInput.target_member_count, '0')}</span></div>
        <div className="market-discovery-factor-list">
          {capitalFactorDetails(snapshot).map((factor) => {
            const value = typeof factor.normalized_value === 'number' ? factor.normalized_value : null;
            return (
              <div className="market-discovery-factor" key={`capital-${factor.factor}`}>
                <div className="market-discovery-factor-head">
                  <strong>{CAPITAL_FACTOR_LABELS[factor.factor] ?? factor.factor}</strong>
                  <span>{numberValue(value)} · 权重 {numberValue(factor.weight ? Number(factor.weight) * 100 : null, 1)}%</span>
                </div>
                <div className="market-discovery-factor-track capital"><i style={{ width: `${Math.max(0, Math.min(100, value ?? 0))}%` }} /></div>
                <small>{factor.status === 'passed' ? '数据可用' : '数据不完整，未补零'} · 贡献 {numberValue(factor.contribution)}</small>
              </div>
            );
          })}
        </div>
      </div>
      <div className="market-discovery-attribution-section">
        <div className="market-discovery-section-head">
          <strong>原因与产业链映射</strong>
          <div className="market-discovery-section-actions">
            <span>{statusLabel(textValue(snapshot.components?.cause_confidence_status, 'blocked'))} · 证据 {textValue(attributionInput.evidence_count, '0')}</span>
            {candidate ? <span className="market-discovery-candidate-state">{candidateTypeLabel(candidate.candidate_type)}已保存</span> : <button type="button" className="quiet-button compact" disabled={candidateLoading} onClick={onCreateCandidate}>{candidateLoading ? '生成中' : '生成候选草稿'}</button>}
          </div>
        </div>
        {candidate && <div className="market-discovery-candidate-facts"><span><b>{candidateTypeLabel(candidate.candidate_type)}</b><small>{candidate.candidate_name}</small></span><span><b>{numberValue(candidate.candidate_score)}</b><small>候选强度</small></span><span><b>{numberValue(candidate.diffusion_score)}</b><small>扩散潜力</small></span><span><b>{statusLabel(candidate.status)}</b><small>治理状态</small></span></div>}
        {candidateMessage && <div className={`market-discovery-candidate-feedback${candidateMessage.startsWith('候选未创建') ? ' is-blocked' : ''}`}>{candidateMessage}</div>}
        {domainMatches.length > 0 ? (
          <div className="market-discovery-domain-matches">
            {domainMatches.map((domain, index) => {
              const nodes = Array.isArray(domain.nodes) ? domain.nodes.filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object')) : [];
              return (
                <div className="market-discovery-domain-match" key={`${textValue(domain.domain_id, 'domain')}-${index}`}>
                  <strong>{textValue(domain.domain_name, domain.domain_id as string)}</strong>
                  <small>{textValue(domain.match_type, '映射')} · 节点 {nodes.length}</small>
                  {nodes.length > 0 && <span>{nodes.slice(0, 5).map((node) => textValue(node.name, node.node_id as string)).join('、')}</span>}
                </div>
              );
            })}
          </div>
        ) : <p className="market-discovery-muted">当前板块尚未匹配到已加载领域或产业链节点。</p>}
        {attributionEvidence.length > 0 ? (
          <div className="market-discovery-attribution-evidence">
            {attributionEvidence.slice(0, 6).map((item, index) => (
              <div className="market-discovery-evidence-item" key={`${textValue(item.news_id, item.event_id as string) || 'evidence'}-${index}`}>
                <div><strong>{textValue(item.title, '未命名证据')}</strong><span>{textValue(item.evidence_type)} · {textValue(item.event_date)}</span></div>
                <small>{textValue(item.summary, '暂无摘要')}</small>
              </div>
            ))}
          </div>
        ) : <p className="market-discovery-muted">目标交易日暂无已保存新闻或结构化催化证据，原因可信度不打分。</p>}
      </div>
      <details className="market-discovery-evidence">
        <summary>查看计算规则与来源证据</summary>
        <p>价格规则：{snapshot.rule_version} · 资金规则：{textValue(snapshot.components?.capital_rule_version)} · 原因规则：{textValue(snapshot.components?.attribution_rule_version)} · 观察范围：{snapshot.universe_snapshot_id}</p>
        <p>异动分与资金行为分独立计算；资金流模式为 {snapshot.capital_data_mode}，缺失因子不按 0 补入。</p>
        <p>原因可信度：{textValue(snapshot.components?.attribution_calculation?.formula, '目标日证据与既有产业链关系加权')}</p>
        {(snapshot.evidence?.source_refs ?? []).map((source, index) => (
          <div key={`${textValue(source.table, 'source')}-${index}`}><strong>{textValue(source.table, 'source')}</strong><span>{textValue(source.method, '严格存储事实')}</span></div>
        ))}
        {snapshot.missing_items.length > 0 && <p className="quality-error">缺口：{snapshot.missing_items.join('、')}</p>}
        <p>未来数据引用：{snapshot.future_data_used ? '是' : '否'} · 快照 ID：{snapshot.snapshot_id}</p>
      </details>
    </article>
  );
}

type CandidateReviewProps = {
  candidate: MarketDiscoveryCandidate;
  collaboration: MarketDiscoveryCandidateCollaboration | null;
  collaborationLoading: boolean;
  collaborationBusy: boolean;
  collaborationInput: string;
  collaborationMessage: string | null;
  validationLoading: boolean;
  createdDomainId: string | null;
  onCollaborationInput: (value: string) => void;
  onSendCollaboration: () => void;
  onValidateCandidate: () => void;
  onGovernance: (action: 'approve' | 'reject' | 'keep') => void;
  domainCreationActive: boolean;
  onStartDomainCreation: () => void;
  onDomainCreated: (domainId: string) => void;
  onClose: () => void;
};

function CandidateReview({ candidate, collaboration, collaborationLoading, collaborationBusy, collaborationInput, collaborationMessage, validationLoading, createdDomainId, onCollaborationInput, onSendCollaboration, onValidateCandidate, onGovernance, domainCreationActive, onStartDomainCreation, onDomainCreated, onClose }: CandidateReviewProps) {
  const reviewCandidate = collaboration?.candidate ?? candidate;
  const candidateData = reviewCandidate.candidate ?? {};
  const sourceSectors = recordList(candidateData, 'source_sectors');
  const singleSource = recordValue(candidateData, 'source_sector');
  const sourceSectorRows = sourceSectors.length > 0 ? sourceSectors : singleSource && typeof singleSource === 'object' ? [singleSource as Record<string, unknown>] : [];
  const domainMatches = recordList(candidateData, 'domain_matches');
  const diffusionView = recordValue(candidateData, 'diffusion_view');
  const diffusionLayers = diffusionView && typeof diffusionView === 'object' ? recordList(diffusionView as Record<string, unknown>, 'layers') : [];
  const stockCodes = Array.isArray(recordValue(candidateData, 'related_stock_codes')) ? recordValue(candidateData, 'related_stock_codes') as unknown[] : [];
  const unknowns = Array.isArray(recordValue(candidateData, 'unknowns')) ? recordValue(candidateData, 'unknowns') as unknown[] : [];
  const formalReadinessValue = recordValue(candidateData, 'formal_readiness');
  const formalReadiness = formalReadinessValue && typeof formalReadinessValue === 'object' ? formalReadinessValue as Record<string, unknown> : null;
  const formalReadinessMetrics = formalReadiness?.metrics && typeof formalReadiness.metrics === 'object' ? formalReadiness.metrics as Record<string, unknown> : {};
  const formalReadinessPassed = formalReadiness?.passed === true;
  const formalReadinessIssues = formalReadiness ? recordList(formalReadiness, 'issues') : [];
  const isEditable = reviewCandidate.status === 'draft' || reviewCandidate.status === 'in_review';
  const governanceEnabled = isEditable;
  const validation = collaboration?.validation;
  const suggestedDomainId = `reverse_${reviewCandidate.candidate_id.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '')}`.slice(0, 64);
  const creationSourceFacts = {
    candidate_id: reviewCandidate.candidate_id,
    candidate_name: reviewCandidate.candidate_name,
    trigger_date: reviewCandidate.trigger_date,
    source_snapshot_ids: reviewCandidate.source_snapshot_ids,
    candidate_score: reviewCandidate.candidate_score,
    diffusion_score: reviewCandidate.diffusion_score,
  };
  const roleLabel = (message: MarketDiscoveryCandidateMessage) => message.role === 'user' ? '你' : 'LLM 协同助手';
  return (
    <article className="market-discovery-candidate-review">
      <div className="market-discovery-detail-head">
        <div>
          <span className="workspace-zone-kicker">{recordValue(candidateData, 'candidate_mode') === 'joint' ? '联合候选草稿' : '候选草稿'}</span>
          <h3>{reviewCandidate.candidate_name}</h3>
          <small>{reviewCandidate.trigger_date} · {candidateTypeLabel(reviewCandidate.candidate_type)} · 来源 {reviewCandidate.source_snapshot_ids.length} 条</small>
        </div>
        <button type="button" className="quiet-button" onClick={onClose}>收起</button>
      </div>
      <div className="market-discovery-candidate-facts">
        <span><b>{numberValue(reviewCandidate.candidate_score)}</b><small>候选强度</small></span>
        <span><b>{numberValue(reviewCandidate.diffusion_score)}</b><small>扩散潜力</small></span>
        <span><b>{statusLabel(reviewCandidate.status)}</b><small>治理状态</small></span>
        <span><b>{stockCodes.length || '0'}</b><small>关联股票</small></span>
      </div>
      <div className="market-discovery-review-grid">
        <section>
          <div className="market-discovery-section-head"><strong>来源异动板块</strong><span>{sourceSectorRows.length} 条</span></div>
          <div className="market-discovery-review-list">
            {sourceSectorRows.map((sector, index) => <div className="market-discovery-review-item" key={`${textValue(sector.snapshot_id, 'source')}-${index}`}><strong>{textValue(sector.sector_name, sector.sector_code as string)}</strong><span>异动 {numberValue(typeof sector.anomaly_score === 'number' ? sector.anomaly_score : null)} · 资金 {numberValue(typeof sector.capital_score === 'number' ? sector.capital_score : null)}</span></div>)}
          </div>
        </section>
        <section>
          <div className="market-discovery-section-head"><strong>已有领域 / 节点</strong><span>{domainMatches.length} 个领域</span></div>
          <div className="market-discovery-review-list">
            {domainMatches.length > 0 ? domainMatches.map((domain, index) => <div className="market-discovery-review-item" key={`${textValue(domain.domain_id, 'domain')}-${index}`}><strong>{textValue(domain.domain_name, domain.domain_id as string)}</strong><span>节点 {recordList(domain, 'nodes').map((node) => textValue(node.name, node.node_id as string)).join('、') || '暂无'}</span></div>) : <p className="market-discovery-muted">暂无可靠的已有领域映射。</p>}
          </div>
        </section>
      </div>
      <details className="market-discovery-diffusion" open>
        <summary><Layers3 size={15} />查看扩散关系</summary>
        <div className="market-discovery-diffusion-layers">
          {diffusionLayers.map((layer, index) => {
            const items = recordList(layer, 'items');
            return <div className="market-discovery-diffusion-layer" key={`${textValue(layer.layer, 'layer')}-${index}`}><strong>{textValue(layer.layer, '未命名层级')}</strong><span>{items.length} 项</span><small>{items.slice(0, 5).map((item) => textValue(item.name, item.sector_name as string || item.stock_code as string || item.domain_name as string)).join('、') || '暂无'}</small></div>;
          })}
        </div>
      </details>
      <div className="market-discovery-review-meta"><span>关联 A 股：{stockCodes.slice(0, 12).map(String).join('、') || '暂无'}</span><span>未知项：{unknowns.slice(0, 6).map(String).join('、') || '暂无'}</span></div>
      <section className="market-discovery-candidate-validation">
        <div className="market-discovery-section-head"><div><strong>正式配置准备度</strong><small>候选生成时已按正式领域规则预检，正式预览仍会再次校验</small></div><span className={`market-discovery-validation-status is-${formalReadinessPassed ? 'passed' : 'blocked'}`}>{formalReadinessPassed ? '已具备' : '待补齐'}</span></div>
        {formalReadinessIssues.length > 0 ? <div className="market-discovery-validation-errors">{formalReadinessIssues.slice(0, 8).map((issue, index) => <div key={`${textValue(issue.code, 'issue')}-${index}`}><strong>{textValue(issue.code, '待补项')}</strong><span>{textValue(issue.message)}{issue.detail ? ` · ${textValue(issue.detail)}` : ''}</span></div>)}</div> : <p className="market-discovery-muted">候选结构和正式配置门槛均已通过，可以进入治理。</p>}
        {formalReadiness && <div className="market-discovery-validation-meta"><span>节点 {textValue(formalReadinessMetrics.node_count, '0')}</span><span>细分环节 {textValue(formalReadinessMetrics.detail_node_count, '0')}</span><span>A 股代码 {textValue(formalReadinessMetrics.ticker_count, '0')}</span><span>映射覆盖 {textValue(formalReadinessMetrics.mapping_coverage_pct, '0')}%</span><span>供给覆盖 {textValue(formalReadinessMetrics.supply_coverage_pct, '0')}%</span></div>}
      </section>
      <section className="market-discovery-candidate-validation">
        <div className="market-discovery-section-head">
          <div><strong>结构校验与来源对照</strong><small>受保护字段不可由 LLM 修改</small></div>
          <div className="market-discovery-validation-actions"><span className={`market-discovery-validation-status is-${validation?.status ?? 'pending'}`}>{validation?.status === 'passed' ? '通过' : validation?.status === 'blocked' ? '阻断' : '待校验'}</span><button type="button" className="quiet-button compact" disabled={validationLoading} onClick={onValidateCandidate}>{validationLoading ? '校验中' : '重新校验'}</button></div>
        </div>
        {validation?.errors.length ? <div className="market-discovery-validation-errors">{validation.errors.map((item) => <div key={`${item.field}-${item.code}`}><strong>{item.field}</strong><span>{item.message}</span></div>)}</div> : validation ? <p className="market-discovery-muted">当前版本通过结构校验，来源快照 {validation.source_snapshot_count} 条，未声明使用未来数据。</p> : <p className="market-discovery-muted">正在读取校验结果...</p>}
        {validation && <div className="market-discovery-validation-meta"><span>规则 {validation.rule_version}</span><span>不可变字段 {validation.immutable_fields_preserved ? '保持' : '发生变化'}</span><span>来源证据 {validation.source_evidence?.source_refs_count ?? 0} / {validation.source_evidence?.attribution_evidence_count ?? 0}</span><span>写入 {validation.writes_performed ? '是' : '否'}</span></div>}
      </section>
      {reviewCandidate.status === 'approved' && (
        <section className="market-discovery-domain-creation-entry">
          <div className="market-discovery-section-head">
            <div><strong>在当前异动雷达中创建领域</strong><small>通过候选后，在本页完成研究偏好、产业链生成、校验和保存，不跳转到其他模块。</small></div>
            <button type="button" className="primary-button compact" onClick={onStartDomainCreation} disabled={domainCreationActive || Boolean(createdDomainId)}><Sparkles size={14} />{domainCreationActive ? '配置已展开' : createdDomainId ? '领域已创建' : '开始领域配置'}</button>
          </div>
          {!domainCreationActive && !createdDomainId && <p className="market-discovery-muted">建议领域 ID：<code>{suggestedDomainId}</code> · 来源快照 {reviewCandidate.source_snapshot_ids.length} 条。</p>}
        </section>
      )}
      {domainCreationActive && (
        <section className="market-discovery-domain-creation">
          <DomainCreationWorkbench
            key={reviewCandidate.candidate_id}
            selectedDomain=""
            mode="reverse_discovery"
            initialDomainId={suggestedDomainId}
            sourceCandidateId={reviewCandidate.candidate_id}
            sourceFacts={creationSourceFacts}
            onSaved={onDomainCreated}
          />
          {createdDomainId && <div className="market-discovery-formalize-success"><CheckCircle2 size={15} /><span>正式领域 <code>{createdDomainId}</code> 已创建；数据初始化为待办，请在领域初始化进度区单独启动。</span></div>}
        </section>
      )}
      <section className="market-discovery-collaboration">
        <div className="market-discovery-section-head">
          <div><strong>协同修订</strong><small>多轮对话只修改候选结构，保留来源、评分和证据</small></div>
          <span>版本 {reviewCandidate.candidate_version} · {collaboration?.revisions.filter((revision) => revision.revision_no > 0).length ?? 0} 次修订</span>
        </div>
        {collaborationLoading ? <p className="market-discovery-muted">正在读取协同记录...</p> : collaboration?.messages.length ? (
          <div className="market-discovery-collaboration-messages">
            {collaboration.messages.map((message) => <div className={`market-discovery-collaboration-message ${message.role === 'user' ? 'is-user' : 'is-assistant'}`} key={message.message_id}><div><strong>{roleLabel(message)}</strong><small>第 {message.turn_no} 条</small></div><p>{message.content}</p></div>)}
          </div>
        ) : <p className="market-discovery-muted">还没有协同记录，可以先告诉 LLM 你希望如何整理候选结构。</p>}
        {collaborationMessage && <p className="market-discovery-collaboration-feedback">{collaborationMessage}</p>}
        <textarea value={collaborationInput} maxLength={2000} disabled={!isEditable || collaborationBusy} onChange={(event) => onCollaborationInput(event.target.value)} placeholder="例如：保留现有证据，把产业链假设拆成待核验项。" />
        <div className="market-discovery-collaboration-actions">
          <span>{collaboration?.candidate.validation?.status === 'passed' ? '结构校验通过' : '每次修订都要重新通过结构校验'}</span>
          <button type="button" className="quiet-button compact" disabled={!isEditable || collaborationBusy || !collaborationInput.trim()} onClick={onSendCollaboration}><Send size={14} />{collaborationBusy ? '处理中' : '发送修订意见'}</button>
        </div>
        <div className="market-discovery-governance-actions">
          <span>通过后仅进入下一阶段，不会直接创建正式领域</span>
          <div>
            <button type="button" className="quiet-button compact" disabled={!governanceEnabled || collaborationBusy} onClick={() => onGovernance('keep')}><Pause size={14} />保留待审</button>
            <button type="button" className="quiet-button compact danger" disabled={!governanceEnabled || collaborationBusy} onClick={() => onGovernance('reject')}><X size={14} />驳回</button>
            <button type="button" className="primary-button compact" disabled={!governanceEnabled || collaborationBusy || validation?.status === 'blocked'} onClick={() => onGovernance('approve')}><Check size={14} />通过候选</button>
          </div>
        </div>
        {(collaboration?.revisions.length ?? 0) > 0 && <details className="market-discovery-revisions"><summary>查看修订版本与字段差异</summary>{collaboration!.revisions.filter((revision) => revision.revision_no > 0).map((revision) => <div className="market-discovery-revision" key={revision.revision_id}><strong>版本 {revision.revision_no + 1}</strong><span>{revision.source} · {revision.created_at}</span><small>{jsonValue(revision.candidate)}</small></div>)}{collaboration?.revision_diffs.map((diff) => <div className="market-discovery-revision-diff" key={`diff-${diff.revision_id}`}><strong>v{diff.revision_no + 1} 对比 v{(diff.compared_to_revision_no ?? 0) + 1}</strong><span>{diff.changed_fields.length ? `变化字段：${diff.changed_fields.map((item) => textValue(item.field)).join('、')}` : '没有可见结构变化'} · 受保护字段 {diff.protected_fields_changed.length ? '异常变化' : '未变化'}</span>{diff.changed_fields.slice(0, 8).map((item) => <small key={String(item.field)}>{String(item.field)}：{jsonValue(item.before)} → {jsonValue(item.after)}</small>)}</div>)}</details>}
      </section>
    </article>
  );
}

type MarketDiscoverySection = 'radar' | 'candidates';

export function MarketDiscoveryPanel({
  section = 'radar',
  onPickStock,
}: {
  section?: MarketDiscoverySection;
  onPickStock?: (code: string) => void;
}) {
  const [tradeDate, setTradeDate] = useState('');
  const [sectorType, setSectorType] = useState<'all' | 'industry' | 'concept'>('all');

  useEffect(() => {
    let active = true;
    fetchQdcWatermarks()
      .then((res) => {
        if (!active) return;
        const maxBoardDay =
          res.data?.domains?.board_industry?.source_max_day ||
          res.data?.latest_trade_day ||
          localDate();
        setTradeDate((current) => current || maxBoardDay);
      })
      .catch(() => {
        if (active) setTradeDate((current) => current || localDate());
      });
    return () => {
      active = false;
    };
  }, []);
  const [profileId, setProfileId] = useState('market_confirmation');
  const [sectorLimit, setSectorLimit] = useState(5000);
  const [snapshotList, setSnapshotList] = useState<MarketDiscoveryAnomalySnapshotList | null>(null);
  const [selectedSnapshot, setSelectedSnapshot] = useState<MarketDiscoveryAnomalySnapshot | null>(null);
  const [run, setRun] = useState<PipelineRun | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [candidates, setCandidates] = useState<Record<string, MarketDiscoveryCandidate>>({});
  const [candidateList, setCandidateList] = useState<MarketDiscoveryCandidate[]>([]);
  const [selectedCandidate, setSelectedCandidate] = useState<MarketDiscoveryCandidate | null>(null);
  const [selectedSnapshotIds, setSelectedSnapshotIds] = useState<string[]>([]);
  const [candidateLoading, setCandidateLoading] = useState(false);
  const [candidateMessage, setCandidateMessage] = useState<string | null>(null);
  const [showAllCandidates, setShowAllCandidates] = useState(false);
  const [jointCandidateLoading, setJointCandidateLoading] = useState(false);
  const [jointCandidateMessage, setJointCandidateMessage] = useState<string | null>(null);
  const [candidateCollaboration, setCandidateCollaboration] = useState<MarketDiscoveryCandidateCollaboration | null>(null);
  const [candidateCollaborationLoading, setCandidateCollaborationLoading] = useState(false);
  const [candidateCollaborationBusy, setCandidateCollaborationBusy] = useState(false);
  const [candidateCollaborationInput, setCandidateCollaborationInput] = useState('');
  const [candidateCollaborationMessage, setCandidateCollaborationMessage] = useState<string | null>(null);
  const [candidateValidationLoading, setCandidateValidationLoading] = useState(false);
  const [createdDomainId, setCreatedDomainId] = useState<string | null>(null);
  const [domainCreationCandidateId, setDomainCreationCandidateId] = useState<string | null>(null);
  const [evaluationStartDate, setEvaluationStartDate] = useState(() => shiftDate(localDate(), -30));
  const [evaluationEndDate, setEvaluationEndDate] = useState(localDate);
  const [evaluationMinSignalScore, setEvaluationMinSignalScore] = useState(55);
  const [historicalEvaluation, setHistoricalEvaluation] = useState<MarketDiscoveryHistoricalEvaluation | null>(null);
  const [historicalEvaluationLoading, setHistoricalEvaluationLoading] = useState(false);
  const [historicalEvaluationMessage, setHistoricalEvaluationMessage] = useState<string | null>(null);
  const [comparisonThresholds, setComparisonThresholds] = useState('45,55,65');
  const [comparisonProfiles, setComparisonProfiles] = useState(EVALUATION_PROFILE_OPTIONS.map((item) => item.id));
  const [historicalComparison, setHistoricalComparison] = useState<MarketDiscoveryHistoricalComparison | null>(null);
  const [historicalComparisonLoading, setHistoricalComparisonLoading] = useState(false);
  const [historicalComparisonMessage, setHistoricalComparisonMessage] = useState<string | null>(null);
  const [readiness, setReadiness] = useState<MarketDiscoveryReadiness | null>(null);
  const [readinessLoading, setReadinessLoading] = useState(false);
  const [readinessMessage, setReadinessMessage] = useState<string | null>(null);
  const [radarTab, setRadarTab] = useState<'treemap' | 'rotation' | 'dynamics' | 'chip_radar'>(() => {
    if (typeof window !== 'undefined') {
      const p = new URLSearchParams(window.location.search).get('radar_tab');
      if (p === 'dynamics' || p === 'rotation' || p === 'treemap' || p === 'chip_radar') return p;
    }
    return 'treemap';
  });
  const [rotationData, setRotationData] = useState<QdcSectorRotationData | null>(null);
  const [rotationLoading, setRotationLoading] = useState(false);
  const [rotationError, setRotationError] = useState<string | null>(null);
  const [rotationSortBy, setRotationSortBy] = useState<QdcRotationSortKey>('ret_1d');
  const [selectedQdcBoardCodes, setSelectedQdcBoardCodes] = useState<string[]>([]);
  const [qdcCandidateCreating, setQdcCandidateCreating] = useState(false);
  const [qdcCandidateFeedback, setQdcCandidateFeedback] = useState<{ text: string; candidateId?: string; isError?: boolean } | null>(null);
  const [focusedBoardCode, setFocusedBoardCode] = useState<string>('');
  const [choiceDiagLoaded, setChoiceDiagLoaded] = useState(false);
  const {
    publishedBoardReadiness,
    setPublishedBoardReadiness,
    publishedBoardMessage,
    setPublishedBoardMessage,
    boardSearch,
    setBoardSearch,
    boardDisplayLimit,
    setBoardDisplayLimit,
    boardMemberDetails,
    boardMemberLoading,
    loadBoardMemberDetails,
  } = useMarketDiscoveryBoardState({
    tradeDate,
    sectorType,
    onErrorMessage: setReadinessMessage,
  });
  const scopeRequest = useRef(0);
  const choiceScope = readiness?.trade_date === tradeDate
    && readiness?.sector_scope.sector_type === sectorType
    && readiness?.sector_scope.sector_source_id === CHOICE_SECTOR_SOURCE_ID;
  const canScan = choiceScope && readiness?.can_compute_base_anomaly;

  const loadQdcPrimaryData = useCallback(() => {
    if (!tradeDate) return;
    setPublishedBoardMessage(null);
    setRotationLoading(true);
    setRotationError(null);
    const request = ++scopeRequest.current;
    Promise.allSettled([
      fetchMarketDiscoveryReadiness({ tradeDate, sectorType, sectorSourceId: 'eastmoney' }),
      fetchQdcSectorRotation({ tradeDate, sectorType, limit: 120, sortBy: rotationSortBy }),
    ])
      .then(([publishedResult, rotationResult]) => {
        if (request !== scopeRequest.current) return;
        if (publishedResult.status === 'fulfilled' && publishedResult.value.ok && publishedResult.value.data) {
          setPublishedBoardReadiness(publishedResult.value.data);
          setPublishedBoardMessage(null);
        } else {
          setPublishedBoardReadiness(null);
          setPublishedBoardMessage(
            publishedResult.status === 'rejected'
              ? 'QDC 已发布板块读取失败'
              : publishedResult.value.error || 'QDC 已发布板块读取失败',
          );
        }
        if (rotationResult.status === 'fulfilled' && rotationResult.value.ok && rotationResult.value.data) {
          setRotationData(rotationResult.value.data);
          setRotationError(null);
        } else {
          setRotationData(null);
          setRotationError(
            rotationResult.status === 'rejected'
              ? 'QDC 板块轮动矩阵读取失败'
              : rotationResult.value.error || 'QDC 板块轮动矩阵读取失败',
          );
        }
      })
      .finally(() => {
        if (request !== scopeRequest.current) return;
        setRotationLoading(false);
      });
  }, [rotationSortBy, sectorType, setPublishedBoardMessage, setPublishedBoardReadiness, tradeDate]);

  const loadChoiceSnapshots = useCallback(() => {
    if (!tradeDate) return;
    setLoading(true);
    setError(null);
    setReadinessLoading(true);
    setReadinessMessage(null);
    setSnapshotList(null);
    setSelectedSnapshot(null);
    setChoiceDiagLoaded(true);
    fetchMarketDiscoveryReadiness({ tradeDate, sectorType, sectorSourceId: CHOICE_SECTOR_SOURCE_ID })
      .then(async (scope) => {
        if (!scope.ok || !scope.data) throw new Error(scope.error || '读取 Choice 就绪检查失败');
        setReadiness(scope.data);
        if (scope.data.sector_scope.sector_source_id !== CHOICE_SECTOR_SOURCE_ID) {
          setRun(null);
          setHistoricalEvaluation(null);
          setHistoricalComparison(null);
          setSelectedSnapshotIds([]);
          return;
        }
        const result = await fetchMarketDiscoveryAnomalySnapshots({
          tradeDate,
          sectorType,
          profileId,
          limit: sectorLimit,
          sectorSourceId: CHOICE_SECTOR_SOURCE_ID,
        });
        if (!result.ok || !result.data) throw new Error(result.error || '读取异动快照失败');
        setSnapshotList(result.data);
        setSelectedSnapshot((current) =>
          current ? result.data!.snapshots.find((item) => item.snapshot_id === current.snapshot_id) ?? null : null,
        );
      })
      .catch((err: Error) => {
        setReadiness(null);
        setReadinessMessage(err.message);
        setError(err.message);
      })
      .finally(() => {
        setLoading(false);
        setReadinessLoading(false);
      });
  }, [profileId, sectorLimit, sectorType, tradeDate]);

  const loadSnapshots = loadChoiceSnapshots;

  useEffect(() => {
    if (section === 'radar') loadQdcPrimaryData();
  }, [loadQdcPrimaryData, section]);

  function toggleQdcBoardSelection(boardCode: string) {
    setSelectedQdcBoardCodes((current) => {
      if (current.includes(boardCode)) return current.filter((c) => c !== boardCode);
      if (current.length >= 3) return current;
      return [...current, boardCode];
    });
    setQdcCandidateFeedback(null);
  }

  function createCandidateFromQdcSelection(overrideCodes?: string[]) {
    const codes = (overrideCodes && overrideCodes.length > 0 ? overrideCodes : selectedQdcBoardCodes).slice(0, 3);
    if (!tradeDate || codes.length === 0) return;
    setQdcCandidateCreating(true);
    setQdcCandidateFeedback(null);
    createQdcBoardCandidate({ tradeDate, boardCodes: codes })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '生成 QDC 东财反向发现候选失败');
        setQdcCandidateFeedback({
          text: `已生成候选草稿「${result.data.candidate_name}」（${codes.join(' + ')}），已入库可前往「候选协同」审阅。`,
          candidateId: result.data.candidate_id,
          isError: false,
        });
        setSelectedQdcBoardCodes([]);
        loadCandidates();
      })
      .catch((err: Error) => {
        setQdcCandidateFeedback({
          text: `生成失败：${err.message}`,
          isError: true,
        });
      })
      .finally(() => setQdcCandidateCreating(false));
  }

  const loadCandidates = useCallback(() => {
    if (!tradeDate) return;
    fetchMarketDiscoveryCandidates({ triggerDate: showAllCandidates ? undefined : tradeDate, limit: 500 })
      .then((result) => {
        if (!result.ok || !result.data) return;
        setCandidateList(result.data.candidates);
        setCandidates(Object.fromEntries(result.data.candidates.filter((candidate) => candidate.source_snapshot_ids.length === 1).map((candidate) => [candidate.source_snapshot_id, candidate])));
      })
      .catch(() => undefined);
  }, [showAllCandidates, tradeDate]);

  useEffect(() => { loadCandidates(); }, [loadCandidates]);

  useEffect(() => {
    setSelectedSnapshotIds([]);
    setSelectedCandidate(null);
    setJointCandidateMessage(null);
    setHistoricalEvaluation(null);
    setHistoricalEvaluationMessage(null);
    setHistoricalComparison(null);
    setHistoricalComparisonMessage(null);
    setReadiness(null);
    setReadinessMessage(null);
    setPublishedBoardReadiness(null);
    setPublishedBoardMessage(null);
  }, [tradeDate, sectorType, profileId]);

  useEffect(() => {
    if (!run || !['queued', 'running'].includes(run.status)) return undefined;
    const timer = window.setInterval(() => {
      fetchSchedulerRun(run.run_id)
        .then((result) => {
          if (!result.ok || !result.data) throw new Error(result.error || '读取异动任务失败');
          setRun(result.data);
          if (!['queued', 'running'].includes(result.data.status)) {
            loadSnapshots();
            loadCandidates();
          }
        })
        .catch((err: Error) => setError(err.message));
    }, 1500);
    return () => window.clearInterval(timer);
  }, [loadCandidates, loadSnapshots, run]);

  const counts = useMemo(() => {
    const rows = snapshotList?.snapshots ?? [];
    return rows.reduce((result, item) => {
      result[item.quality_status] = (result[item.quality_status] ?? 0) + 1;
      return result;
    }, {} as Record<string, number>);
  }, [snapshotList]);
  const progress = runProgress(run);
  const progressPct = progress.total > 0 ? Math.round((progress.processed / progress.total) * 100) : run?.status === 'succeeded' ? 100 : 0;

  function checkCurrentInput() {
    loadSnapshots();
  }

  function startRun() {
    if (!tradeDate || !canScan) return;
    setLoading(true);
    setError(null);
    setSelectedSnapshot(null);
    setSelectedSnapshotIds([]);
    createMarketDiscoveryAnomalyRun({ tradeDate, sectorType, profileId, sectorLimit, sectorSourceId: CHOICE_SECTOR_SOURCE_ID })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '创建异动扫描任务失败');
        setRun(result.data);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }

  function createCandidate() {
    if (!selectedSnapshot) return;
    setCandidateLoading(true);
    setCandidateMessage(null);
    createMarketDiscoveryCandidate(selectedSnapshot.snapshot_id)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '生成候选草稿失败');
        const candidateId = typeof result.data.candidate_id === 'string' ? result.data.candidate_id : '';
          if (result.data.status === 'blocked') {
          const validation = result.data.validation;
          const reasons = validation && typeof validation === 'object' && Array.isArray((validation as Record<string, unknown>).blocking_reasons) ? ((validation as Record<string, unknown>).blocking_reasons as unknown[]).join('、') : '当前快照未达到候选门槛';
          const missingItems = validation && typeof validation === 'object' && Array.isArray((validation as Record<string, unknown>).missing_items) ? ((validation as Record<string, unknown>).missing_items as unknown[]).join('、') : '';
          setCandidateMessage(`候选未创建：${reasons}${missingItems ? ` · 待补证据：${missingItems}` : ''}。该结果已保留为异动观察，不会写入候选列表。`);
          return;
        }
        if (!candidateId) throw new Error('候选接口未返回候选 ID');
        return fetchMarketDiscoveryCandidate(candidateId).then((detail) => {
          if (!detail.ok || !detail.data) throw new Error(detail.error || '读取候选草稿失败');
          setCandidates((current) => ({ ...current, [detail.data!.source_snapshot_id]: detail.data! }));
          setCandidateMessage('候选草稿已保存，尚未进入正式领域或题材。');
          loadCandidates();
        });
      })
      .catch((err: Error) => setCandidateMessage(err.message))
      .finally(() => setCandidateLoading(false));
  }

  function toggleSnapshotSelection(snapshotId: string) {
    setSelectedSnapshotIds((current) => current.includes(snapshotId) ? current.filter((item) => item !== snapshotId) : [...current, snapshotId]);
    setJointCandidateMessage(null);
  }

  function createJointCandidate() {
    if (selectedSnapshotIds.length < 2) return;
    setJointCandidateLoading(true);
    setJointCandidateMessage(null);
    createMarketDiscoveryJointCandidate(selectedSnapshotIds)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '联合候选接口失败');
        if (result.data.status === 'blocked') {
          setJointCandidateMessage(`联合候选未创建：${result.data.blocking_reasons?.join('、') || '来源快照未达到联合门槛'}`);
          return;
        }
        setJointCandidateMessage('联合候选已保存，可在下方审阅扩散关系。');
        openCandidate(result.data);
        loadCandidates();
      })
      .catch((err: Error) => setJointCandidateMessage(err.message))
      .finally(() => setJointCandidateLoading(false));
  }

  function openCandidate(candidate: MarketDiscoveryCandidate) {
    setSelectedCandidate(candidate);
    setDomainCreationCandidateId(null);
    setCandidateCollaboration(null);
    setCandidateCollaborationMessage(null);
    setCandidateCollaborationInput('');
    setCreatedDomainId(null);
    setCandidateCollaborationLoading(true);
    fetchMarketDiscoveryCandidateCollaboration(candidate.candidate_id)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取候选协同记录失败');
        setCandidateCollaboration(result.data);
        setSelectedCandidate(result.data.candidate);
      })
      .catch((err: Error) => setCandidateCollaborationMessage(err.message))
      .finally(() => setCandidateCollaborationLoading(false));
  }

  function startDomainCreation() {
    if (!selectedCandidate || selectedCandidate.status !== 'approved') return;
    setDomainCreationCandidateId(selectedCandidate.candidate_id);
  }

  function handleDomainCreated(domainId: string) {
    setCreatedDomainId(domainId);
    loadCandidates();
  }

  function validateSelectedCandidate() {
    if (!selectedCandidate) return;
    setCandidateValidationLoading(true);
    setCandidateCollaborationMessage(null);
    fetchMarketDiscoveryCandidateValidation(selectedCandidate.candidate_id)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '候选结构校验失败');
        setCandidateCollaboration((current) => current ? { ...current, validation: result.data!, revision_diffs: result.data!.revision_diffs } : current);
        setCandidateCollaborationMessage(result.data.status === 'passed' ? '当前候选结构校验通过。' : '当前候选仍有结构问题，请查看校验明细。');
      })
      .catch((err: Error) => setCandidateCollaborationMessage(err.message))
      .finally(() => setCandidateValidationLoading(false));
  }

  function sendCollaboration() {
    if (!selectedCandidate || !candidateCollaborationInput.trim()) return;
    setCandidateCollaborationBusy(true);
    setCandidateCollaborationMessage('正在请求 LLM 协同并校验修订，完成后会自动刷新候选状态。');
    sendMarketDiscoveryCandidateChat(selectedCandidate.candidate_id, candidateCollaborationInput.trim())
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '发送协同意见失败');
        if (result.data.status !== 'success') {
          setCandidateCollaborationMessage(result.data.message || '本次修订未保存，请检查返回内容。');
          return;
        }
        setCandidateCollaborationInput('');
        setCandidateCollaborationMessage('修订已通过结构校验并保存为新版本。');
        openCandidate(selectedCandidate);
        loadCandidates();
      })
      .catch((err: Error) => setCandidateCollaborationMessage(err.message))
      .finally(() => setCandidateCollaborationBusy(false));
  }

  function governSelectedCandidate(action: 'approve' | 'reject' | 'keep') {
    if (!selectedCandidate) return;
    const reason = action === 'reject' ? window.prompt('请输入驳回原因')?.trim() || '' : '';
    if (action === 'reject' && !reason) return;
    setCandidateCollaborationBusy(true);
    setCandidateCollaborationMessage(null);
    governMarketDiscoveryCandidate(selectedCandidate.candidate_id, action, reason)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '候选治理失败');
        if (result.data.status !== 'success') {
          setCandidateCollaborationMessage(result.data.message || '候选治理未完成。');
          return;
        }
        setCandidateCollaborationMessage(`候选已${action === 'approve' ? '通过' : action === 'reject' ? '驳回' : '保留待审'}。`);
        openCandidate(selectedCandidate);
        loadCandidates();
      })
      .catch((err: Error) => setCandidateCollaborationMessage(err.message))
      .finally(() => setCandidateCollaborationBusy(false));
  }

  function runHistoricalEvaluation() {
    if (!choiceScope || !evaluationStartDate || !evaluationEndDate) return;
    setHistoricalEvaluationLoading(true);
    setHistoricalEvaluationMessage(null);
    fetchMarketDiscoveryHistoricalEvaluation({
      startDate: evaluationStartDate,
      endDate: evaluationEndDate,
      sectorType,
      profileId,
      minSignalScore: evaluationMinSignalScore,
      limit: 500,
      sectorSourceId: CHOICE_SECTOR_SOURCE_ID,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '历史反向发现评价失败');
        setHistoricalEvaluation(result.data);
        setHistoricalEvaluationMessage(result.data.status === 'passed' ? '历史评价已完成，三个期限均已完整结算。' : '历史评价已完成，但仍有部分期限或成员数据不足。');
      })
      .catch((err: Error) => setHistoricalEvaluationMessage(err.message))
      .finally(() => setHistoricalEvaluationLoading(false));
  }

  function runHistoricalComparison() {
    if (!choiceScope) return;
    if (!evaluationStartDate || !evaluationEndDate || !comparisonProfiles.length) return;
    const thresholds = comparisonThresholds
      .split(',')
      .map((item) => Number(item.trim()))
      .filter((item) => Number.isFinite(item) && item >= 0 && item <= 100);
    if (!thresholds.length) {
      setHistoricalComparisonMessage('请输入 0-100 的最低信号分，多个值用逗号分隔。');
      return;
    }
    setHistoricalComparisonLoading(true);
    setHistoricalComparisonMessage(null);
    fetchMarketDiscoveryHistoricalComparison({
      startDate: evaluationStartDate,
      endDate: evaluationEndDate,
      sectorType,
      profiles: comparisonProfiles,
      thresholds,
      limit: 500,
      sectorSourceId: CHOICE_SECTOR_SOURCE_ID,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '历史参数对比失败');
        setHistoricalComparison(result.data);
        setHistoricalComparisonMessage(result.data.status === 'passed' ? '参数对比已完成，至少有一组组合获得完整结算。' : '参数对比已完成，但当前数据仍有部分结算缺口。');
      })
      .catch((err: Error) => setHistoricalComparisonMessage(err.message))
      .finally(() => setHistoricalComparisonLoading(false));
  }

  return (
    <section className="market-discovery-panel">
      <div className="market-discovery-hero">
        <div>
          <span className="workspace-zone-kicker">R4.0 P3 · 反向发现</span>
          <h2>{section === 'radar' ? '市场异动雷达' : '候选协同工作台'}</h2>
          <p>{section === 'radar' ? '按交易日扫描全市场行业与概念板块，先识别事实上的异动，再进入候选治理；本阶段不自动创建题材或研究项目。' : '审阅已达到门槛的候选，补充用户偏好并完成正式领域配置；异动扫描与候选治理在两个页面分开处理。'}</p>
        </div>
        <div className="market-discovery-contract"><ShieldAlert size={16} /><span>{readiness?.future_data_used === null ? '事后修订版观察 · 历史可知时点待核' : '严格存储事实 · 不补造缺失 · 不引用未来数据'}</span></div>
      </div>

      {section === 'radar' ? <div className="market-discovery-controls">
        <label>交易日<input type="date" value={tradeDate} onChange={(event) => setTradeDate(event.target.value)} /></label>
        <label>板块类型<select value={sectorType} onChange={(event) => setSectorType(event.target.value as typeof sectorType)}><option value="all">全部板块</option><option value="industry">行业</option><option value="concept">概念</option></select></label>
        <span className="market-discovery-source-badge">一等源 · QDC 东财 {publishedBoardReadiness?.sector_scope.sector_count ?? rotationData?.total_boards ?? 1094} 板块（0 外部请求）</span>
        <button type="button" className="quiet-button" disabled={rotationLoading || !tradeDate} onClick={() => { loadQdcPrimaryData(); loadCandidates(); }}><RefreshCw size={15} />刷新 QDC 板块</button>
        <a href="?view=discovery&section=candidates" className="quiet-button" style={{ textDecoration: 'none' }}><ListChecks size={15} />候选协同 ({candidateList.length})</a>
      </div> : <div className="market-discovery-controls market-discovery-candidate-controls">
        <label>候选日期<input type="date" value={tradeDate} onChange={(event) => setTradeDate(event.target.value)} /></label>
        <span className="market-discovery-source-badge">候选来源 · QDC 东财板块 / 异动快照</span>
        <button type="button" className="quiet-button" disabled={loading} onClick={() => loadCandidates()}><RefreshCw size={15} />刷新候选</button>
      </div>}

      {section === 'radar' && <>
      <section className={`market-discovery-readiness market-discovery-readiness-${publishedBoardReadiness?.status ?? 'passed'}`}>
        <div className="market-discovery-readiness-head">
          <div className="flex flex-wrap items-center gap-2">
            <div>
              <strong><ShieldCheck size={15} />东财全市场板块异动与资金轮动雷达</strong>
              <span>{tradeDate} · 覆盖 {publishedBoardReadiness?.sector_scope.sector_count ?? rotationData?.total_boards ?? 0} 个行业与概念板块</span>
            </div>
            <DataAuditBadge
              source="qdc_market.sqlite 东财板块行情与观测成员 (?mode=ro)"
              timeMode="最新交易日收盘口径（ADR-01）"
              missingPolicy="东财成员 expected_member_count=NULL, member_ranking_ready=False，仅作已观测成员统计，0 外部抓取"
            />
          </div>
          <FluidTabs<'treemap' | 'rotation' | 'dynamics' | 'chip_radar'>
            options={[
              { id: 'treemap', label: '面积热力图 & 成员', icon: <LayoutGrid size={13} /> },
              { id: 'rotation', label: '多周期资金轮动矩阵', icon: <Flame size={13} /> },
              { id: 'dynamics', label: '动态轮动（RRG / 日历 / 节奏）', icon: <Compass size={13} /> },
              { id: 'chip_radar', label: '个股暗线与排雷', icon: <ShieldAlert size={13} /> },
            ]}
            value={radarTab}
            onChange={setRadarTab}
            ariaLabel="QDC 东财发现视图切换"
            layoutId="qdc-discovery-radar-tab"
          />
        </div>

        {qdcCandidateFeedback && (
          <div
            className={`rounded-lg px-3 py-2 text-xs flex flex-wrap items-center justify-between gap-2 ${qdcCandidateFeedback.isError ? 'quality-error' : ''}`}
            style={{
              background: qdcCandidateFeedback.isError ? 'var(--down-bg)' : 'var(--accent-soft)',
              border: '1px solid var(--border-subtle)',
              color: qdcCandidateFeedback.isError ? 'var(--down)' : 'var(--fg-primary)',
            }}
          >
            <span>{qdcCandidateFeedback.text}</span>
            {!qdcCandidateFeedback.isError && (
              <a
                href="?view=discovery&section=candidates"
                className="quiet-button compact"
                style={{ textDecoration: 'none' }}
              >
                前往候选协同审阅 →
              </a>
            )}
          </div>
        )}

        {publishedBoardMessage && <p className="quality-error">{publishedBoardMessage}</p>}

        {radarTab === 'treemap' ? (
          publishedBoardReadiness && publishedBoardReadiness.sectors.some((sector) => sector.observation) ? (() => {
            const allObs = publishedBoardReadiness.sectors
              .map((sector) => sector.observation)
              .filter((row): row is NonNullable<typeof row> => row !== undefined);
            return (
              <EastmoneySectorWorkbench
                tradeDate={tradeDate}
                rows={allObs}
                boardSearch={boardSearch}
                onBoardSearchChange={setBoardSearch}
                boardDisplayLimit={boardDisplayLimit}
                onBoardDisplayLimitChange={setBoardDisplayLimit}
                boardMemberDetails={boardMemberDetails}
                boardMemberLoading={boardMemberLoading}
                onLoadBoardMemberDetails={loadBoardMemberDetails}
                selectedForCandidate={selectedQdcBoardCodes}
                onToggleCandidateBoard={toggleQdcBoardSelection}
                onCreateCandidateFromBoards={(codes) => createCandidateFromQdcSelection(codes)}
                creatingCandidate={qdcCandidateCreating}
                externalSelectedBoardCode={focusedBoardCode}
              />
            );
          })() : (
            <div className="p-6 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
              {rotationLoading ? '正在加载 QDC 东财已发布板块…' : '当前交易日暂无 QDC 东财已发布板块观测数据。'}
            </div>
          )
        ) : radarTab === 'rotation' ? (
          <SectorRotationHeatmap
            data={rotationData}
            loading={rotationLoading}
            error={rotationError}
            sortBy={rotationSortBy}
            onSortByChange={setRotationSortBy}
            selectedBoardCodes={selectedQdcBoardCodes}
            onToggleBoardCode={toggleQdcBoardSelection}
            onCreateCandidate={() => createCandidateFromQdcSelection()}
            creatingCandidate={qdcCandidateCreating}
            onSelectBoardForDetail={(boardCode) => {
              setFocusedBoardCode(boardCode);
              setRadarTab('treemap');
            }}
          />
        ) : radarTab === 'chip_radar' ? (
          <Suspense fallback={<div className="panel-loading">正在加载全市场解禁排雷、大宗折价与机构调研三榜单…</div>}>
            <ChipInstRadarStrip tradeDate={tradeDate} onPickStock={onPickStock} />
          </Suspense>
        ) : (
          <Suspense fallback={<div className="panel-loading">正在加载动态轮动实验室（RRG / 日历排名 / 轮动速度与拥挤度）…</div>}>
            <SectorRotationDynamicsPanel
              tradeDate={tradeDate}
              initialSectorType={sectorType === 'concept' ? 'concept' : 'industry'}
              onSelectBoardForDetail={(boardCode) => {
                setFocusedBoardCode(boardCode);
                setRadarTab('treemap');
              }}
            />
          </Suspense>
        )}
      </section>

      <details
        className="market-discovery-legacy-choice rounded-xl border p-3"
        style={{ borderColor: 'var(--border-subtle)', background: 'var(--surface-1)' }}
        onToggle={(event) => {
          if ((event.currentTarget as HTMLDetailsElement).open && !choiceDiagLoaded && tradeDate) {
            loadChoiceSnapshots();
          }
        }}
      >
        <summary className="cursor-pointer select-none text-xs font-semibold flex items-center justify-between" style={{ color: 'var(--fg-secondary)' }}>
          <span>可选源（Choice）扫描与历史参数对比（低频诊断）</span>
          <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>默认折叠 · 按需加载</span>
        </summary>
        <div className="mt-3 space-y-3">
          <div className="market-discovery-controls">
            <label>观察风格<select value={profileId} onChange={(event) => setProfileId(event.target.value)}><option value="market_confirmation">市场确认</option><option value="capital_driven">资金驱动</option><option value="industrial_spread">产业扩散</option><option value="conservative">保守确认</option></select></label>
            <label>扫描上限<input type="number" min="1" max="5000" value={sectorLimit} onChange={(event) => setSectorLimit(Math.max(1, Math.min(5000, Number(event.target.value) || 1)))} /></label>
            <button type="button" className="quiet-button" disabled={readinessLoading || !tradeDate} onClick={checkCurrentInput}><ShieldCheck size={15} />{readinessLoading ? '检查中' : '检查 Choice 输入'}</button>
            <button type="button" className="primary-button" disabled={loading || ['queued', 'running'].includes(run?.status ?? '') || !canScan} onClick={startRun}><Play size={15} />开始 Choice 扫描</button>
          </div>

      {(readiness || readinessMessage) && <section className={`market-discovery-readiness market-discovery-readiness-${readiness?.status ?? 'error'}`}>
        <div className="market-discovery-readiness-head">
          <div><strong><ShieldCheck size={15} />当前输入就绪检查（Choice 可选源）</strong><span>{tradeDate} · {sectorType === 'all' ? '全部板块' : sectorType} · {readiness?.sector_scope.sector_source_id ?? '范围待核'}</span></div>
          {readiness && <b>{statusLabel(readiness.status)}</b>}
        </div>
        {readinessMessage && <p className="quality-error">{readinessMessage}</p>}
        {readiness && <>
          <div className="market-discovery-readiness-summary"><span>核心输入 <b>{statusLabel(readiness.core_status)}</b></span><span>基础异动 <b>{readiness.can_compute_base_anomaly ? '可计算' : '不可用'}</b></span><span>资金评分 <b>{readiness.can_compute_capital_score ? '可计算' : '缺直连数据'}</b></span><span>板块数 <b>{readiness.sector_scope.sector_count}</b></span></div>
          <div className="market-discovery-readiness-layers">{Object.entries(readiness.layers ?? {}).map(([key, layer]) => <span key={key}><i className={`coverage-status coverage-status-${layer.status}`}>{statusLabel(layer.status)}</i>{key}</span>)}</div>
          {(readiness.blocking_reasons.length > 0 || readiness.warnings.length > 0) && <div className="market-discovery-readiness-notes">{readiness.blocking_reasons.length > 0 && <span className="is-blocked">阻断：{readiness.blocking_reasons.join('、')}</span>}{readiness.warnings.length > 0 && <span>提示：{readiness.warnings.join('、')}</span>}</div>}
        </>}
      </section>}

      {run && <div className={`market-discovery-run market-discovery-run-${run.status}`}>
        <div className="market-discovery-run-head"><span><Activity size={15} />最近任务 · {statusLabel(run.status)}</span><small>{run.run_id}</small></div>
        <div className="pipeline-progress-track"><i style={{ width: `${progressPct}%` }} /></div>
        <div className="market-discovery-run-meta"><span>已处理 {progress.processed} / {progress.total || '等待板块清单'}</span><span>{progressPct}%</span><span>写入完成后自动刷新快照</span></div>
        {run.error_message && <p className="quality-error">{run.error_message}</p>}
      </div>}

      <div className="market-discovery-summary">
        <span><b>{snapshotList?.count ?? 0}</b><small>已保存快照</small></span>
        <span><b>{counts.passed ?? 0}</b><small>完整</small></span>
        <span><b>{counts.partial ?? 0}</b><small>部分</small></span>
        <span><b>{counts.blocked ?? 0}</b><small>阻断</small></span>
        <span><b>{textValue(snapshotList?.rule_version)}</b><small>规则版本</small></span>
      </div>

      <section className="market-discovery-evaluation">
        <div className="market-discovery-list-head">
          <div><strong>历史反向发现评价</strong><span>只读复盘已保存异动，不创建候选、不修改生产规则</span></div>
          <span>{historicalEvaluation ? `${historicalEvaluation.signal_count} 条信号` : '尚未运行'}</span>
        </div>
        <div className="market-discovery-evaluation-controls">
          <label>信号起点<input type="date" value={evaluationStartDate} onChange={(event) => setEvaluationStartDate(event.target.value)} /></label>
          <label>信号终点<input type="date" value={evaluationEndDate} onChange={(event) => setEvaluationEndDate(event.target.value)} /></label>
          <label>最低信号分<input type="number" min="0" max="100" step="1" value={evaluationMinSignalScore} onChange={(event) => setEvaluationMinSignalScore(Math.max(0, Math.min(100, Number(event.target.value) || 0)))} /></label>
          <span className="market-discovery-evaluation-policy">当前阈值 ≥ {evaluationMinSignalScore} · 等权成员篮子 · 原始价格 · T+5 / T+10 / T+20</span>
          <button type="button" className="quiet-button compact" disabled={!choiceScope || historicalEvaluationLoading || !evaluationStartDate || !evaluationEndDate} onClick={runHistoricalEvaluation}><Activity size={14} />{historicalEvaluationLoading ? '评价中' : '运行历史评价'}</button>
        </div>
        {historicalEvaluationMessage && <p className="market-discovery-muted">{historicalEvaluationMessage}</p>}
        {historicalEvaluation && <>
          <div className="market-discovery-evaluation-summary">
            {historicalEvaluation.horizons.map((horizon) => {
              const metrics = historicalEvaluation.by_horizon[String(horizon)];
              return <div key={horizon}><b>T+{horizon}</b><strong>{numberValue(metrics?.average_basket_return_pct)}%</strong><small>完整 {metrics?.settlement_coverage_pct ?? 0}% · 胜率 {numberValue(metrics?.positive_rate_pct)}%</small></div>;
            })}
          </div>
          <div className="market-discovery-evaluation-meta"><span>基准 {historicalEvaluation.benchmark.code} · {historicalEvaluation.benchmark.available ? '可比较' : '不可用'}</span><span>成员价格覆盖 {historicalEvaluation.coverage.priced_stock_coverage_pct}%</span><span>评价规则 {historicalEvaluation.evaluation_rule_version}</span></div>
          <details className="market-discovery-evaluation-details"><summary>查看期限指标与逐条信号</summary>
            <div className="market-discovery-evaluation-horizons">{historicalEvaluation.horizons.map((horizon) => {
              const metrics = historicalEvaluation.by_horizon[String(horizon)];
              return <div key={horizon}><strong>T+{horizon} · {statusLabel(metrics?.status || 'blocked')}</strong><span>均值 {numberValue(metrics?.average_basket_return_pct)}% · 中位数 {numberValue(metrics?.median_basket_return_pct)}% · 超额 {numberValue(metrics?.average_excess_return_pct)}% · 平均回撤 {numberValue(metrics?.average_max_drawdown_pct)}%</span><small>观察 {metrics?.observed_signal_count ?? 0} · 完整结算 {metrics?.settled_signal_count ?? 0} · 部分 {metrics?.partial_signal_count ?? 0}</small></div>;
            })}</div>
            <div className="market-discovery-evaluation-table-wrap"><table className="market-discovery-evaluation-table"><thead><tr><th>信号日</th><th>板块</th><th>异动</th><th>T+5</th><th>T+10</th><th>T+20</th></tr></thead><tbody>{historicalEvaluation.signals.slice(0, 100).map((signal) => <tr key={signal.snapshot_id}><td>{signal.trade_date}</td><td>{textValue(signal.sector_name, signal.sector_code)}</td><td>{numberValue(signal.anomaly_score)}</td>{historicalEvaluation.horizons.map((horizon) => { const item = signal.horizons.find((entry) => entry.horizon_days === horizon); return <td key={horizon}>{item?.status === 'settled' || item?.status === 'partial' ? `${numberValue(item.basket_return_pct)}%` : statusLabel(item?.status || 'blocked')}</td>; })}</tr>)}</tbody></table></div>
          </details>
        </>}
        <div className="market-discovery-comparison">
          <div className="market-discovery-list-head">
            <div><strong>历史参数对比</strong><span>同一历史区间内比较观察风格与最低信号分，仍只读已保存异动快照</span></div>
            <span>{historicalComparison ? `${historicalComparison.cells.length} 组组合` : '尚未运行'}</span>
          </div>
          <div className="market-discovery-comparison-controls">
            <label>最低信号分组合<input value={comparisonThresholds} onChange={(event) => setComparisonThresholds(event.target.value)} placeholder="45,55,65" /></label>
            <div className="market-discovery-profile-options"><span>观察风格</span>{EVALUATION_PROFILE_OPTIONS.map((option) => <label key={option.id}><input type="checkbox" checked={comparisonProfiles.includes(option.id)} onChange={(event) => setComparisonProfiles((current) => event.target.checked ? [...current, option.id] : current.filter((item) => item !== option.id))} />{option.label}</label>)}</div>
            <button type="button" className="quiet-button compact" disabled={!choiceScope || historicalComparisonLoading || !evaluationStartDate || !evaluationEndDate || !comparisonProfiles.length} onClick={runHistoricalComparison}><Activity size={14} />{historicalComparisonLoading ? '对比中' : '运行参数对比'}</button>
          </div>
          {historicalComparisonMessage && <p className="market-discovery-muted">{historicalComparisonMessage}</p>}
          {historicalComparison && <>
            <div className="market-discovery-evaluation-meta"><span>区间 {historicalComparison.start_date} → {historicalComparison.end_date}</span><span>同源事实 {historicalComparison.input_contract.same_source_facts ? '是' : '否'}</span><span>写入 {historicalComparison.input_contract.writes_performed ? '是' : '否'}</span><span>规则 {historicalComparison.comparison_rule_version}</span></div>
            <div className="market-discovery-comparison-table-wrap"><table className="market-discovery-comparison-table"><thead><tr><th>观察风格</th><th>最低分</th><th>信号数</th>{historicalComparison.horizons.map((horizon) => <th key={horizon}>T+{horizon} 均值 / 覆盖</th>)}</tr></thead><tbody>{historicalComparison.cells.map((cell) => <tr key={`${cell.profile_id}-${cell.min_signal_score}`}><td>{EVALUATION_PROFILE_OPTIONS.find((item) => item.id === cell.profile_id)?.label ?? cell.profile_id}</td><td>{numberValue(cell.min_signal_score)}</td><td>{cell.signal_count}</td>{historicalComparison.horizons.map((horizon) => { const metrics = cell.by_horizon[String(horizon)]; return <td key={horizon}>{numberValue(metrics?.average_basket_return_pct)}% / {numberValue(metrics?.settlement_coverage_pct)}%</td>; })}</tr>)}</tbody></table></div>
            <details className="market-discovery-comparison-inference"><summary>展开统计显著性与稳健性</summary><div className="market-discovery-comparison-inference-list">{historicalComparison.cells.map((cell) => <article key={`inference-${cell.profile_id}-${cell.min_signal_score}`}><strong>{EVALUATION_PROFILE_OPTIONS.find((item) => item.id === cell.profile_id)?.label ?? cell.profile_id} · ≥{numberValue(cell.min_signal_score)}</strong>{historicalComparison.horizons.map((horizon) => { const inference = cell.statistical_inference.horizons[String(horizon)]; return <span key={horizon}>T+{horizon} · {statisticalComparisonLabel(inference?.significance_status)} · n={inference?.sample_count ?? 0} · Holm p={pValueValue(inference?.p_value_holm)} · 95% {inference?.confidence_interval_lower_pct == null || inference?.confidence_interval_upper_pct == null ? '-' : `${numberValue(inference.confidence_interval_lower_pct)}% → ${numberValue(inference.confidence_interval_upper_pct)}%`}</span>; })}</article>)}</div><small>检验只使用已结算且有基准超额的信号；n&lt;10 不检验，n≥10 为探索性，n≥30 为参考性。t 检验与 Wilcoxon 仅用于描述证据强弱，不改变生产阈值。</small></details>
          </>}
        </div>
      </section>

      {error && <div className="error-banner"><ShieldAlert size={16} />{error}</div>}
      {!snapshotList?.snapshots.length && !loading && <div className="market-discovery-empty"><CheckCircle2 size={18} /><span>当前条件暂无 Choice 已保存快照；主发现能力已切换至上方 QDC 东财 1,094 板块引擎。</span></div>}
      <div className="market-discovery-results">
        <div className="market-discovery-list-head">
          <div><strong>Choice 异动排名（可选源）</strong><span>{snapshotList?.trade_date ?? tradeDate} · {snapshotList?.sector_type === 'all' ? '行业 + 概念' : snapshotList?.sector_type} · 显示前 {snapshotList?.snapshots.length ?? 0} / 共 {snapshotList?.count ?? 0}</span></div>
          <div className="market-discovery-selection-actions"><span>已选 {selectedSnapshotIds.length} 条</span><button type="button" className="quiet-button compact" disabled={selectedSnapshotIds.length < 2 || jointCandidateLoading} onClick={createJointCandidate}><ListChecks size={14} />{jointCandidateLoading ? '合并中' : '生成联合候选'}</button></div>
        </div>
        {selectedSnapshot && <SnapshotDetail snapshot={selectedSnapshot} candidate={candidates[selectedSnapshot.snapshot_id]} candidateLoading={candidateLoading} candidateMessage={candidateMessage} onCreateCandidate={createCandidate} onClose={() => setSelectedSnapshot(null)} />}
        {snapshotList?.snapshots.map((snapshot, index) => <AnomalyRow key={snapshot.snapshot_id} rank={index + 1} snapshot={snapshot} selected={selectedSnapshotIds.includes(snapshot.snapshot_id)} onSelect={(item) => { setSelectedSnapshot(item); setCandidateMessage(null); }} onToggleSelect={toggleSnapshotSelection} />)}
      </div>
      {jointCandidateMessage && <p className="market-discovery-muted market-discovery-joint-message">{jointCandidateMessage}</p>}
        </div>
      </details>
      </>}
      {section === 'candidates' && error && <div className="error-banner"><ShieldAlert size={16} />{error}</div>}
      {section === 'candidates' && <section className="market-discovery-candidate-list">
        <div className="market-discovery-list-head">
          <div><strong>候选草稿审阅</strong><span>{showAllCandidates ? `全部历史 ${candidateList.length} 条` : `当前交易日 ${tradeDate} · ${candidateList.length} 条`} · 仅保存达到候选门槛的派生草稿</span></div>
          <div className="market-discovery-candidate-list-actions">
            <button type="button" className="quiet-button compact" onClick={() => setShowAllCandidates((current) => !current)}>{showAllCandidates ? '仅看当前交易日' : '查看全部历史候选'}</button>
            <span>{candidateList.length > 0 ? '点击候选查看来源和扩散层级' : '当前没有可审阅候选'}</span>
          </div>
        </div>
        {candidateList.length > 0 ? <div className="market-discovery-candidate-items">
          {candidateList.map((candidate) => <button type="button" className={`market-discovery-candidate-item${selectedCandidate?.candidate_id === candidate.candidate_id ? ' is-selected' : ''}`} key={candidate.candidate_id} onClick={() => openCandidate(candidate)}>
            <span><strong>{candidate.candidate_name}</strong><small>{candidate.trigger_date} · {candidateTypeLabel(candidate.candidate_type)} · 来源 {candidate.source_snapshot_ids.length} 条 · {statusLabel(candidate.status)}</small></span>
            <span><b>{numberValue(candidate.candidate_score)}</b><small>候选强度</small></span>
            <span><b>{numberValue(candidate.diffusion_score)}</b><small>扩散潜力</small></span>
          </button>)}
        </div> : <div className="market-discovery-candidate-empty"><CheckCircle2 size={16} /><span>{showAllCandidates ? '数据库中暂时没有已保存的候选草稿。' : '当前交易日没有已保存候选；低于候选门槛的异动会保留为快照，不会伪造候选记录。'}</span></div>}
        {selectedCandidate && <CandidateReview candidate={selectedCandidate} collaboration={candidateCollaboration} collaborationLoading={candidateCollaborationLoading} collaborationBusy={candidateCollaborationBusy} collaborationInput={candidateCollaborationInput} collaborationMessage={candidateCollaborationMessage} validationLoading={candidateValidationLoading} createdDomainId={createdDomainId} domainCreationActive={domainCreationCandidateId === selectedCandidate.candidate_id} onStartDomainCreation={startDomainCreation} onDomainCreated={handleDomainCreated} onCollaborationInput={setCandidateCollaborationInput} onSendCollaboration={sendCollaboration} onValidateCandidate={validateSelectedCandidate} onGovernance={governSelectedCandidate} onClose={() => { setSelectedCandidate(null); setDomainCreationCandidateId(null); setCandidateCollaboration(null); setCandidateCollaborationMessage(null); setCreatedDomainId(null); }} />}
      </section>}
    </section>
  );
}
