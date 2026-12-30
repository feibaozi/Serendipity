import { useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Eye,
  FileClock,
  FilePlus2,
  Flame,
  GitCompareArrows,
  LineChart,
  ListChecks,
  MessageSquareText,
  Network,
  ShieldAlert,
  Sparkles,
  Target,
} from 'lucide-react';
import {
  createQdcBoardCandidate,
  fetchQdcSectorRotation,
  type CrossDomainPulseData,
  type DailyBriefCatalyst,
  type DailyBriefComment,
  type DailyBriefExplanationAction,
  type DailyBriefOpportunity,
  type DailyBriefOpportunityChange,
  type DailyBriefTheme,
  type DailyBriefThemeChange,
  type DailyResearchBrief,
  type MarketPulseData,
  type QdcSectorRotationData,
  type QdcSectorRotationItem,
  type ResearchEventPreview,
} from '../../api/client';
import { ThemeReviewContextPanel } from '../../components/ThemeReviewContextPanel';
import { Accordion, AccordionItem, DataAuditBadge, FluidTabs, toast } from '../../components/ui';
import { compactNumber } from '../shell/navigation';
import { buildBacktestBasketUrl } from '../shell/researchActionBus';

export interface WorkspaceDeepAccordionsProps {
  brief: DailyResearchBrief | null;
  tradeDate: string;
  domainName?: string;
  selectedDomain: string;
  onSelectDomain?: (domainId: string) => void;
  crossDomainPulse: CrossDomainPulseData | null;
  crossDomainLoading: boolean;
  crossDomainError: string | null;
  marketPulse: MarketPulseData | null;
  marketPulseLoading: boolean;
  deepLinkAccordionIds: string[];
  publicEnvironmentSlot: ReactNode;
  legacyBriefSlot?: ReactNode;
  stylesSlot?: ReactNode;
  regimeLabel?: string;
  comment: DailyBriefComment | null;
  commentLoading: boolean;
  commentError: string | null;
  researchSaving: boolean;
  researchPreview: ResearchEventPreview | null;
  researchPreviewLoading: boolean;
  researchPreviewError: string | null;
  onGenerateComment: () => void;
  onPickStock: (
    stockCode: string,
    context?: { domainId?: string; themeId?: string; snapshotDate?: string; actionLabel?: string },
  ) => void;
  onOpenTheme: (theme: DailyBriefTheme | DailyBriefThemeChange) => void;
  onOpenChainNode: (item: DailyBriefOpportunity | DailyBriefOpportunityChange) => void;
  onOpenCatalyst: (event: DailyBriefCatalyst) => void;
  onOpenSignalReview: (filters: {
    domainId?: string;
    themeId?: string;
    actionLabel?: string;
    horizonDays?: number;
  }) => void;
  onOpenExplanationAction: (action: DailyBriefExplanationAction) => void;
  onPreviewResearchFromBrief: () => void;
  onCreateResearchFromBrief: () => void;
  onOpenResearchEvent: (
    researchEventId: string,
    context?: { domainId?: string; themeId?: string; snapshotDate?: string },
  ) => void;
  onOpenDomainMonitor: () => void;
  onOpenDiscovery: () => void;
  onQuickInspectSector: (board: QdcSectorRotationItem, scopeNote?: string) => void;
  onTopSectorsReady?: (items: QdcSectorRotationItem[]) => void;
}

type RotationSliceKey = 'ret_1d_top' | 'ret_5d_top' | 'mainflow_top' | 'ret_1d_bottom';

const statusLabels: Record<string, string> = {
  passed: '输入完整',
  partial: '部分可用',
  blocked: '存在阻断',
  missing: '无可用数据',
  unavailable: '暂不可用',
};

const directionLabels: Record<string, string> = {
  positive: '正向',
  neutral: '中性',
  negative: '负向',
  risk: '风险',
};

function score(value: unknown): string {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(1) : '-';
}

function count(value: unknown): string {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString('zh-CN') : '-';
}

function delta(value: unknown): string {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return '-';
  return `${parsed > 0 ? '+' : ''}${parsed.toFixed(1)}`;
}

function fmtSignedPct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '--';
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}%`;
}

function pctColor(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return 'var(--fg-muted)';
  if (value > 0) return 'var(--up)';
  if (value < 0) return 'var(--down)';
  return 'var(--fg-secondary)';
}

function sourceType(metadata: Record<string, unknown>): string {
  const context = metadata.source_context;
  if (context && typeof context === 'object' && !Array.isArray(context)) {
    const value = (context as Record<string, unknown>).source_type;
    if (value) return String(value);
  }
  return metadata.source_type ? String(metadata.source_type) : 'theme_push';
}

function evidenceValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '-';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

export default function WorkspaceDeepAccordions({
  brief,
  tradeDate,
  domainName,
  selectedDomain,
  onSelectDomain,
  crossDomainPulse,
  crossDomainLoading,
  crossDomainError,
  deepLinkAccordionIds,
  publicEnvironmentSlot,
  legacyBriefSlot,
  stylesSlot,
  regimeLabel,
  comment,
  commentLoading,
  commentError,
  researchSaving,
  researchPreview,
  researchPreviewLoading,
  researchPreviewError,
  onGenerateComment,
  onPickStock,
  onOpenTheme,
  onOpenChainNode,
  onOpenExplanationAction,
  onPreviewResearchFromBrief,
  onCreateResearchFromBrief,
  onOpenResearchEvent,
  onOpenDomainMonitor,
  onOpenDiscovery,
  onQuickInspectSector,
  onTopSectorsReady,
}: WorkspaceDeepAccordionsProps) {
  const [rotationData, setRotationData] = useState<QdcSectorRotationData | null>(null);
  const [rotationLoading, setRotationLoading] = useState<boolean>(false);
  const [rotationError, setRotationError] = useState<string | null>(null);
  const [rotationSlice, setRotationSlice] = useState<RotationSliceKey>('ret_1d_top');
  const [creatingCandidateCode, setCreatingCandidateCode] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setRotationLoading(true);
    setRotationError(null);
    fetchQdcSectorRotation({
      tradeDate: tradeDate || undefined,
      sectorType: 'all',
      limit: 200,
      sortBy: 'ret_1d',
    })
      .then((res) => {
        if (!active) return;
        if (!res.ok || !res.data) {
          throw new Error(res.error || '读取东财板块多周期轮动失败');
        }
        setRotationData(res.data);
        if (onTopSectorsReady) {
          const sortedTop = [...res.data.items]
            .filter((item) => item.ret_1d != null)
            .sort((a, b) => (b.ret_1d ?? -999) - (a.ret_1d ?? -999))
            .slice(0, 5);
          onTopSectorsReady(sortedTop);
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setRotationError(err instanceof Error ? err.message : '读取东财板块轮动失败');
      })
      .finally(() => {
        if (active) setRotationLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tradeDate]);

  const slicedBoards = useMemo<QdcSectorRotationItem[]>(() => {
    const items = rotationData?.items ?? [];
    if (!items.length) return [];
    const copy = [...items];
    if (rotationSlice === 'ret_1d_top') {
      return copy
        .filter((i) => i.ret_1d != null)
        .sort((a, b) => (b.ret_1d ?? -999) - (a.ret_1d ?? -999))
        .slice(0, 8);
    }
    if (rotationSlice === 'ret_5d_top') {
      return copy
        .filter((i) => i.ret_5d != null)
        .sort((a, b) => (b.ret_5d ?? -999) - (a.ret_5d ?? -999))
        .slice(0, 8);
    }
    if (rotationSlice === 'mainflow_top') {
      return copy
        .filter((i) => i.main_net_amount_1d != null)
        .sort((a, b) => (b.main_net_amount_1d ?? -Infinity) - (a.main_net_amount_1d ?? -Infinity))
        .slice(0, 8);
    }
    return copy
      .filter((i) => i.ret_1d != null)
      .sort((a, b) => (a.ret_1d ?? 999) - (b.ret_1d ?? 999))
      .slice(0, 8);
  }, [rotationData?.items, rotationSlice]);

  async function handleCreateCandidate(board: QdcSectorRotationItem) {
    const targetDay = board.trade_date || rotationData?.trade_date || tradeDate;
    if (!targetDay) return;
    setCreatingCandidateCode(board.board_code);
    try {
      const res = await createQdcBoardCandidate({
        tradeDate: targetDay,
        boardCodes: [board.board_code],
        note: `从工作台东财轮动直出候选：${board.name}（1D ${fmtSignedPct(board.ret_1d)}）`,
      });
      if (!res.ok) throw new Error(res.error || '生成反向候选失败');
      toast.success(`已生成东财反向候选：${board.name}（可前往市场发现查看）`);
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : '生成反向候选失败');
    } finally {
      setCreatingCandidateCode(null);
    }
  }

  const domain = brief?.domain;
  const comparison = brief?.comparison;
  const themeUp = comparison?.theme_changes.score_up ?? [];
  const themeDown = comparison?.theme_changes.score_down ?? [];
  const stageChanged = comparison?.theme_changes.stage_changed ?? [];
  const explanation = brief?.explanation;
  const topTheme = domain?.top_themes?.[0] ?? null;
  const topThemeReviewContext =
    topTheme && brief ? brief.theme_review_contexts?.[topTheme.theme_id] : null;
  const topResearchEvent =
    topTheme && brief
      ? brief.research_events.find(
          (event) =>
            event.theme_id === topTheme.theme_id &&
            event.event_time.slice(0, 10) === brief.trade_date &&
            sourceType(event.metadata) === 'daily_brief',
        )
      : null;

  const domainPulseRows = crossDomainPulse?.domains ?? [];
  const rotItems = rotationData?.items ?? [];
  const sortedBy1d = [...rotItems].filter((x) => x.ret_1d != null).sort((a, b) => (b.ret_1d ?? 0) - (a.ret_1d ?? 0));
  const top3Leading = sortedBy1d.slice(0, 3);
  const top3Fading = sortedBy1d.length >= 3 ? [...sortedBy1d.slice(-3)].reverse() : [];

  return (
    <section className="space-y-3" aria-label="工作台深度折叠矩阵" data-panel="workspace-deep-accordions">
      {/* Wave 3 · R5: 30-Second Decision Summary Card (Differentiation #1) */}
      <div
        className="rounded-2xl border p-3.5 space-y-2.5"
        style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
        data-testid="cockpit-30s-summary"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-extrabold" style={{ color: 'var(--fg-primary)' }}>
            <Flame size={14} style={{ color: 'var(--accent)' }} />
            <span>30 秒主线与板块轮动摘要</span>
            <DataAuditBadge
              source="qdc_market.sqlite 东财板块 + 领域 0-LLM 快照"
              timeMode={`交易日 ${tradeDate || '最新'} 收盘口径`}
              missingPolicy="仅展示已观测板块与已发布领域，缺失项保持 —"
            />
          </div>
          <div className="flex items-center gap-1.5">
            <button type="button" className="quiet-button px-2 py-0.5 text-[11px]" onClick={onOpenDiscovery}>
              深钻板块雷达 →
            </button>
            <button type="button" className="quiet-button px-2 py-0.5 text-[11px]" onClick={onOpenDomainMonitor}>
              深钻产业图谱 →
            </button>
          </div>
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-2.5 text-xs tabular">
          <div className="surface-2-card rounded-xl p-2.5 space-y-1.5">
            <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
              东财板块领涨 / 退潮 Top 3（1D）
            </div>
            <div className="flex flex-wrap gap-1.5">
              {top3Leading.map((b) => (
                <button
                  key={`lead-${b.board_code}`}
                  type="button"
                  onClick={() => onQuickInspectSector(b)}
                  className="px-2 py-0.5 rounded-md border text-[11px] font-semibold cursor-pointer"
                  style={{ background: 'rgba(244,63,94,0.10)', borderColor: 'rgba(244,63,94,0.28)', color: 'var(--up)' }}
                >
                  {b.name} {fmtSignedPct(b.ret_1d)}
                </button>
              ))}
              {top3Fading.map((b) => (
                <button
                  key={`fade-${b.board_code}`}
                  type="button"
                  onClick={() => onQuickInspectSector(b)}
                  className="px-2 py-0.5 rounded-md border text-[11px] font-semibold cursor-pointer"
                  style={{ background: 'rgba(16,185,129,0.10)', borderColor: 'rgba(16,185,129,0.28)', color: 'var(--down)' }}
                >
                  {b.name} {fmtSignedPct(b.ret_1d)}
                </button>
              ))}
              {top3Leading.length === 0 && top3Fading.length === 0 && (
                <span style={{ color: 'var(--fg-muted)' }}>加载中…</span>
              )}
            </div>
          </div>
          <div className="surface-2-card rounded-xl p-2.5 space-y-1.5">
            <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
              跨领域脉搏速览（{domainPulseRows.length} 域）
            </div>
            <div className="flex flex-wrap gap-1.5">
              {domainPulseRows.slice(0, 4).map((d) => (
                <button
                  key={d.domain_id}
                  type="button"
                  onClick={() => {
                    onSelectDomain?.(d.domain_id);
                    onOpenDomainMonitor();
                  }}
                  className="px-2 py-0.5 rounded-md border text-[11px] cursor-pointer"
                  style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
                >
                  <strong>{d.name}</strong>
                  {d.top_theme ? ` · ${d.top_theme.theme_name} (${score(d.top_theme.total_score)})` : ''}
                </button>
              ))}
              {domainPulseRows.length === 0 && (
                <span style={{ color: 'var(--fg-muted)' }}>{crossDomainLoading ? '加载领域脉搏…' : '暂无已发布领域快照'}</span>
              )}
            </div>
          </div>
        </div>
      </div>

      <Accordion
        type="multiple"
        persistKey="serendipity.workspace.accordions.v2"
        defaultValue={[]}
        forceOpenIds={deepLinkAccordionIds}
        ariaLabel="工作台深度折叠分区"
      >
        {/* Accordion 0 (Default Collapsed): Lite-Barra 8 Styles (moved from first screen for visual clarity) */}
        {stylesSlot && (
          <AccordionItem
            id="lite-barra-styles"
            domId="workspace-accordion-styles"
            icon={<Activity size={16} />}
            title="Lite-Barra 8 风格风口明细"
            subtitle="市值 / 贝塔 / 动量 / 残差波动 / 估值 BP / 流动性 / 成长 / 盈利收益 Top20%-Bottom20% 分位差"
            badge="8 风格 · 0 LLM"
          >
            {stylesSlot}
          </AccordionItem>
        )}
        {/* Accordion 0b (Default Collapsed): Legacy Single-Domain Daily Brief (moved from first screen) */}
        {legacyBriefSlot && (
          <AccordionItem
            id="domain-legacy-brief"
            domId="workspace-accordion-legacy-brief"
            icon={<Target size={16} />}
            title="单领域每日简报（按需展开）"
            subtitle="单领域情绪温度计、全市场宽度分布、成交额水位、动作信号摘要与 Top-5 冻结新闻引用"
            badge={domainName ? `${domainName} · ${brief?.trade_date || tradeDate || '最新'}` : (brief?.trade_date || tradeDate || '按需展开')}
          >
            {legacyBriefSlot}
          </AccordionItem>
        )}
        {/* Accordion 1: Cross-Domain Pulse & Current Domain Themes */}
        <AccordionItem
          id="cross-domain-signals"
          domId="workspace-accordion-domain"
          icon={<Network size={16} />}
          title="跨领域全景脉搏 & 当前领域主线题材"
          subtitle="横向切换全部已建领域（有效 config_hash），展开题材升温/降温/阶段变化、主线题材与产业链机会"
          badge={
            crossDomainLoading
              ? '加载中'
              : `${domainPulseRows.length} 领域 · ${count(domain?.top_themes?.length ?? 0)} 题材`
          }
          headerActions={
            <button
              type="button"
              className="quiet-button"
              disabled={!selectedDomain}
              onClick={onOpenDomainMonitor}
            >
              <ArrowUpRight size={15} />
              进入领域研究
            </button>
          }
        >
          <div
            className="sp-master-detail workspace-cross-domain-md"
            data-testid="cross-domain-master-detail"
            style={{ '--sp-master-cols': 'minmax(270px, 4.5fr) minmax(0, 7.5fr)' } as React.CSSProperties}
          >
            {/* Master Column: Cross-Domain Switch List */}
            <div className="space-y-2 min-w-0">
              <div className="text-[11px] font-semibold px-0.5" style={{ color: 'var(--fg-muted)' }}>
                全部已建领域（点击左侧秒切右侧节点与主线）
              </div>
              {crossDomainError ? (
                <p className="text-xs muted m-0">{crossDomainError}</p>
              ) : domainPulseRows.length > 0 ? (
                <div className="flex flex-col gap-2" data-panel="cross-domain-cards">
                  {domainPulseRows.map((dom) => {
                    const isSelected = dom.domain_id === selectedDomain;
                    return (
                      <button
                        key={dom.domain_id}
                        type="button"
                        data-domain-card={dom.domain_id}
                        className="w-full text-left rounded-xl p-3 border transition cursor-pointer"
                        style={{
                          background: isSelected ? 'var(--accent-soft)' : 'var(--surface-2)',
                          borderColor: isSelected ? 'var(--accent)' : 'var(--border-subtle)',
                        }}
                        onClick={() => {
                          if (onSelectDomain && dom.domain_id !== selectedDomain) {
                            onSelectDomain(dom.domain_id);
                          }
                        }}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <strong className="text-xs font-bold truncate" style={{ color: 'var(--fg-primary)' }}>
                            {dom.name}
                          </strong>
                          <span className="text-xs font-extrabold tabular shrink-0" style={{ color: 'var(--accent)' }}>
                            {dom.top_theme_score != null ? `${dom.top_theme_score.toFixed(1)} 分` : '暂无快照'}
                          </span>
                        </div>
                        {dom.top_theme && (
                          <div className="text-[11px] mt-0.5 truncate" style={{ color: 'var(--fg-secondary)' }}>
                            头部题材：{dom.top_theme.theme_name}
                          </div>
                        )}
                        <div className="mt-1.5 text-[11px] flex flex-wrap gap-x-3 gap-y-1 tabular" style={{ color: 'var(--fg-muted)' }}>
                          <span>升温 {dom.heating_count} / 降温 {dom.cooling_count}</span>
                          <span>7日冻结引用 {dom.frozen_text_citations_7d}</span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              ) : (
                <p className="text-xs muted m-0">暂无已建领域脉搏记录。</p>
              )}
            </div>

            {/* Detail Column: Active Domain Changes, Focus Nodes & Risk/Research Events */}
            <div className="space-y-3 min-w-0">
              {brief ? (
                <>
                  <section className="daily-brief-change-strip" aria-label="今日变化">
                    <div className="daily-brief-change-title">
                      <GitCompareArrows size={16} />
                      <span>今日变化</span>
                      <small>
                        {comparison?.status === 'comparable'
                          ? `对比 ${comparison.previous_trade_date}`
                          : comparison?.unavailable_reason
                            ? '缺少前一可比快照'
                            : '等待对比数据'}
                      </small>
                    </div>
                    <div className="daily-brief-change-groups">
                      <button type="button" disabled={!themeUp[0]} onClick={() => themeUp[0] && onOpenTheme(themeUp[0])}>
                        <span><ArrowUpRight size={14} />题材升温</span>
                        <strong>{count(themeUp.length)}</strong>
                        <small>{themeUp[0] ? `${themeUp[0].theme_name} ${delta(themeUp[0].score_delta)}` : '暂无显著上升'}</small>
                      </button>
                      <button type="button" disabled={!themeDown[0]} onClick={() => themeDown[0] && onOpenTheme(themeDown[0])}>
                        <span><ArrowDownRight size={14} />题材降温</span>
                        <strong>{count(themeDown.length)}</strong>
                        <small>{themeDown[0] ? `${themeDown[0].theme_name} ${delta(themeDown[0].score_delta)}` : '暂无显著回落'}</small>
                      </button>
                      <button type="button" disabled={!stageChanged[0]} onClick={() => stageChanged[0] && onOpenTheme(stageChanged[0])}>
                        <span><GitCompareArrows size={14} />阶段变化</span>
                        <strong>{count(stageChanged.length)}</strong>
                        <small>
                          {stageChanged[0]
                            ? `${stageChanged[0].theme_name} ${stageChanged[0].previous_stage_label || '-'}→${stageChanged[0].stage_label || '-'}`
                            : '暂无阶段切换'}
                        </small>
                      </button>
                    </div>
                  </section>

                  <div className="daily-brief-grid">
                    <section className="daily-brief-section">
                      <header><h3>主线题材与产业链机会</h3><span>按评分排序</span></header>
                      <div className="daily-brief-ranked-list">
                        {(domain?.top_themes ?? []).slice(0, 4).map((theme) => (
                          <button type="button" key={`${theme.domain_id}-${theme.theme_id}`} onClick={() => onOpenTheme(theme)}>
                            <div>
                              <strong>{theme.theme_name}</strong>
                              <small>{theme.stage_label || '阶段未标注'} · {theme.snapshot_date || '-'}</small>
                            </div>
                            <span className="tabular font-bold">{score(theme.total_score)}</span>
                          </button>
                        ))}
                        {(domain?.top_opportunities ?? []).slice(0, 4).map((opp) => (
                          <button type="button" key={`${opp.domain_id}-${opp.node_id}`} onClick={() => onOpenChainNode(opp)}>
                            <div>
                              <strong>{opp.node_name}</strong>
                              <small>{opp.layer_name || '产业链节点'} · {opp.snapshot_date || '-'}</small>
                            </div>
                            <span className="tabular font-bold">{score(opp.total_score)}</span>
                          </button>
                        ))}
                        {!(domain?.top_themes?.length || domain?.top_opportunities?.length) && (
                          <p className="muted text-xs m-0">当前日期暂无主线题材或产业链快照。</p>
                        )}
                      </div>
                    </section>

                    <section className="daily-brief-section">
                      <header><h3>风险提示与研究事件</h3><span>{brief.risk_flags.length + brief.research_events.length} 项</span></header>
                      <div className="space-y-2">
                        {brief.risk_flags.slice(0, 4).map((flag, idx) => (
                          <div key={`${flag.code}-${idx}`} className="surface-2-card rounded-lg px-2.5 py-1.5 text-xs">
                            <strong style={{ color: flag.severity === 'blocking' ? 'var(--up)' : 'var(--gold)' }}>
                              {flag.label || flag.code}
                            </strong>
                            <p className="m-0 mt-0.5 font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                              {flag.code} · {flag.severity}
                            </p>
                          </div>
                        ))}
                        <div className="daily-brief-research-list">
                          {brief.research_events.slice(0, 4).map((ev) => (
                            <button
                              type="button"
                              key={ev.research_event_id}
                              onClick={() =>
                                onOpenResearchEvent(ev.research_event_id, {
                                  domainId: ev.domain_id || undefined,
                                  themeId: ev.theme_id || undefined,
                                  snapshotDate: ev.event_time.slice(0, 10),
                                })
                              }
                            >
                              <div>
                                <strong>{ev.theme_id || ev.event_type}</strong>
                                <small>{ev.event_time.slice(0, 10)} · {ev.status}</small>
                              </div>
                              <ArrowUpRight size={14} />
                            </button>
                          ))}
                        </div>
                        {!brief.risk_flags.length && !brief.research_events.length && (
                          <p className="muted text-xs m-0">暂无风险阻断或关联研究事件。</p>
                        )}
                      </div>
                    </section>
                  </div>
                </>
              ) : (
                <p className="text-xs muted m-0">请点击左侧领域查看焦点节点、题材与关联事件。</p>
              )}
            </div>
          </div>
        </AccordionItem>

        {/* Accordion 2 (Default Collapsed): Eastmoney 4-Slice Sector Rotation */}
        <AccordionItem
          id="eastmoney-rotation"
          domId="workspace-accordion-rotation"
          icon={<Flame size={16} />}
          title="东财主线板块多周期轮动（4 切片）"
          subtitle="直连 QDC 东财全量板块：今日领涨 / 5D 主线 / 主力净流入 / 今日退潮 Top 8 + Top 3 领涨股"
          badge={
            rotationLoading
              ? '加载中'
              : rotationData
                ? `${rotationData.total_boards} 板块`
                : 'QDC 东财'
          }
          headerActions={
            <div className="flex items-center gap-1.5">
              <a
                href="?view=discovery&section=radar&radar_tab=dynamics"
                className="quiet-button"
                style={{ textDecoration: 'none' }}
              >
                <ArrowUpRight size={14} />
                动态轮动（RRG/日历/节奏）
              </a>
              <button type="button" className="quiet-button" onClick={onOpenDiscovery}>
                <ArrowUpRight size={14} />
                打开市场发现
              </button>
            </div>
          }
        >
          <div className="space-y-3" data-panel="eastmoney-rotation-accordion">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <FluidTabs<RotationSliceKey>
                size="sm"
                layoutId="workspace-em-rotation-slice"
                ariaLabel="东财板块轮动切片切换"
                value={rotationSlice}
                onChange={setRotationSlice}
                options={[
                  { id: 'ret_1d_top', label: '今日领涨' },
                  { id: 'ret_5d_top', label: '5D 主线' },
                  { id: 'mainflow_top', label: '主力净流入' },
                  { id: 'ret_1d_bottom', label: '今日退潮' },
                ]}
              />
              {rotationData?.trade_date && (
                <span className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
                  观测日 {rotationData.trade_date} · 基准 {rotationData.benchmark_code}（1D {fmtSignedPct(rotationData.benchmark_returns.ret_1d)}）
                </span>
              )}
            </div>

            <div
              className="rounded-xl px-3 py-2 text-xs flex items-start gap-2"
              style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
            >
              <ShieldAlert size={14} className="shrink-0 mt-0.5" />
              <span>
                {rotationData?.observation_scope_note ||
                  'ADR-02 分母声明：仅基于 QDC 已观测东财板块成分统计，历史完整成分分母未知（expected_member_count=NULL, member_ranking_ready=False），缺失不填 0。'}
              </span>
            </div>

            {rotationError ? (
              <p className="text-xs muted m-0">东财板块轮动加载失败：{rotationError}</p>
            ) : slicedBoards.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-xs border-collapse tabular">
                  <thead>
                    <tr className="text-left border-b" style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}>
                      <th className="py-2 pr-2">板块名称</th>
                      <th className="py-2 px-2 text-right">1D 涨跌</th>
                      <th className="py-2 px-2 text-right">5D 涨跌</th>
                      <th className="py-2 px-2 text-right">1D 主力净流入</th>
                      <th className="py-2 px-2">Top 3 领涨股（已观测）</th>
                      <th className="py-2 pl-2 text-right">快捷操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {slicedBoards.map((board) => {
                      const btUrl = buildBacktestBasketUrl({
                        kind: 'sector',
                        title: `${board.name}（${board.board_code}）`,
                        sourceSurface: '今日工作台 · 东财轮动',
                        tradeDate: board.trade_date,
                        boardCode: board.board_code,
                        symbols: board.top_leaders.map((l) => l.symbol.split('.')[0]),
                      });
                      return (
                        <tr
                          key={board.board_code}
                          className="border-b"
                          style={{ borderColor: 'var(--border-subtle)' }}
                        >
                          <td className="py-2 pr-2">
                            <div className="font-bold" style={{ color: 'var(--fg-primary)' }}>{board.name}</div>
                            <div className="text-[11px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                              {board.board_code} · 观测 {board.observed_member_count} 股
                            </div>
                          </td>
                          <td className="py-2 px-2 text-right font-bold" style={{ color: pctColor(board.ret_1d) }}>
                            {fmtSignedPct(board.ret_1d)}
                          </td>
                          <td className="py-2 px-2 text-right font-semibold" style={{ color: pctColor(board.ret_5d) }}>
                            {fmtSignedPct(board.ret_5d)}
                          </td>
                          <td className="py-2 px-2 text-right font-semibold" style={{ color: pctColor(board.main_net_amount_1d) }}>
                            {board.main_net_amount_1d != null
                              ? `${board.main_net_amount_1d > 0 ? '+' : ''}${compactNumber(board.main_net_amount_1d)}`
                              : '--'}
                          </td>
                          <td className="py-2 px-2">
                            <div className="flex flex-wrap gap-1">
                              {board.top_leaders.slice(0, 3).map((leader) => (
                                <button
                                  key={leader.symbol}
                                  type="button"
                                  onClick={() => onPickStock(leader.symbol.split('.')[0])}
                                  className="px-1.5 py-0.5 rounded border text-[11px] cursor-pointer"
                                  style={{
                                    background: 'var(--surface-2)',
                                    borderColor: 'var(--border-subtle)',
                                    color: 'var(--fg-primary)',
                                  }}
                                >
                                  {leader.name}{' '}
                                  <span style={{ color: pctColor(leader.pct_chg) }}>
                                    {fmtSignedPct(leader.pct_chg, 1)}
                                  </span>
                                </button>
                              ))}
                              {board.top_leaders.length === 0 && (
                                <span style={{ color: 'var(--fg-muted)' }}>--</span>
                              )}
                            </div>
                          </td>
                          <td className="py-2 pl-2">
                            <div className="flex items-center justify-end gap-1 flex-wrap">
                              <button
                                type="button"
                                onClick={() => onQuickInspectSector(board, rotationData?.observation_scope_note)}
                                data-action={`sector-inspect-${board.board_code}`}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md border text-[11px] font-semibold cursor-pointer"
                                style={{
                                  background: 'var(--surface-2)',
                                  borderColor: 'var(--border-subtle)',
                                  color: 'var(--accent)',
                                }}
                              >
                                <Eye size={11} />
                                快查
                              </button>
                              <button
                                type="button"
                                disabled={creatingCandidateCode === board.board_code}
                                onClick={() => void handleCreateCandidate(board)}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md border text-[11px] font-semibold cursor-pointer disabled:opacity-50"
                                style={{
                                  background: 'var(--surface-2)',
                                  borderColor: 'var(--border-subtle)',
                                  color: 'var(--fg-primary)',
                                }}
                              >
                                反向候选
                              </button>
                              <a
                                href={btUrl}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md border text-[11px] font-semibold"
                                style={{
                                  background: 'var(--surface-2)',
                                  borderColor: 'var(--border-subtle)',
                                  color: 'var(--up)',
                                  textDecoration: 'none',
                                }}
                              >
                                <LineChart size={11} />
                                快检
                              </a>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-xs muted m-0">
                {rotationLoading ? '正在读取 QDC 东财 1,094 板块轮动切片…' : '当前日期暂无东财板块轮动数据。'}
              </p>
            )}
          </div>
        </AccordionItem>

        {/* Accordion 3 (Default Collapsed): 5-Dim Market Environment Breakdown */}
        <AccordionItem
          id="market-environment-review"
          domId="workspace-accordion-market"
          icon={<Activity size={16} />}
          title="五维市场环境拆解"
          subtitle="市场环境五维因子（市场宽度/流动性/风险偏好/指数趋势/情绪周期）权重、得分与数据置信度明细（兼容 ?section=market）"
          badge={regimeLabel || '市场环境'}
        >
          <div className="space-y-4">
            {publicEnvironmentSlot}

            {topThemeReviewContext && (
              <ThemeReviewContextPanel
                context={topThemeReviewContext}
                compact
                onOpenResearchEvent={onOpenResearchEvent}
                onPickStock={onPickStock}
              />
            )}
          </div>
        </AccordionItem>

        {/* Accordion 5 (Default Collapsed): Rule Judgment Basis & Controlled AI Comment (No Personal Diary) */}
        <AccordionItem
          id="judgment-and-ai"
          domId="workspace-accordion-judgment"
          icon={<Sparkles size={16} />}
          title="今日判断依据与 AI 辅助短评"
          subtitle="规则判断驱动、证据溯源、研究篮子预览推送及受控手动 AI 短评（默认 0 自动调用）"
          badge={explanation?.verdict?.label || '规则与短评'}
        >
          <div className="space-y-4">
            {brief && explanation && (
              <section className="daily-brief-explanation" aria-label="规则判断依据">
                <div className="daily-brief-explanation-head">
                  <div>
                    <span className="daily-brief-kicker">RULE VERDICT</span>
                    <h3>{explanation.verdict.label}</h3>
                    <p>{explanation.summary}</p>
                  </div>
                </div>

                <div className="daily-brief-drivers">
                  {explanation.drivers.slice(0, 6).map((driver) => (
                    <div className="daily-brief-driver" key={driver.driver_id}>
                      <div className="daily-brief-driver-head">
                        <strong>{driver.label}</strong>
                        <span>{directionLabels[driver.direction] || driver.direction}</span>
                      </div>
                      <p>
                        {driver.value_label || (driver.value != null ? String(driver.value) : driver.source_table)}
                        {driver.source_date ? ` · ${driver.source_date}` : ''}
                      </p>
                      {driver.evidence_refs?.length ? (
                        <details className="daily-brief-driver-evidence">
                          <summary>查看证据 · {driver.evidence_refs.length} 条</summary>
                          {driver.evidence_refs.map((ref, index) => (
                            <div key={`${driver.driver_id}-evidence-${index}`}>
                              <span>{ref.source_table || '来源未标注'} · {ref.source_date || '-'}</span>
                              <small>{ref.source_id || '记录 ID 未标注'}</small>
                              <p>
                                {Object.entries(ref.fields || {})
                                  .map(([k, v]) => `${k}=${evidenceValue(v)}`)
                                  .join(' · ') || '字段未展开'}
                              </p>
                            </div>
                          ))}
                        </details>
                      ) : null}
                    </div>
                  ))}
                </div>

                <div className="daily-brief-action-hints">
                  <span><ListChecks size={15} />建议动作</span>
                  {explanation.actions.slice(0, 3).map((action) => (
                    <button type="button" key={action.action_id} onClick={() => onOpenExplanationAction(action)}>
                      <strong>{action.label}</strong>
                      <small>{action.rationale}</small>
                    </button>
                  ))}
                  {!explanation.actions.length && <small>暂无额外动作建议。</small>}
                </div>

                <div className="daily-brief-create-research">
                  <button
                    type="button"
                    disabled={!topTheme || researchSaving || researchPreviewLoading}
                    onClick={() =>
                      topResearchEvent
                        ? onOpenResearchEvent(topResearchEvent.research_event_id, {
                            domainId: topResearchEvent.domain_id || brief.domain_id || undefined,
                            themeId: topResearchEvent.theme_id || topTheme?.theme_id,
                            snapshotDate: topResearchEvent.event_time.slice(0, 10),
                          })
                        : onPreviewResearchFromBrief()
                    }
                  >
                    {topResearchEvent ? <FileClock size={15} /> : <FilePlus2 size={15} />}
                    <span>
                      {researchPreviewLoading
                        ? '读取篮子'
                        : researchSaving
                          ? '生成中'
                          : topResearchEvent
                            ? '查看研究'
                            : '查看并推送研究'}
                    </span>
                  </button>
                  <small>
                    {topTheme ? `${topTheme.theme_name} · ${brief.trade_date}` : '需要先有头部题材'}
                  </small>
                  {researchPreviewError && (
                    <div className="daily-brief-research-preview-error">
                      <AlertTriangle size={14} />
                      {researchPreviewError}
                    </div>
                  )}
                  {researchPreview && (
                    <div className="daily-brief-research-preview">
                      <div className="daily-brief-research-preview-head">
                        <div>
                          <strong>研究篮子预览</strong>
                          <small>{researchPreview.event.event_date} · {researchPreview.theme.theme_name}</small>
                        </div>
                        <span>{researchPreview.already_exists ? '已有同日记录' : '待确认写入'}</span>
                      </div>
                      <div className="daily-brief-research-preview-stocks">
                        {researchPreview.basket.map((stock) => (
                          <div key={`${researchPreview.event.research_event_id}-${stock.stock_code}`}>
                            <span><strong>{stock.stock_name || stock.stock_code}</strong><small>{stock.stock_code}</small></span>
                            <em>{(stock.weight * 100).toFixed(1)}%</em>
                          </div>
                        ))}
                      </div>
                      <div className="daily-brief-research-preview-actions">
                        <button
                          type="button"
                          onClick={() =>
                            researchPreview.already_exists && researchPreview.existing_research_event_id
                              ? onOpenResearchEvent(researchPreview.existing_research_event_id, {
                                  domainId: researchPreview.event.domain_id,
                                  themeId: researchPreview.event.theme_id,
                                  snapshotDate: researchPreview.event.event_date,
                                })
                              : onCreateResearchFromBrief()
                          }
                          disabled={researchSaving}
                        >
                          <FilePlus2 size={14} />
                          {researchPreview.already_exists ? '查看已有研究' : '确认生成研究事件'}
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </section>
            )}

            <section className="daily-brief-ai-comment" aria-label="AI辅助短评">
              <div className="daily-brief-ai-comment-head">
                <div>
                  <span className="daily-brief-ai-comment-title"><Sparkles size={15} />AI 辅助短评</span>
                  <small>受控手动触发 · 只基于本页简报事实，不改变规则评分与动作信号</small>
                </div>
                <button type="button" onClick={onGenerateComment} disabled={commentLoading || !brief}>
                  <MessageSquareText size={15} />
                  {commentLoading ? '生成中…' : '生成 AI 短评'}
                </button>
              </div>
              {commentError && (
                <div className="daily-brief-ai-comment-error">
                  <AlertTriangle size={14} />
                  {commentError}
                </div>
              )}
              {!comment && !commentError && (
                <p className="muted">点击按钮后，系统会基于当前简报生成结论、驱动、风险与后续观察（默认 0 自动调用）。</p>
              )}
              {comment && comment.status === 'success' && (
                <div className="daily-brief-ai-comment-body">
                  <div className="daily-brief-ai-comment-content">{comment.content || '模型未返回可展示内容。'}</div>
                  <div className="daily-brief-ai-comment-meta">
                    <span>{comment.caption || 'LLM 来源未标注'}</span>
                    <span>事实日 {comment.trade_date}</span>
                    <span>输入质量 {statusLabels[comment.input_quality_status] || comment.input_quality_status}</span>
                  </div>
                </div>
              )}
            </section>

            {brief && (
              <details className="daily-brief-sources">
                <summary>数据依据与口径</summary>
                <p>动作信号只认 {brief.trade_date} 当日；市场、题材和产业链读取该日前最近快照，日期错位会进入风险提示。</p>
                <span>{brief.source_tables.join(' · ')}</span>
              </details>
            )}
          </div>
        </AccordionItem>
      </Accordion>
    </section>
  );
}
