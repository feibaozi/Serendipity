import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  BarChart3,
  CalendarClock,
  ChevronRight,
  Database,
  GitBranch,
  LineChart,
  Network,
  Play,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Target,
} from 'lucide-react';
import {
  fetchChainOpportunityFactCoverage,
  type ChainOpportunity,
  type DomainListItem,
  type DomainOverview,
  type FactCoverageSummary,
  type ScoreEvidenceDetail,
  type StockEvidenceData,
  type ThemeDetail,
  type ThemeScoreHistory,
  type ThemeStageHistory,
  type ThemeStageSnapshot,
  type ThemeSummary,
} from '../../api/client';
import { EvidencePanel } from '../../components/EvidencePanel';
import { StandardObjectImpacts } from '../../components/StandardObjectImpacts';
import { ThemePreviewChatPanel } from '../../components/ThemePreviewChatPanel';
import { ThemeReviewContextPanel } from '../../components/ThemeReviewContextPanel';
import { FactorTable } from '../research/StockPanel';
import { chartPathWithGaps, signedClass } from '../research/ResearchTrackingPanels';
import type { StockResearchContext } from '../research/useStockResearchState';
import { historyDate, numberValue, recordValue, textValue } from '../../utils/display';
import {
  DataState,
  Metric,
  SourceBadges,
  compactNumber,
  percentValue,
  scoreWeightMeta,
  todayDateValue,
} from '../shell/navigation';

export function DomainSelector({ domains, selectedDomain, onSelect }: { domains: DomainListItem[]; selectedDomain: string; onSelect: (domainId: string) => void }) {
  return (
    <div className="domain-strip">
      {domains.map((domain) => (
        <button
          className={selectedDomain === domain.domain_id ? 'domain-tab active' : 'domain-tab'}
          key={domain.domain_id}
          type="button"
          onClick={() => onSelect(domain.domain_id)}
        >
          <strong>{domain.name}</strong>
          <span>{domain.domain_id}</span>
        </button>
      ))}
    </div>
  );
}

export function DomainOverviewPanel({ overview }: { overview: DomainOverview | null }) {
  const summary = overview?.chain_summary ?? {};
  const domain = overview?.domain ?? {};
  const origin = (domain.origin ?? {}) as Record<string, unknown>;
  const preferences = (domain.research_preferences ?? {}) as Record<string, unknown>;
  const creationMode = String(domain.creation_mode ?? origin.type ?? 'direct_creation');
  const originLabel = creationMode === 'reverse_discovery' ? '异动反向发现' : '主动创建';
  const horizon = Array.isArray(preferences.horizon_days) ? preferences.horizon_days.map(String).join(' / ') : '';
  return (
    <article className="panel">
      <div className="panel-title">
        <Network size={18} />
        <h2>领域概览</h2>
      </div>
      <div className="metric-grid four">
        <Metric label="产业链层数" value={textValue(summary.layer_count)} />
        <Metric label="节点数" value={textValue(summary.node_count)} />
        <Metric label="映射节点" value={textValue(summary.mapped_node_count)} />
        <Metric label="映射个股" value={textValue(summary.mapped_stock_count)} />
      </div>
      <p className="panel-copy">{textValue(domain.description, '暂无领域说明')}</p>
      <div className="fact-coverage-meta" aria-label="领域来源与研究偏好">
        <span>创建来源 {originLabel}</span>
        {Boolean(origin.trigger_date) && <span>触发日 {String(origin.trigger_date)}</span>}
        {Boolean(origin.candidate_id) && <span>候选 {String(origin.candidate_id)}</span>}
        {horizon && <span>复盘周期 T+{horizon.split(' / ').join(' / T+')}</span>}
      </div>
    </article>
  );
}

export function ThemeList({ themes, selectedThemeId, onSelect }: { themes: ThemeSummary[]; selectedThemeId: string; onSelect: (themeId: string) => void }) {
  return (
    <article className="panel theme-list-panel">
      <div className="panel-title">
        <GitBranch size={18} />
        <h2>题材节点</h2>
      </div>
      <div className="theme-list">
        {themes.map((theme) => {
          const mainline = theme.mainline_score?.total_score;
          const bottleneck = theme.bottleneck_score?.total_score;
          return (
            <button className={selectedThemeId === theme.theme_id ? 'theme-row active' : 'theme-row'} key={theme.theme_id} type="button" onClick={() => onSelect(theme.theme_id)}>
              <span>
                <strong>{theme.theme_name}</strong>
                <small>{theme.layer_name ?? `Layer ${theme.layer ?? '-'}`} / {theme.stock_count} 只股票</small>
              </span>
              <span className="theme-row-scores" aria-label={`${theme.theme_name}评分`}>
                <span className="theme-score-mini mainline"><small>主线</small><strong>{numberValue(mainline, 1)}</strong></span>
                <span className="theme-score-mini bottleneck"><small>瓶颈</small><strong>{numberValue(bottleneck, 1)}</strong></span>
              </span>
            </button>
          );
        })}
        {!themes.length && <p className="muted">暂无题材节点</p>}
      </div>
    </article>
  );
}



export function FactCoverageSummaryPanel({
  summary,
  loading = false,
  error = null,
  title = '关联个股事实覆盖',
}: {
  summary?: FactCoverageSummary | null;
  loading?: boolean;
  error?: string | null;
  title?: string;
}) {
  return (
    <div className="fact-coverage-panel">
      <div className="fact-coverage-head">
        <strong>{title}</strong>
        {summary && <span className={`fact-coverage-status ${summary.status}`}>{textValue(summary.status, '未记录')}</span>}
      </div>
      {loading ? <p className="muted">读取事实覆盖中...</p> : error ? <p className="quality-error">{error}</p> : !summary ? <p className="muted">暂无关联个股事实覆盖。</p> : (
        <>
          <div className="fact-coverage-meta">
            <span>事实日 {summary.trade_date}</span>
            <span>完整覆盖 {summary.complete_stock_count}/{summary.stock_count}</span>
            <span>{numberValue(summary.coverage_pct, 1)}%</span>
            {summary.truncated && <span>已截取 {summary.total_mapped_count} 只映射中的前 {summary.stock_count} 只</span>}
          </div>
          <div className="fact-coverage-layers">
            {summary.layers.map((layer) => (
              <div className="fact-coverage-layer" key={layer.key}>
                <span>{layer.label}</span>
                <strong>{layer.covered_stock_count}/{layer.stock_count}</strong>
                <em className={layer.status}>{numberValue(layer.coverage_pct, 1)}%</em>
              </div>
            ))}
          </div>
          <details className="fact-coverage-policy">
            <summary>查看口径与缺口</summary>
            <p>{summary.source_policy}</p>
            {summary.incomplete_layers.length > 0 && <p>缺失层：{summary.incomplete_layers.join('、')}</p>}
          </details>
        </>
      )}
    </div>
  );
}


export function ThemeFactScoreSummaryPanel({ summary }: { summary?: ThemeSummary['fact_score_summary'] }) {
  if (!summary) return null;
  return (
    <div className="theme-fact-score-summary">
      <div className="theme-fact-score-head">
        <strong>关联个股事实评分分布</strong>
        <span className={`fact-coverage-status ${summary.status}`}>{textValue(summary.status, '未记录')}</span>
      </div>
      <div className="theme-fact-score-meta">
        <span>事实日 {textValue(summary.trade_date, '-')}</span>
        <span>样本 {summary.scored_count}/{summary.sample_count}</span>
        <span>完整覆盖 {summary.complete_coverage_count}/{summary.scored_count}</span>
        <span>中位数 {numberValue(summary.median_score, 1)}</span>
        <span>均值 {numberValue(summary.average_score, 1)}</span>
        <span>区间 {numberValue(summary.min_score, 1)} - {numberValue(summary.max_score, 1)}</span>
      </div>
      {summary.mapped_count > summary.sample_count && <small className="theme-fact-score-note">当前仅展示详情页样本 {summary.sample_count} 只，领域共映射 {summary.mapped_count} 只。</small>}
      <div className="theme-fact-score-rows">
        {summary.scores.map((row) => (
          <div className="theme-fact-score-row" key={row.stock_code}>
            <span>{row.stock_code} {row.stock_name || ''}</span>
            <strong>{row.ok ? numberValue(row.total_score, 1) : '-'}</strong>
            <em className={row.quality_status === 'passed' ? 'passed' : 'partial'}>{textValue(row.quality_status, row.ok ? '未知' : '失败')}</em>
          </div>
        ))}
      </div>
      <small className="theme-fact-score-note">{summary.reason}</small>
    </div>
  );
}


export function ThemeScoreComponentPanel({
  title,
  score,
}: {
  title: string;
  score?: ThemeSummary['industrial_logic_score'];
}) {
  if (!score) return null;
  const quality = score.quality_status ?? String(score.source_quality?.quality_status ?? 'unknown');
  return (
    <details className="theme-score-component" open>
      <summary>
        <span>{title}</span>
        <strong>{numberValue(score.total_score, 1)}</strong>
        <small>{textValue(score.score_version, '未标注')} · {quality} · {scoreWeightMeta(score)}</small>
      </summary>
      <div className="theme-score-component-body">
        {score.formula && <p><b>计算式：</b>{score.formula}</p>}
        {score.methodology && <p><b>分析口径：</b>{score.methodology}</p>}
        {score.analysis && <p className="theme-score-analysis"><b>当前分析：</b>{score.analysis}</p>}
        {!!score.missing_items?.length && <p className="theme-score-missing">缺失因子：{score.missing_items.join('、')}</p>}
        <FactorTable factors={score.factors ?? []} />
      </div>
    </details>
  );
}


function truncateGraphLabel(value: string, maxLength = 11) {
  return value.length > maxLength ? `${value.slice(0, maxLength)}…` : value;
}

const CHAIN_GRAPH_LANE_WIDTH = 220;
const CHAIN_GRAPH_LEFT = 36;
const CHAIN_GRAPH_TOP = 82;
const CHAIN_GRAPH_NODE_GAP = 78;
const CHAIN_GRAPH_LANE_INSET = 10;
type ChainGraphScope = 'global' | 'subchain' | 'node';


export function ChainGraphView({
  opportunities,
  selectedNodeId,
  onSelect,
}: {
  opportunities: ChainOpportunity[];
  selectedNodeId: string;
  onSelect: (nodeId: string) => void;
}) {
  const [graphScope, setGraphScope] = useState<ChainGraphScope>('global');
  const [scopeNodeId, setScopeNodeId] = useState('');
  const nodeById = useMemo(
    () => new Map(opportunities.map((item) => [item.node_id, item])),
    [opportunities],
  );
  const childrenByParent = useMemo(() => {
    const children = new Map<string, string[]>();
    opportunities.forEach((item) => {
      if (!item.parent_node_id) return;
      children.set(item.parent_node_id, [...(children.get(item.parent_node_id) ?? []), item.node_id]);
    });
    return children;
  }, [opportunities]);
  const subchainNodes = useMemo(
    () => opportunities
      .filter((item) => Number(item.layer) === 1)
      .sort((left, right) => left.node_name.localeCompare(right.node_name)),
    [opportunities],
  );
  const selectableNodes = useMemo(
    () => opportunities
      .filter((item) => Number(item.layer) > 0)
      .sort((left, right) => (Number(left.layer) - Number(right.layer)) || left.node_name.localeCompare(right.node_name)),
    [opportunities],
  );

  useEffect(() => {
    if (graphScope === 'global') return;
    if (scopeNodeId && nodeById.has(scopeNodeId)) return;
    setGraphScope('global');
    setScopeNodeId('');
  }, [graphScope, nodeById, scopeNodeId]);

  const visibleNodes = useMemo(() => {
    if (graphScope === 'global' || !scopeNodeId) return opportunities;
    const visible = new Set<string>([scopeNodeId]);
    const visit = (nodeId: string) => {
      (childrenByParent.get(nodeId) ?? []).forEach((childId) => {
        if (visible.has(childId)) return;
        visible.add(childId);
        visit(childId);
      });
    };
    visit(scopeNodeId);
    return opportunities.filter((item) => visible.has(item.node_id));
  }, [childrenByParent, graphScope, opportunities, scopeNodeId]);

  const { positions, width, height, layers } = useMemo(() => {
    const grouped = new Map<number, ChainOpportunity[]>();
    visibleNodes.forEach((item) => {
      const layer = Number.isFinite(Number(item.layer)) ? Number(item.layer) : 0;
      grouped.set(layer, [...(grouped.get(layer) ?? []), item]);
    });
    const orderedLayers = Array.from(grouped.keys()).sort((left, right) => left - right);
    const laneWidth = CHAIN_GRAPH_LANE_WIDTH;
    const left = CHAIN_GRAPH_LEFT;
    const top = CHAIN_GRAPH_TOP;
    const nodeGap = CHAIN_GRAPH_NODE_GAP;
    const nextPositions = new Map<string, { x: number; y: number }>();
    let maxNodes = 1;
    orderedLayers.forEach((layer, layerIndex) => {
      const items = (grouped.get(layer) ?? []).slice().sort((leftItem, rightItem) => {
        const parentOrder = String(leftItem.parent_node_id ?? '').localeCompare(String(rightItem.parent_node_id ?? ''));
        return parentOrder || leftItem.node_id.localeCompare(rightItem.node_id);
      });
      maxNodes = Math.max(maxNodes, items.length);
      items.forEach((item, index) => {
        nextPositions.set(item.node_id, {
          x: left + layerIndex * laneWidth + laneWidth / 2,
          y: top + index * nodeGap,
        });
      });
    });
    return {
      positions: nextPositions,
      width: Math.max(920, left * 2 + orderedLayers.length * laneWidth),
      height: Math.max(360, top + maxNodes * nodeGap + 46),
      layers: orderedLayers,
    };
  }, [visibleNodes]);

  const focusedNode = graphScope === 'global' ? null : nodeById.get(scopeNodeId);
  const parentNode = focusedNode?.parent_node_id ? nodeById.get(focusedNode.parent_node_id) : null;
  const scopeTrail = useMemo(() => {
    if (!focusedNode) return ['全局产业链'];
    const trail: string[] = [];
    const visited = new Set<string>();
    let current: ChainOpportunity | undefined = focusedNode;
    while (current && !visited.has(current.node_id)) {
      visited.add(current.node_id);
      trail.unshift(current.node_name);
      current = current.parent_node_id ? nodeById.get(current.parent_node_id) : undefined;
    }
    return ['全局产业链', ...trail];
  }, [focusedNode, nodeById]);
  const edges = visibleNodes.filter((item) => {
    return item.parent_node_id && positions.has(item.parent_node_id) && positions.has(item.node_id);
  });

  function selectScope(scope: ChainGraphScope, nodeId = '') {
    setGraphScope(scope);
    setScopeNodeId(nodeId);
    if (nodeId) onSelect(nodeId);
  }

  function selectParent() {
    if (!parentNode) {
      selectScope('global');
      return;
    }
    const parentLayer = Number(parentNode.layer);
    selectScope(parentLayer === 1 ? 'subchain' : parentLayer > 0 ? 'node' : 'global', parentLayer > 0 ? parentNode.node_id : '');
  }

  return (
    <div className="chain-graph-workspace">
      <div className="chain-graph-toolbar">
        <div>
          <strong>{focusedNode ? `当前视角：${focusedNode.node_name}` : '当前视角：全局产业链'}</strong>
          <small className="chain-graph-breadcrumb">{scopeTrail.join(' / ')}</small>
          <small>{visibleNodes.length} 个节点 · 当前节点视角基于现有产业链节点数据</small>
        </div>
        <div className="chain-graph-actions">
          <button
            className="chain-graph-action"
            type="button"
            disabled={graphScope === 'global'}
            onClick={() => selectScope('global')}
          >
            全局视角
          </button>
          <button
            className="chain-graph-action"
            type="button"
            disabled={!parentNode}
            onClick={selectParent}
          >
            返回上级
          </button>
        </div>
      </div>
      <div className="chain-graph-scope-nav" aria-label="产业链层级导航">
        <button
          className={graphScope === 'global' ? 'active' : ''}
          type="button"
          onClick={() => selectScope('global')}
        >
          全局产业链
        </button>
        <label>
          <span>一级子产业链</span>
          <select
            value={graphScope === 'subchain' ? scopeNodeId : ''}
            disabled={!subchainNodes.length}
            onChange={(event) => selectScope('subchain', event.target.value)}
          >
            <option value="">选择子产业链</option>
            {subchainNodes.map((item) => <option key={item.node_id} value={item.node_id}>{item.node_name}</option>)}
          </select>
        </label>
        <label>
          <span>当前节点视角</span>
          <select
            value={graphScope === 'node' ? scopeNodeId : ''}
            disabled={!selectableNodes.length}
            onChange={(event) => selectScope('node', event.target.value)}
          >
            <option value="">选择节点</option>
            {selectableNodes.map((item) => <option key={item.node_id} value={item.node_id}>{item.node_name}</option>)}
          </select>
        </label>
      </div>
      <div className="chain-graph-frame">
        <svg
          className="chain-graph-svg"
          viewBox={`0 0 ${width} ${height}`}
          style={{ width: `${width}px`, height: `${height}px` }}
          role="img"
          aria-label="产业链分层关系图谱"
        >
          <g className="chain-graph-lanes">
            {layers.map((layer, index) => (
              <g key={layer}>
                <rect
                  className="chain-graph-lane"
                  x={CHAIN_GRAPH_LEFT + index * CHAIN_GRAPH_LANE_WIDTH}
                  y="26"
                  width={CHAIN_GRAPH_LANE_WIDTH - CHAIN_GRAPH_LANE_INSET * 2}
                  height={height - 52}
                  rx="8"
                />
                <text
                  className="chain-graph-layer-label"
                  x={CHAIN_GRAPH_LEFT + index * CHAIN_GRAPH_LANE_WIDTH + CHAIN_GRAPH_LANE_WIDTH / 2}
                  y="51"
                  textAnchor="middle"
                >
                  {truncateGraphLabel(visibleNodes.find((item) => Number(item.layer) === layer)?.layer_name || `第 ${layer} 层`, 14)}
                </text>
              </g>
            ))}
          </g>
          <g className="chain-graph-edges" aria-hidden="true">
            {edges.map((item) => {
              const parent = positions.get(item.parent_node_id as string);
              const child = positions.get(item.node_id);
              if (!parent || !child) return null;
              const midX = (parent.x + child.x) / 2;
              return (
                <path
                  className="chain-graph-edge"
                  d={`M ${parent.x + 78} ${parent.y} C ${midX} ${parent.y}, ${midX} ${child.y}, ${child.x - 78} ${child.y}`}
                  key={`${item.parent_node_id}-${item.node_id}`}
                />
              );
            })}
          </g>
          <g className="chain-graph-nodes">
            {visibleNodes.map((item) => {
              const position = positions.get(item.node_id);
              if (!position) return null;
              const isSelected = selectedNodeId === item.node_id;
              const isFocused = scopeNodeId === item.node_id && graphScope !== 'global';
              const hasChildren = (childrenByParent.get(item.node_id) ?? []).length > 0;
              return (
                <g
                  className={`chain-graph-node${isSelected ? ' selected' : ''}${isFocused ? ' focused' : ''}`}
                  key={item.node_id}
                  role="button"
                  tabIndex={0}
                  aria-label={`${item.node_name}，评分 ${numberValue(item.total_score, 1)}`}
                  onClick={() => {
                    onSelect(item.node_id);
                    if (hasChildren && Number(item.layer) === 1) selectScope('subchain', item.node_id);
                    else if (hasChildren && Number(item.layer) > 0) selectScope('node', item.node_id);
                  }}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault();
                      onSelect(item.node_id);
                      if (hasChildren && Number(item.layer) === 1) selectScope('subchain', item.node_id);
                      else if (hasChildren && Number(item.layer) > 0) selectScope('node', item.node_id);
                    }
                  }}
                >
                  <rect x={position.x - 78} y={position.y - 28} width="156" height="56" rx="8" />
                  <text className="chain-graph-node-name" x={position.x} y={position.y - 7} textAnchor="middle">
                    {truncateGraphLabel(item.node_name)}
                  </text>
                  <text className="chain-graph-node-score" x={position.x} y={position.y + 18} textAnchor="middle">
                    {numberValue(item.total_score, 1)}{item.quality_status === 'partial' ? ' · 部分' : ''}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>
      </div>
    </div>
  );
}


export function ChainOpportunityPanel({
  domainId,
  opportunities,
  loading,
  error,
  selectedNodeId,
  onSelect,
}: {
  domainId: string;
  opportunities: ChainOpportunity[];
  loading: boolean;
  error: string | null;
  selectedNodeId: string;
  onSelect: (nodeId: string) => void;
}) {
  const [viewMode, setViewMode] = useState<'graph' | 'scores'>('graph');
  const selected = opportunities.find((item) => item.node_id === selectedNodeId) ?? opportunities[0] ?? null;
  const [factCoverage, setFactCoverage] = useState<FactCoverageSummary | null>(null);
  const [factCoverageLoading, setFactCoverageLoading] = useState(false);
  const [factCoverageError, setFactCoverageError] = useState<string | null>(null);
  const [showQuantDetail, setShowQuantDetail] = useState(false);
  const groups = useMemo(() => {
    const grouped = new Map<string, ChainOpportunity[]>();
    opportunities.forEach((item) => {
      const label = item.layer_name || `第 ${item.layer ?? '-'} 层`;
      grouped.set(label, [...(grouped.get(label) ?? []), item]);
    });
    return Array.from(grouped.entries());
  }, [opportunities]);
  useEffect(() => {
    if (!showQuantDetail || !domainId || !selected?.node_id) {
      setFactCoverage(null);
      return;
    }
    let active = true;
    setFactCoverageLoading(true);
    setFactCoverageError(null);
    fetchChainOpportunityFactCoverage(domainId, selected.node_id, selected.snapshot_date)
      .then((result) => {
        if (!active) return;
        if (!result.ok || !result.data) throw new Error(result.error || '读取关联个股事实覆盖失败');
        setFactCoverage(result.data.fact_coverage);
      })
      .catch((err: Error) => {
        if (active) {
          setFactCoverage(null);
          setFactCoverageError(err.message);
        }
      })
      .finally(() => {
        if (active) setFactCoverageLoading(false);
      });
    return () => { active = false; };
  }, [showQuantDetail, domainId, selected?.node_id, selected?.snapshot_date]);

  return (
    <section className="panel chain-opportunity-panel">
      <div className="panel-title split">
        <span>
          <Network size={18} />
          <h2>产业链机会评分</h2>
        </span>
        <span className="panel-title-note">节点级 · 可解释 · 允许部分数据</span>
      </div>
      <div className="chain-opportunity-view-switch" role="tablist" aria-label="产业链视图">
        <button
          className={viewMode === 'graph' ? 'active' : ''}
          type="button"
          role="tab"
          aria-selected={viewMode === 'graph'}
          onClick={() => setViewMode('graph')}
        >
          关系图谱
        </button>
        <button
          className={viewMode === 'scores' ? 'active' : ''}
          type="button"
          role="tab"
          aria-selected={viewMode === 'scores'}
          onClick={() => setViewMode('scores')}
        >
          节点评分
        </button>
      </div>
      <DataState loading={loading} error={error}>
        {!opportunities.length ? (
          <p className="muted">当前领域还没有可计算的产业链节点。</p>
        ) : (
          <div className="chain-opportunity-layout">
            <div className="chain-opportunity-map">
              {viewMode === 'graph' ? (
                <ChainGraphView opportunities={opportunities} selectedNodeId={selectedNodeId} onSelect={onSelect} />
              ) : (
                <>
              {groups.map(([layer, items]) => (
                <div className="chain-opportunity-layer" key={layer}>
                  <div className="chain-opportunity-layer-title">{layer}</div>
                  <div className="chain-opportunity-nodes">
                    {items.map((item) => (
                      <button
                        className={selected?.node_id === item.node_id ? 'chain-opportunity-node active' : 'chain-opportunity-node'}
                        key={item.node_id}
                        type="button"
                        onClick={() => onSelect(item.node_id)}
                      >
                        <span className="chain-opportunity-node-name">{item.node_name}</span>
                        <strong className="chain-opportunity-node-score">{numberValue(item.total_score, 1)}</strong>
                        {item.quality_status === 'partial' && <small className="chain-opportunity-node-quality">部分</small>}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
                </>
              )}
            </div>
            <div className="chain-opportunity-detail">
              {selected ? (
                <>
                  <div className="chain-opportunity-detail-head">
                    <div>
                      <span className="eyebrow">当前节点</span>
                      <h3>{selected.node_name}</h3>
                    </div>
                    <strong className="score-emphasis">{numberValue(selected.total_score, 1)}</strong>
                  </div>
                  <div className="chain-opportunity-meta">
                    <span>评级：{textValue(selected.rating)}</span>
                    <span>质量：{selected.quality_status === 'partial' ? '部分可用' : '通过'}</span>
                    <span>映射：{selected.a_share_tickers?.length ?? 0} 只</span>
                    <span>{scoreWeightMeta(selected)}</span>
                  </div>
                  <StandardObjectImpacts
                    domainId={domainId}
                    nodeId={selected.node_id}
                  />
                  <details className="node-quant-details" open={showQuantDetail}
                    onToggle={event => setShowQuantDetail(event.currentTarget.open)}><summary>量化因子与事实覆盖</summary>
                  <FactCoverageSummaryPanel summary={factCoverage} loading={factCoverageLoading} error={factCoverageError} />
                  <div className="chain-opportunity-factors">
                    {(selected.factors ?? []).map((factor) => (
                      <div className="chain-opportunity-factor" key={factor.factor_id}>
                        <div>
                          <strong>{textValue(factor.label, factor.factor_id)}</strong>
                          <small>{textValue(factor.source_field)}</small>
                        </div>
                        <span>{numberValue(factor.score, 1)}</span>
                        <em>{percentValue(Number(factor.weight ?? 0) * 100, 0)}</em>
                      </div>
                    ))}
                  </div>
                  {selected.quality_status === 'partial' && (
                    <p className="chain-opportunity-disclaimer">评分输入尚有缺项：{(selected.missing_items ?? []).join('、') || '请查看因子详情'}。</p>
                  )}
                  <p className="panel-copy">{textValue(selected.methodology, '评分由瓶颈、利润传导、价格弹性、替代空间和 A 股映射构成。')}</p>
                  </details>
                </>
              ) : (
                <p className="muted">选择节点查看评分依据。</p>
              )}
            </div>
          </div>
        )}
      </DataState>
    </section>
  );
}


export function ThemeScoreHistoryPanel({ history }: { history: ThemeScoreHistory | null }) {
  const snapshots = history?.snapshots ?? [];
  if (!snapshots.length) {
    return (
      <section className="theme-score-history-panel">
        <div className="theme-score-history-head">
          <span><LineChart size={16} /> <strong>主线评分趋势</strong></span>
        </div>
        <p className="muted">暂无已保存的动态评分。点击“计算并保存动态评分”后会产生日快照。</p>
      </section>
    );
  }
  const width = 720;
  const height = 250;
  const padding = { left: 36, right: 16, top: 18, bottom: 34 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const xFor = (index: number) => padding.left + (snapshots.length === 1 ? plotWidth / 2 : (index / (snapshots.length - 1)) * plotWidth);
  const yFor = (value: number | null) => value === null
    ? null
    : padding.top + (1 - Math.max(0, Math.min(100, value)) / 100) * plotHeight;
  const scoreFor = (snapshot: typeof snapshots[number], axis: 'mainline' | 'industrial_logic' | 'market_confirmation') => {
    const value = snapshot.score_axes?.[axis]?.score;
    if (value === null || value === undefined) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  };
  const series = {
    mainline: snapshots.map((snapshot, index) => ({
      x: xFor(index),
      y: yFor(scoreFor(snapshot, 'mainline')),
      score: scoreFor(snapshot, 'mainline'),
    })),
    industrial: snapshots.map((snapshot, index) => ({
      x: xFor(index),
      y: yFor(scoreFor(snapshot, 'industrial_logic')),
      score: scoreFor(snapshot, 'industrial_logic'),
    })),
    market: snapshots.map((snapshot, index) => ({
      x: xFor(index),
      y: yFor(scoreFor(snapshot, 'market_confirmation')),
      score: scoreFor(snapshot, 'market_confirmation'),
    })),
  };
  const latest = snapshots[snapshots.length - 1];
  const latestQuadrant = latest.quadrant;
  const quadrantLabels: Record<string, string> = {
    confirmed_mainline: '双高：主线确认',
    logic_ahead: '产业领先：等待市场确认',
    market_ahead: '市场先行：核验产业逻辑',
    weak: '双低：暂不优先',
    insufficient_data: '数据不足',
  };
  const quadrantCounts = snapshots.reduce<Record<string, number>>((counts, snapshot) => {
    const key = snapshot.quadrant?.key || 'insufficient_data';
    counts[key] = (counts[key] || 0) + 1;
    return counts;
  }, {});
  const threshold = latestQuadrant?.threshold ?? 60;
  const axisValue = (axis: 'mainline' | 'industrial_logic' | 'market_confirmation') => numberValue(scoreFor(latest, axis), 1);
  const renderPoints = (points: typeof series.mainline, className: string) => points.map((point, index) => (
    point.y === null ? null : <circle className={`theme-score-point ${className}`} key={`${snapshots[index].snapshot_id}-${className}`} cx={point.x} cy={point.y} r="3.5" />
  ));
  const renderQuadrantCount = (key: string) => (
    <div className={`theme-score-quadrant-count quadrant-${key}`} key={key}>
      <span>{quadrantLabels[key]}</span>
      <strong>{quadrantCounts[key] || 0}</strong>
    </div>
  );
  return (
    <section className="theme-score-history-panel">
      <div className="theme-score-history-head">
        <span><LineChart size={16} /> <strong>三轴评分趋势与主线象限</strong></span>
        <small>{snapshots.length} 个日快照 · 最新 {latest.snapshot_date}</small>
      </div>
      <div className="theme-score-history-legend">
        <span><i className="legend-line mainline" />综合主线 {axisValue('mainline')}</span>
        <span><i className="legend-line industrial" />产业链逻辑 {axisValue('industrial_logic')}</span>
        <span><i className="legend-line market" />市场验证 {axisValue('market_confirmation')}</span>
      </div>
      <svg className="theme-score-history-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="题材综合主线、产业链逻辑和市场验证历史趋势">
        <line className="theme-score-grid-line" x1={padding.left} y1={padding.top} x2={width - padding.right} y2={padding.top} />
        <line className="theme-score-grid-line" x1={padding.left} y1={padding.top + plotHeight / 2} x2={width - padding.right} y2={padding.top + plotHeight / 2} />
        <line className="theme-score-grid-line" x1={padding.left} y1={padding.top + plotHeight} x2={width - padding.right} y2={padding.top + plotHeight} />
        <text className="theme-score-axis-label" x="8" y={padding.top + 4}>100</text>
        <text className="theme-score-axis-label" x="16" y={padding.top + plotHeight / 2 + 4}>50</text>
        <text className="theme-score-axis-label" x="22" y={padding.top + plotHeight + 4}>0</text>
        <path className="theme-score-line mainline" d={chartPathWithGaps(series.mainline)} />
        <path className="theme-score-line industrial" d={chartPathWithGaps(series.industrial)} />
        <path className="theme-score-line market" d={chartPathWithGaps(series.market)} />
        {renderPoints(series.mainline, 'mainline')}
        {renderPoints(series.industrial, 'industrial')}
        {renderPoints(series.market, 'market')}
      </svg>
      <div className="theme-score-history-foot">
        <span>分数范围 0-100 · 象限分界线 {numberValue(threshold, 0)}</span>
        <span>评分版本 {latest.score_version}</span>
      </div>
      <div className="theme-score-history-analysis">
        <div className="theme-score-history-current">
          <span>最新判断</span>
          <strong className={`quadrant-badge quadrant-${latestQuadrant?.key || 'insufficient_data'}`}>
            {latestQuadrant?.label || '数据不足'}
          </strong>
          <small>产业链逻辑回答“为什么值得研究”，市场验证回答“市场是否正在确认”。</small>
        </div>
        <div className="theme-score-quadrant-grid">
          {renderQuadrantCount('confirmed_mainline')}
          {renderQuadrantCount('logic_ahead')}
          {renderQuadrantCount('market_ahead')}
          {renderQuadrantCount('weak')}
          {renderQuadrantCount('insufficient_data')}
        </div>
      </div>
      <details className="theme-score-history-rules">
        <summary>查看三轴与象限口径</summary>
        <p>综合主线分 = 产业链逻辑分 × 45% + 市场验证分 × 55%。两条子分均按历史快照原值展示，缺失时不补今天的数据。</p>
        <p>象限以 {numberValue(threshold, 0)} 分为中性线：双高代表主线确认；产业领先代表逻辑先行；市场先行需要回查产业逻辑；双低暂不优先。</p>
      </details>
    </section>
  );
}


export function ThemeStagePanel({ history }: { history: ThemeStageHistory | null }) {
  const snapshots = history?.snapshots ?? [];
  const latest = history?.latest ?? snapshots[snapshots.length - 1];
  const features = latest?.features ?? {};
  const quality = latest?.source_quality ?? {};
  const rules = Array.isArray(features.rules) ? features.rules as Array<Record<string, unknown>> : [];
  if (!latest) {
    return (
      <section className="theme-stage-panel">
        <div className="theme-stage-head"><span><Activity size={16} /> <strong>题材阶段</strong></span></div>
        <p className="muted">暂无阶段快照。运行“生成每日分析快照”后，这里显示阶段、趋势和判断依据。</p>
      </section>
    );
  }
  const stageClass = latest.stage_label === '主线' || latest.stage_label === '启动' || latest.stage_label === '高潮'
    ? 'positive'
    : latest.stage_label === '分歧' || latest.stage_label === '退潮' ? 'negative' : 'neutral';
  return (
    <section className="theme-stage-panel">
      <div className="theme-stage-head">
        <span><Activity size={16} /> <strong>题材阶段</strong></span>
        <small>{snapshots.length} 个日快照 · 规则 {latest.stage_version}</small>
      </div>
      <div className="theme-stage-summary">
        <span className={`theme-stage-badge ${stageClass}`}>{latest.stage_label}</span>
        <div><small>阶段分</small><strong>{numberValue(latest.stage_score, 1)}</strong></div>
        <div><small>置信度</small><strong>{numberValue(latest.confidence, 0)}%</strong></div>
        <div><small>最新日期</small><strong>{latest.snapshot_date}</strong></div>
      </div>
      <div className="theme-stage-factors">
        <div><span>5日评分变化</span><strong className={signedClass(features.momentum_5d)}>{numberValue(features.momentum_5d, 1)}</strong></div>
        <div><span>20日评分变化</span><strong className={signedClass(features.momentum_20d)}>{numberValue(features.momentum_20d, 1)}</strong></div>
        <div><span>7日催化净影响</span><strong className={signedClass(features.catalyst_net_7d)}>{numberValue(features.catalyst_net_7d, 1)}</strong></div>
        <div><span>数据状态</span><strong>{textValue(quality.quality_status, 'unknown')}</strong></div>
      </div>
      <div className="theme-stage-timeline">
        {snapshots.slice(-10).map((snapshot: ThemeStageSnapshot) => (
          <div className={snapshot.stage_changed ? 'theme-stage-timeline-row changed' : 'theme-stage-timeline-row'} key={snapshot.stage_snapshot_id}>
            <span>{snapshot.snapshot_date}</span>
            <strong>{snapshot.stage_label}</strong>
            <em>{numberValue(snapshot.stage_score, 1)}</em>
          </div>
        ))}
      </div>
      <details className="theme-stage-rules">
        <summary>查看阶段判定依据</summary>
        <div className="theme-stage-rule-list">
          {rules.map((rule, index) => (
            <div className={rule.status === 'hit' ? 'theme-stage-rule hit' : 'theme-stage-rule'} key={`${rule.rule_id}-${index}`}>
              <span>{rule.status === 'hit' ? '命中' : '未命中'}</span>
              <strong>{textValue(rule.label)}</strong>
              <small>{textValue(rule.threshold)}</small>
              <em>观测 {textValue(rule.observed)}</em>
            </div>
          ))}
        </div>
      </details>
    </section>
  );
}


export function ThemeDetailPanel({ domainId, detail, evidence, evidenceDetail, evidenceSaving, dynamicLoading, scoreHistory, stageHistory, researchSaving, researchEventDate, onResearchEventDateChange, onPickStock, onPersistEvidence, onRefreshDynamicScore, onCreateResearch, onOpenResearch, onOpenResearchEvent }: {
  domainId: string;
  detail: ThemeDetail | null;
  evidence: StockEvidenceData | null;
  evidenceDetail: ScoreEvidenceDetail | null;
  evidenceSaving: boolean;
  dynamicLoading: boolean;
  scoreHistory: ThemeScoreHistory | null;
  stageHistory: ThemeStageHistory | null;
  researchSaving: boolean;
  researchEventDate: string;
  onResearchEventDateChange: (value: string) => void;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
  onPersistEvidence: () => void;
  onRefreshDynamicScore: () => void;
  onCreateResearch: () => void;
  onOpenResearch: () => void;
  onOpenResearchEvent: (researchEventId: string, context?: { domainId?: string; themeId?: string; snapshotDate?: string }) => void;
}) {
  const theme = detail?.theme;
  const hasMainlineScore = Boolean(theme?.mainline_score);
  const hasBottleneckScore = Boolean(theme?.bottleneck_score);
  return (
    <article className="panel theme-detail-panel">
      <div className="panel-title split">
        <span>
          <SlidersHorizontal size={18} />
          <h2>题材详情</h2>
          <span className="score-chip">综合主线 {numberValue(theme?.mainline_score?.total_score, 1)}</span>
          {theme?.industrial_logic_score && <span className="score-chip industrial">产业逻辑 {numberValue(theme.industrial_logic_score.total_score, 1)}</span>}
          {theme?.market_confirmation_score && <span className="score-chip market">市场验证 {numberValue(theme.market_confirmation_score.total_score, 1)}</span>}
        </span>
        <div className="action-row">
          <label className="date-action">
            <span>事件日期</span>
            <input
              type="date"
              value={researchEventDate}
              max={todayDateValue()}
              onChange={(event) => onResearchEventDateChange(event.target.value)}
            />
          </label>
          <button type="button" disabled={!theme || dynamicLoading} onClick={onRefreshDynamicScore}>
            <RefreshCw size={15} />
            {dynamicLoading ? '更新中' : '重新计算评分'}
          </button>
          <button type="button" disabled={!theme?.bottleneck_score || evidenceSaving} onClick={onPersistEvidence}>
            <Database size={15} />
            {evidenceSaving ? '保存中' : '保存瓶颈证据'}
          </button>
          <button type="button" disabled={!theme || !theme.stocks.length || researchSaving} onClick={onCreateResearch}>
            <CalendarClock size={15} />
            {researchSaving ? '推送中' : '推送研究'}
          </button>
          <button type="button" disabled={!theme} onClick={onOpenResearch}>
            <CalendarClock size={15} />
            查看信号复盘
          </button>
        </div>
      </div>
      {!theme ? (
        <p className="muted">请选择一个题材节点</p>
      ) : (
        <>
          <h3>{theme.theme_name}</h3>
          <p className="panel-copy">{theme.description || '暂无说明'}</p>
          <ThemePreviewChatPanel domainId={domainId} themeId={theme.theme_id} themeName={theme.theme_name} />
          <div className="path-line">
            {(detail?.parent_path ?? []).map((node, index) => (
              <React.Fragment key={`${node.node_id}-${index}`}>
                <span>{textValue(node.name)}</span>
                <ChevronRight size={14} />
              </React.Fragment>
            ))}
            <strong>{theme.theme_name}</strong>
          </div>
          <div className="stock-chip-list">
            {theme.stocks.map((stock) => (
              <button key={stock.stock_code} type="button" onClick={() => onPickStock(stock.stock_code)}>
                {stock.stock_code} {stock.stock_name ?? ''}
              </button>
            ))}
          </div>
          <FactCoverageSummaryPanel summary={theme.fact_coverage} title="关联个股事实覆盖" />
          <ThemeFactScoreSummaryPanel summary={theme.fact_score_summary} />
          {!hasMainlineScore && !hasBottleneckScore && <p className="muted score-missing-note">当前题材没有可用评分，请先检查产业链配置和题材评分快照。</p>}
          {hasMainlineScore && (
            <details className="theme-score-explanation" open>
              <summary>主线评分口径与证据</summary>
              <div className="theme-score-explanation-body">
                <div className="theme-score-explanation-meta">
                  <span>版本 {textValue(theme.mainline_score?.score_version, '未标注')}</span>
                  <span>质量 {textValue(theme.mainline_score?.quality_status, textValue(theme.mainline_score?.source_quality?.quality_status, 'unknown'))}</span>
                  <span>{scoreWeightMeta(theme.mainline_score)}</span>
                  {theme.mainline_score?.as_of && <span>截至 {theme.mainline_score.as_of}</span>}
                </div>
                {theme.mainline_score?.formula && <p><b>计算式：</b>{theme.mainline_score.formula}</p>}
                {theme.mainline_score?.methodology && <p><b>方法：</b>{theme.mainline_score.methodology}</p>}
                {!!theme.mainline_score?.missing_items?.length && <p className="theme-score-missing">缺失因子：{theme.mainline_score.missing_items.join('、')}</p>}
              </div>
            </details>
          )}
          <ThemeScoreComponentPanel title="产业链逻辑分：为什么值得研究" score={theme.industrial_logic_score} />
          <ThemeScoreComponentPanel title="市场验证分：市场是否正在确认" score={theme.market_confirmation_score} />
          <div className="theme-score-subsection">
            <h4>综合主线分组成</h4>
            <FactorTable factors={theme.mainline_score?.factors ?? []} compact />
          </div>
          <div className="theme-score-subsection">
            <h4>底层瓶颈评分明细</h4>
            <FactorTable factors={theme.bottleneck_score?.factors ?? []} />
          </div>
           <ThemeScoreHistoryPanel history={scoreHistory} />
           <ThemeReviewContextPanel
             context={detail?.review_context}
             onOpenResearchEvent={onOpenResearchEvent}
             onPickStock={onPickStock}
           />
           <ThemeStagePanel history={stageHistory} />
          <EvidencePanel
            summary={evidence}
            detail={evidenceDetail}
            title="瓶颈证据明细"
            emptyText="保存瓶颈证据后可查看每个因子的来源与贡献。"
          />
        </>
      )}
    </article>
  );
}

