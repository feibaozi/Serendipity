import { lazy, Suspense, useState } from 'react';
import { BookmarkPlus, ExternalLink, LineChart, Play, RefreshCw, ShieldCheck } from 'lucide-react';
import {
  upsertWorkspaceWatchlistItem,
  type ChainHeatmapNode,
  type ChainOpportunity,
  type ScoreEvidenceDetail,
  type StockEvidenceData,
  type ThemeDetail,
  type ThemeScoreHistory,
  type ThemeStageHistory,
  type ThemeSummary,
} from '../../api/client';
import { EvidencePanel } from '../../components/EvidencePanel';
import { StandardTargetImpacts } from '../../components/StandardTargetImpacts';
import { DataAuditBadge, SlideOverDrawer, FluidTabs, toast } from '../../components/ui';
import { numberValue, textValue } from '../../utils/display';
import { compactNumber } from '../shell/navigation';
import { ThemeFactScoreSummaryPanel } from './ThemeRankPanel';

const ResearchNoteAndSignalsCard = lazy(() => import('../../components/research/ResearchNoteAndSignalsCard'));
const PeerCompsTable = lazy(() => import('../../components/research/PeerCompsTable'));

export function ThemeScoreHistoryPanel({ history }: { history: ThemeScoreHistory | null }) {
  const snaps = history?.snapshots ?? [];
  if (!snaps.length) {
    return (
      <div className="p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/50 text-xs text-[var(--muted)]">
        暂无题材分数历史快照。点击顶部「刷新领域快照（0 LLM）」即可生成近 30 日曲线。
      </div>
    );
  }

  const width = 520;
  const height = 150;
  const padX = 28;
  const padY = 16;
  const innerW = width - padX * 2;
  const innerH = height - padY * 2;

  const scores = snaps.map((s) => Number(s.total_score ?? 50));
  const minVal = Math.max(0, Math.floor(Math.min(...scores) - 5));
  const maxVal = Math.min(100, Math.ceil(Math.max(...scores) + 5));
  const span = Math.max(10, maxVal - minVal);

  const toX = (i: number) =>
    snaps.length === 1 ? padX + innerW / 2 : padX + (i / (snaps.length - 1)) * innerW;
  const toY = (val: number) => padY + innerH - ((val - minVal) / span) * innerH;

  const linePath = snaps
    .map((s, i) => `${i === 0 ? 'M' : 'L'} ${toX(i).toFixed(1)} ${toY(Number(s.total_score ?? 50)).toFixed(1)}`)
    .join(' ');
  const areaPath = `${linePath} L ${toX(snaps.length - 1).toFixed(1)} ${(padY + innerH).toFixed(1)} L ${toX(0).toFixed(1)} ${(padY + innerH).toFixed(1)} Z`;

  const latest = snaps[snaps.length - 1];
  const first = snaps[0];

  return (
    <div className="p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/40 space-y-2" data-testid="theme-score-history-svg">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-1.5 font-semibold text-[var(--text)]">
          <LineChart size={14} />
          <span>题材主线分趋势（{snaps.length} 期 · {history?.scope_status || 'qdc_native'}）</span>
        </div>
        <span className="text-[var(--muted)] tabular-nums">
          {first.snapshot_date} → {latest.snapshot_date} · 最新 <strong>{numberValue(latest.total_score, 1)}</strong>
        </span>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-36 overflow-visible"
        role="img"
        aria-label="题材主线分历史趋势折线图"
      >
        <defs>
          <linearGradient id="themeScoreAreaGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.28" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {[0, 0.5, 1].map((ratio) => {
          const y = padY + innerH * ratio;
          const labelVal = (maxVal - span * ratio).toFixed(0);
          return (
            <g key={ratio}>
              <line x1={padX} y1={y} x2={width - padX} y2={y} stroke="var(--border)" strokeDasharray="3 3" />
              <text x={4} y={y + 4} fontSize="10" fill="var(--muted)">{labelVal}</text>
            </g>
          );
        })}
        <path d={areaPath} fill="url(#themeScoreAreaGrad)" />
        <path d={linePath} fill="none" stroke="var(--accent)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        {snaps.map((s, i) => (
          <circle
            key={s.snapshot_id}
            cx={toX(i)}
            cy={toY(Number(s.total_score ?? 50))}
            r={i === snaps.length - 1 ? 3.5 : 2}
            fill="var(--accent)"
          >
            <title>{`${s.snapshot_date}: ${numberValue(s.total_score, 1)}`}</title>
          </circle>
        ))}
      </svg>
    </div>
  );
}

export function ThemeStagePanel({ history }: { history: ThemeStageHistory | null }) {
  const latest = history?.latest ?? history?.snapshots?.[history.snapshots.length - 1] ?? null;
  if (!latest) return null;
  const features = (latest.features ?? {}) as Record<string, unknown>;
  const sq = (latest.source_quality ?? {}) as Record<string, unknown>;
  return (
    <div className="p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/40 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-semibold text-[var(--text)]">阶段状态演化</span>
        <div className="flex items-center gap-1.5">
          <span className="px-2 py-0.5 rounded bg-[var(--accent)]/15 text-[var(--accent)] font-semibold">
            {latest.stage_label}
          </span>
          <span className="text-[var(--muted)]">
            阶段分 {numberValue(latest.stage_score, 1)} · 置信度 {numberValue(latest.confidence, 0)}%
          </span>
        </div>
      </div>
      <div className="flex flex-wrap gap-3 text-xs text-[var(--muted)] tabular-nums">
        <span>5D 动量 <strong>{features.momentum_5d !== null && features.momentum_5d !== undefined ? numberValue(features.momentum_5d, 2) : '—'}</strong></span>
        <span>20D 动量 <strong>{features.momentum_20d !== null && features.momentum_20d !== undefined ? numberValue(features.momentum_20d, 2) : '—'}</strong></span>
        <span>状态 <strong>{textValue(sq.quality_state, 'unknown')}</strong></span>
        <span>历史期数 <strong>{history?.snapshot_count ?? 0}</strong></span>
      </div>
    </div>
  );
}

export function ThemeDetailPanel({
  domainId,
  detail,
  opportunity,
  heatmapNode,
  themes,
  evidence,
  evidenceDetail,
  evidenceSaving,
  dynamicLoading,
  scoreHistory,
  stageHistory,
  researchSaving,
  researchEventDate,
  onResearchEventDateChange,
  onPickStock,
  onPersistEvidence,
  onRefreshDynamicScore,
  onCreateResearch,
  onOpenResearch,
}: {
  domainId: string;
  detail: ThemeDetail | null;
  opportunity?: ChainOpportunity | null;
  heatmapNode?: ChainHeatmapNode | null;
  themes?: ThemeSummary[];
  evidence?: StockEvidenceData | null;
  evidenceDetail?: ScoreEvidenceDetail | null;
  evidenceSaving?: boolean;
  dynamicLoading?: boolean;
  scoreHistory: ThemeScoreHistory | null;
  stageHistory: ThemeStageHistory | null;
  researchSaving?: boolean;
  researchEventDate?: string;
  onResearchEventDateChange?: (value: string) => void;
  onPickStock: (symbol: string) => void;
  onPersistEvidence?: () => void;
  onRefreshDynamicScore?: () => void;
  onCreateResearch?: () => void;
  onOpenResearch?: () => void;
  onOpenResearchEvent?: (eventId: string) => void;
}) {
  const [watchlistBusy, setWatchlistBusy] = useState(false);
  const [drawerTab, setDrawerTab] = useState<'overview' | 'peer_comps'>('overview');

  const theme = detail?.theme ?? null;
  if (!theme) {
    return <p className="muted">请选择产业链节点或题材查看详情。</p>;
  }

  const mappedStocks = theme.stocks ?? [];

  async function batchAddToWatchlist() {
    if (!mappedStocks.length || watchlistBusy) return;
    setWatchlistBusy(true);
    let added = 0;
    try {
      for (const stock of mappedStocks.slice(0, 10)) {
        const res = await upsertWorkspaceWatchlistItem({
          stock_code: stock.stock_code,
          stock_name: stock.stock_name || stock.stock_code,
          group_name: `${domainId}:${theme?.theme_name || theme?.theme_id}`.slice(0, 40),
          note: `从领域作战图一键加入（${domainId}）`,
        });
        if (res.ok) added += 1;
      }
      toast.success(`已批量加入个人自选池 ${added} 只标的`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '加入自选池失败');
    } finally {
      setWatchlistBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border)]">
        <FluidTabs<'overview' | 'peer_comps'>
          size="sm"
          layoutId={`node-drawer-tab-${domainId}-${theme.theme_id}`}
          ariaLabel="节点抽屉视图切换"
          value={drawerTab}
          onChange={setDrawerTab}
          options={[
            { id: 'overview', label: '节点深度解析' },
            { id: 'peer_comps', label: `同行横向对比 (${mappedStocks.length})` },
          ]}
        />
        <DataAuditBadge
          source="领域产业链配置 (stock_weights 纯度) + qdc_market.sqlite + rev=4 对象图谱"
          timeMode="最新交易日快照与结构化边传导时滞口径（ADR-01）"
          missingPolicy="无 A 股映射节点如实空态，缺项不补零（ADR-02）"
        />
      </div>

      {drawerTab === 'peer_comps' ? (
        <Suspense fallback={<div className="data-state">正在加载同行可比横向对比表…</div>}>
          <PeerCompsTable
            domainId={domainId}
            nodeId={theme.theme_id}
            onPickStock={onPickStock}
          />
        </Suspense>
      ) : (
        <>
      <div className="flex flex-wrap items-center gap-2">
        {onCreateResearch && (
          <div className="inline-flex items-center gap-1.5">
            {onResearchEventDateChange && (
              <input
                type="date"
                aria-label="研究事件日期"
                className="text-xs rounded border border-[var(--border)] bg-[var(--surface-2)] px-2 py-1 text-[var(--text)]"
                value={researchEventDate || ''}
                onChange={(e) => onResearchEventDateChange(e.target.value)}
              />
            )}
            <button
              type="button"
              className="quiet-button inline-flex items-center gap-1"
              disabled={researchSaving}
              onClick={onCreateResearch}
            >
              <Play size={13} />
              <span>{researchSaving ? '推送中…' : '推送研究事件'}</span>
            </button>
          </div>
        )}
        <button
          type="button"
          className="quiet-button inline-flex items-center gap-1"
          disabled={!mappedStocks.length || watchlistBusy}
          onClick={batchAddToWatchlist}
        >
          <BookmarkPlus size={13} />
          <span>{watchlistBusy ? '加入中…' : '批量加入自选池'}</span>
        </button>
        <a
          href={`/?view=backtest&domain_id=${encodeURIComponent(domainId)}&theme_id=${encodeURIComponent(theme.theme_id)}`}
          className="quiet-button inline-flex items-center gap-1"
        >
          <ExternalLink size={13} />
          <span>导入题材快检</span>
        </a>
        {onRefreshDynamicScore && (
          <button
            type="button"
            className="quiet-button inline-flex items-center gap-1"
            disabled={dynamicLoading}
            onClick={onRefreshDynamicScore}
          >
            <RefreshCw size={13} className={dynamicLoading ? 'animate-spin' : ''} />
            <span>更新动态分</span>
          </button>
        )}
        {onOpenResearch && (
          <button type="button" className="quiet-button" onClick={onOpenResearch}>
            查看研究跟踪
          </button>
        )}
      </div>

      {theme.description && <p className="text-xs text-[var(--muted)] leading-relaxed">{theme.description}</p>}

      <Suspense fallback={null}>
        <ResearchNoteAndSignalsCard
          subjectType="chain_node"
          subjectKey={`${domainId}::${theme.theme_id}`}
          subjectTitle={theme.theme_name || theme.theme_id}
          obsidianKind="theme"
          domainId={domainId}
          symbols={mappedStocks.map((s) => s.stock_code)}
          compact
        />
      </Suspense>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        <div className="p-2.5 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/50">
          <div className="text-[11px] text-[var(--muted)]">综合主线分</div>
          <div className="text-lg font-bold tabular-nums">{numberValue(theme.mainline_score?.total_score, 1)}</div>
        </div>
        <div className="p-2.5 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/50">
          <div className="text-[11px] text-[var(--muted)]">产业链逻辑分</div>
          <div className="text-lg font-bold tabular-nums">{numberValue(theme.industrial_logic_score?.total_score, 1)}</div>
        </div>
        <div className="p-2.5 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/50">
          <div className="text-[11px] text-[var(--muted)]">瓶颈分</div>
          <div className="text-lg font-bold tabular-nums">{numberValue(theme.bottleneck_score?.total_score, 1)}</div>
        </div>
        <div className="p-2.5 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/50">
          <div className="text-[11px] text-[var(--muted)]">产业链机会分</div>
          <div className="text-lg font-bold tabular-nums">{numberValue(opportunity?.total_score, 1)}</div>
        </div>
      </div>

      {opportunity?.factors && opportunity.factors.length > 0 && (
        <div className="p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/30 space-y-2">
          <div className="text-xs font-semibold text-[var(--text)]">产业链机会五维拆解</div>
          <div className="space-y-1.5">
            {opportunity.factors.map((f) => (
              <div key={f.factor_id} className="space-y-0.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-[var(--text)]">{f.label}</span>
                  <span className="tabular-nums text-[var(--muted)]">
                    {numberValue(f.score, 1)} × {(Number(f.weight ?? 0) * 100).toFixed(0)}%
                  </span>
                </div>
                <div className="h-1.5 w-full rounded bg-[var(--surface-2)] overflow-hidden">
                  <div
                    className="h-full rounded bg-[var(--accent)]"
                    style={{ width: `${Math.max(0, Math.min(100, Number(f.score ?? 0)))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <ThemeScoreHistoryPanel history={scoreHistory} />
      <ThemeStagePanel history={stageHistory} />

      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <strong className="text-xs text-[var(--text)]">
            节点映射 A 股（{mappedStocks.length} 只）
          </strong>
          {heatmapNode && (
            <span className="text-[11px] text-[var(--muted)] tabular-nums">
              1D 中位 {heatmapNode.pct_1d_median !== null ? `${heatmapNode.pct_1d_median > 0 ? '+' : ''}${heatmapNode.pct_1d_median.toFixed(2)}%` : '—'}
              {heatmapNode.weighted_pct_1d !== null && heatmapNode.weighted_pct_1d !== undefined
                ? ` · 纯度加权 ${heatmapNode.weighted_pct_1d > 0 ? '+' : ''}${heatmapNode.weighted_pct_1d.toFixed(2)}%`
                : ''}
              {' · '}主力1D {heatmapNode.main_net_1d_yuan !== null ? compactNumber(heatmapNode.main_net_1d_yuan) : '—'}
            </span>
          )}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
          {mappedStocks.map((stock) => {
            const leader = heatmapNode?.top_leaders.find((l) => l.code6 === stock.stock_code);
            const tierLabel =
              leader?.exposure_tier === 'partial'
                ? '兼营'
                : leader?.exposure_tier === 'concept'
                  ? '概念'
                  : leader?.exposure_tier === 'core'
                    ? '核心'
                    : null;
            return (
              <button
                key={stock.stock_code}
                type="button"
                onClick={() => onPickStock(stock.stock_code)}
                className="flex items-center justify-between px-2.5 py-2 rounded-md border border-[var(--border)] bg-[var(--surface-2)]/50 hover:border-[var(--accent)] text-left text-xs transition-colors"
              >
                <span className="flex items-center gap-1.5 min-w-0">
                  <strong className="text-[var(--text)] truncate">{stock.stock_name || stock.stock_code}</strong>
                  <span className="text-[var(--muted)] shrink-0">{stock.stock_code}</span>
                  {tierLabel && (
                    <span className="px-1 py-0.2 rounded text-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--muted)] shrink-0">
                      {tierLabel}
                      {leader?.exposure_weight !== undefined ? ` ${leader.exposure_weight.toFixed(2)}` : ''}
                    </span>
                  )}
                </span>
                {leader && leader.pct_1d !== null ? (
                  <span className={`font-semibold tabular-nums shrink-0 ${leader.pct_1d > 0 ? 'text-rose-500' : leader.pct_1d < 0 ? 'text-emerald-600' : 'text-[var(--muted)]'}`}>
                    {leader.pct_1d > 0 ? '+' : ''}{leader.pct_1d.toFixed(2)}%
                  </span>
                ) : (
                  <span className="text-[var(--muted)] shrink-0">查看个股 →</span>
                )}
              </button>
            );
          })}
          {!mappedStocks.length && <p className="muted text-xs">当前节点暂无 A 股映射。</p>}
        </div>
      </div>

      <ThemeFactScoreSummaryPanel summary={theme.fact_score_summary} />

      {themes && (
        <StandardTargetImpacts
          targetType="theme"
          targetId={theme.theme_id}
          domainId={domainId}
          themes={themes}
          onPickStock={onPickStock}
        />
      )}

      {onPersistEvidence && (
        <div className="pt-2 border-t border-[var(--border)] space-y-2">
          <button
            type="button"
            className="quiet-button inline-flex items-center gap-1 text-xs"
            disabled={evidenceSaving}
            onClick={onPersistEvidence}
          >
            <ShieldCheck size={13} />
            <span>{evidenceSaving ? '留证中…' : '保存瓶颈评分证据'}</span>
          </button>
          {(evidence || evidenceDetail) && (
            <EvidencePanel
              title="瓶颈评分证据"
              summary={evidence ?? null}
              detail={evidenceDetail ?? null}
              emptyText="暂无瓶颈评分证据"
            />
          )}
        </div>
      )}
        </>
      )}
    </div>
  );
}

export function DomainNodeDetailDrawer({
  open,
  onClose,
  domainId,
  detail,
  opportunity,
  heatmapNode,
  themes,
  loading,
  error,
  evidence,
  evidenceDetail,
  evidenceSaving,
  dynamicLoading,
  scoreHistory,
  stageHistory,
  researchSaving,
  researchEventDate,
  onResearchEventDateChange,
  onPickStock,
  onPersistEvidence,
  onRefreshDynamicScore,
  onCreateResearch,
  onOpenResearch,
  onOpenResearchEvent,
}: {
  open: boolean;
  onClose: () => void;
  domainId: string;
  detail: ThemeDetail | null;
  opportunity?: ChainOpportunity | null;
  heatmapNode?: ChainHeatmapNode | null;
  themes: ThemeSummary[];
  loading: boolean;
  error: string | null;
  evidence: StockEvidenceData | null;
  evidenceDetail: ScoreEvidenceDetail | null;
  evidenceSaving: boolean;
  dynamicLoading: boolean;
  scoreHistory: ThemeScoreHistory | null;
  stageHistory: ThemeStageHistory | null;
  researchSaving: boolean;
  researchEventDate: string;
  onResearchEventDateChange: (value: string) => void;
  onPickStock: (symbol: string) => void;
  onPersistEvidence: () => void;
  onRefreshDynamicScore: () => void;
  onCreateResearch: () => void;
  onOpenResearch: () => void;
  onOpenResearchEvent: (eventId: string) => void;
}) {
  const title = detail?.theme?.theme_name || heatmapNode?.node_name || opportunity?.node_name || '节点深度解析';
  const subtitle = `${domainId} · Layer ${detail?.theme?.layer ?? heatmapNode?.layer ?? '-'}`;

  return (
    <SlideOverDrawer
      open={open}
      onClose={onClose}
      title={title}
      subtitle={subtitle}
      widthClassName="w-full max-w-[840px]"
    >
      {loading ? (
        <div className="data-state">加载节点详情与历史曲线中…</div>
      ) : error ? (
        <div className="data-state data-state-error">{error}</div>
      ) : (
        <ThemeDetailPanel
          domainId={domainId}
          detail={detail}
          opportunity={opportunity}
          heatmapNode={heatmapNode}
          themes={themes}
          evidence={evidence}
          evidenceDetail={evidenceDetail}
          evidenceSaving={evidenceSaving}
          dynamicLoading={dynamicLoading}
          scoreHistory={scoreHistory}
          stageHistory={stageHistory}
          researchSaving={researchSaving}
          researchEventDate={researchEventDate}
          onResearchEventDateChange={onResearchEventDateChange}
          onPickStock={onPickStock}
          onPersistEvidence={onPersistEvidence}
          onRefreshDynamicScore={onRefreshDynamicScore}
          onCreateResearch={onCreateResearch}
          onOpenResearch={onOpenResearch}
          onOpenResearchEvent={onOpenResearchEvent}
        />
      )}
    </SlideOverDrawer>
  );
}
