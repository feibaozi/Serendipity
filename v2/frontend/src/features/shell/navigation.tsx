import React from 'react';
import {
  Activity,
  BarChart3,
  CalendarClock,
  Columns3,
  LineChart,
  Network,
  Play,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Target,
} from 'lucide-react';
import type {
  DailyResearchBrief,
  DomainListItem,
} from '../../api/client';
import type { StockResearchContext } from '../research/useStockResearchState';
import { FluidTabs } from '../../components/ui/FluidTabs';
import { numberValue, textValue } from '../../utils/display';

export type ViewKey = 'workspace' | 'discovery' | 'domain' | 'stock' | 'news' | 'research' | 'backtest' | 'quant' | 'global_ref' | 'admin';
export type PrimaryZoneKey = 'workspace' | 'domain' | 'news' | 'stock' | 'quant' | 'global_ref';

export const PRIMARY_ZONES: ReadonlyArray<{ id: PrimaryZoneKey; label: string; shortDesc: string }> = [
  { id: 'workspace', label: '盘面总控', shortDesc: '驾驶舱 · 行情资金 · 情绪 · 雷达' },
  { id: 'domain', label: '产业图谱', shortDesc: '作战图 · 对象百科' },
  { id: 'news', label: '新闻情报', shortDesc: '四桶收件箱 · 线索' },
  { id: 'stock', label: '个股验证', shortDesc: '尽调 · 对比 · 假设 · 检验' },
  { id: 'quant', label: '量化工作坊', shortDesc: '独门因子 · 模拟盘' },
  { id: 'global_ref', label: '外部参考', shortDesc: '商品 · 航运 · 美港 · 关税 · 宏观' },
];

export function primaryZoneForView(view: ViewKey): PrimaryZoneKey | null {
  if (view === 'workspace' || view === 'discovery') return 'workspace';
  if (view === 'domain') return 'domain';
  if (view === 'news') return 'news';
  if (view === 'stock' || view === 'research' || view === 'backtest') return 'stock';
  if (view === 'quant') return 'quant';
  if (view === 'global_ref') return 'global_ref';
  return null;
}

export function ZoneSubNav({
  view,
  section,
  onChangeView,
  onChangeSection,
  onNavigate,
}: {
  view: ViewKey;
  section?: SectionKey;
  onChangeView: (next: ViewKey) => void;
  onChangeSection?: (next: SectionKey) => void;
  onNavigate?: (nextView: ViewKey, nextSection?: SectionKey) => void;
}) {
  if (view === 'workspace' || view === 'discovery') {
    type WorkspaceTabId = 'overview' | 'terminal' | 'sentiment' | 'discovery';
    const activeTab: WorkspaceTabId =
      view === 'discovery'
        ? 'discovery'
        : section === 'terminal'
          ? 'terminal'
          : section === 'sentiment'
            ? 'sentiment'
            : 'overview';
    const opts: Array<{ id: WorkspaceTabId; label: string; icon: React.ReactNode }> = [
      { id: 'overview', label: '今日驾驶舱', icon: <BarChart3 size={14} /> },
      { id: 'terminal', label: '行情与资金深度', icon: <LineChart size={14} /> },
      { id: 'sentiment', label: '情绪、连板与龙虎榜', icon: <Target size={14} /> },
      { id: 'discovery', label: '板块发现雷达', icon: <Activity size={14} /> },
    ];
    const handleTab = (next: WorkspaceTabId) => {
      if (onNavigate) {
        if (next === 'discovery') {
          onNavigate('discovery', 'radar');
        } else {
          onNavigate('workspace', next);
        }
        return;
      }
      if (next === 'discovery') {
        onChangeView('discovery');
        return;
      }
      if (view !== 'workspace') {
        onChangeView('workspace');
      }
      onChangeSection?.(next);
    };
    return (
      <div className="section-nav" data-testid="zone-subnav-workspace" aria-label="盘面总控子视图切换">
        <span className="section-nav-caption">盘面总控</span>
        <FluidTabs<WorkspaceTabId>
          options={opts}
          value={activeTab}
          onChange={handleTab}
          ariaLabel="盘面总控视图切换"
          layoutId="zone-subnav-workspace"
          size="md"
        />
      </div>
    );
  }
  if (view === 'stock' || view === 'research' || view === 'backtest') {
    type StockZoneTabId = 'stock' | 'compare' | 'research' | 'backtest';
    const activeTab: StockZoneTabId = view === 'stock' && section === 'compare' ? 'compare' : view;
    const opts: Array<{ id: StockZoneTabId; label: string; icon: React.ReactNode }> = [
      { id: 'stock', label: '个股尽调', icon: <Target size={14} /> },
      { id: 'compare', label: '多股对比', icon: <Columns3 size={14} /> },
      { id: 'research', label: '假设账本', icon: <CalendarClock size={14} /> },
      { id: 'backtest', label: '投资检验', icon: <LineChart size={14} /> },
    ];
    return (
      <div className="section-nav" data-testid="zone-subnav-stock" aria-label="个股验证子视图切换">
        <span className="section-nav-caption">个股验证</span>
        <FluidTabs<StockZoneTabId>
          options={opts}
          value={activeTab}
          onChange={(next) => {
            if (next === 'compare') {
              if (onNavigate) onNavigate('stock', 'compare');
              else onChangeView('stock');
              return;
            }
            if (next === 'stock') {
              if (onNavigate) onNavigate('stock', 'profile');
              else onChangeView('stock');
              return;
            }
            if (onNavigate) onNavigate(next);
            else onChangeView(next);
          }}
          ariaLabel="个股验证视图切换"
          layoutId="zone-subnav-stock"
          size="md"
        />
      </div>
    );
  }
  return null;
}
export type SectionKey =
  | 'overview'
  | 'terminal'
  | 'sentiment'
  | 'market'
  | 'domain'
  | 'monitor'
  | 'themes'
  | 'objects'
  | 'config'
  | 'projects'
  | 'settlement'
  | 'comparison'
  | 'profile'
  | 'compare'
  | 'signals'
  | 'radar'
  | 'candidates'
  | 'run'
  | 'result'
  | 'attribution';
export type SectionOption = { id: SectionKey; label: string; icon: React.ReactNode };
export type BriefThemeTarget = DailyResearchBrief['domain']['top_themes'][number] | DailyResearchBrief['comparison']['theme_changes']['score_up'][number];
export type BriefChainTarget = DailyResearchBrief['domain']['top_opportunities'][number] | DailyResearchBrief['comparison']['opportunity_changes']['score_up'][number];
export type BriefCatalystTarget = DailyResearchBrief['comparison']['catalysts'][number];

export const viewLabels: Record<ViewKey, string> = {
  workspace: '今日工作台',
  discovery: '市场发现',
  domain: '领域研究',
  stock: '个股研究',
  news: '新闻情报',
  research: '研究跟踪',
  backtest: '投资检验',
  quant: '量化工作坊',
  global_ref: '外部参考',
  admin: '系统管理',
};

export const sectionOptions: Record<ViewKey, SectionOption[]> = {
  workspace: [],
  discovery: [
    { id: 'radar', label: '异动雷达', icon: <Activity size={15} /> },
    { id: 'candidates', label: '候选协同', icon: <Target size={15} /> },
  ],
  domain: [
    { id: 'monitor', label: '领域作战图', icon: <Network size={15} /> },
    { id: 'objects', label: '全局对象百科', icon: <Target size={15} /> },
    { id: 'config', label: '领域配置与编辑', icon: <SlidersHorizontal size={15} /> },
  ],
  stock: [
    { id: 'profile', label: '个股画像与K线', icon: <Target size={15} /> },
  ],
  news: [],
  research: [
    { id: 'projects', label: '研究项目', icon: <CalendarClock size={15} /> },
    { id: 'settlement', label: '结算处理', icon: <RefreshCw size={15} /> },
    { id: 'comparison', label: '横向比较', icon: <BarChart3 size={15} /> },
  ],
  backtest: [
    { id: 'run', label: '回测运行', icon: <Play size={15} /> },
    { id: 'result', label: '结果分析', icon: <LineChart size={15} /> },
    { id: 'attribution', label: '归因约束', icon: <ShieldCheck size={15} /> },
  ],
  quant: [],
  global_ref: [],
  admin: [],
};

export const defaultSections: Record<ViewKey, SectionKey> = {
  workspace: 'overview',
  discovery: 'radar',
  domain: 'monitor',
  stock: 'profile',
  news: 'overview',
  research: 'projects',
  backtest: 'run',
  quant: 'overview',
  global_ref: 'overview',
  admin: 'overview',
};

export function normalizeSection(view: ViewKey, value: string | null | undefined): SectionKey {
  // Preserve backward compatibility with legacy ?view=workspace&section=market|domain deep links
  // and Scheme A sub-views (?view=workspace&section=terminal|sentiment)
  if (
    view === 'workspace' &&
    (value === 'overview' || value === 'terminal' || value === 'sentiment' || value === 'market' || value === 'domain')
  ) {
    return value;
  }
  // Preserve 100% backward compatibility with legacy ?view=research&section=profile|signals URLs
  if (view === 'research' && (value === 'profile' || value === 'signals')) {
    return value;
  }
  if (view === 'stock' && (value === 'profile' || value === 'compare' || value === 'signals')) {
    return value;
  }
  // Preserve 100% backward compatibility with legacy ?view=domain&section=themes URLs
  if (view === 'domain' && value === 'themes') {
    return 'monitor';
  }
  const options = sectionOptions[view];
  if (!value || !options.some((option) => option.id === value)) return defaultSections[view];
  return value as SectionKey;
}

export function readSectionFromUrl(view: ViewKey): SectionKey {
  const params = new URLSearchParams(window.location.search);
  if (view === 'stock' && params.get('compare') && !params.get('section')) {
    return 'compare';
  }
  return normalizeSection(view, params.get('section'));
}

export function SectionNav({ view, section, onChange }: { view: ViewKey; section: SectionKey; onChange: (section: SectionKey) => void }) {
  const options = sectionOptions[view];
  if (!options.length) return null;
  return (
    <nav className="section-nav" aria-label={`${viewLabels[view]}页面导航`}>
      <span className="section-nav-caption">当前页面</span>
      <FluidTabs<SectionKey>
        options={options}
        value={section}
        onChange={onChange}
        ariaLabel={`${viewLabels[view]}分区切换`}
        layoutId={`section-nav-${view}`}
        size="md"
      />
    </nav>
  );
}

export function PageContextBar({ view, section, domainName, contextDate, controls }: { view: ViewKey; section: SectionKey; domainName: string; contextDate?: string; controls?: React.ReactNode }) {
  const sectionLabel = sectionOptions[view].find((option) => option.id === section)?.label;
  const contextLabel = view === 'admin'
    ? '管理员视图'
    : view === 'quant'
      ? '全市场 PIT 量化湖'
      : view === 'global_ref'
        ? '6 大外部参考源（只读 QDC）'
        : view === 'discovery'
        ? '全市场板块'
        : domainName || '未选择领域';
  const dateLabel = view === 'backtest' ? '回测截止日' : view === 'research' ? '事件/观察日' : '分析日期';
  return (
    <div className="page-context-bar" aria-label="当前页面上下文">
      <div className="page-context-item">
        <span>当前页面</span>
        <strong>{sectionLabel || viewLabels[view]}</strong>
      </div>
      <div className="page-context-divider" aria-hidden="true" />
      <div className="page-context-item">
        <span>{view === 'admin' ? '运行范围' : '当前范围'}</span>
        <strong>{contextLabel}</strong>
      </div>
      {view !== 'admin' && view !== 'discovery' && (
        <>
          <div className="page-context-divider" aria-hidden="true" />
          <div className="page-context-item">
            <span>{dateLabel}</span>
            <strong>{contextDate || '未选择'}</strong>
          </div>
        </>
      )}
      {controls && <div className="page-context-controls">{controls}</div>}
    </div>
  );
}

export function ResearchScopeBar({ filters, domains }: { filters: ResearchFilterState; domains: DomainListItem[] }) {
  const chips: string[] = [];
  if (filters.domainId) {
    const domainName = domains.find((domain) => domain.domain_id === filters.domainId)?.name;
    chips.push(`领域 ${domainName || filters.domainId}`);
  }
  if (filters.themeId) chips.push(`题材 ${filters.themeId}`);
  if (filters.actionLabel) chips.push(`动作 ${filters.actionLabel}`);
  if (filters.snapshotDate) chips.push(`信号日 ${filters.snapshotDate}`);
  if (filters.startDate || filters.endDate) chips.push(`事件区间 ${filters.startDate || '起点不限'} → ${filters.endDate || '终点不限'}`);
  if (filters.asOfDate) chips.push(`统计截止 ${filters.asOfDate}`);
  if (filters.horizonDays > 0) chips.push(`结算周期 T+${filters.horizonDays}`);
  if (!chips.length) return null;
  return (
    <div className="research-scope-bar" aria-label="当前研究筛选范围">
      <span className="research-scope-label">当前研究范围</span>
      <div className="research-scope-chips">
        {chips.map((chip) => <span className="research-scope-chip" key={chip}>{chip}</span>)}
      </div>
    </div>
  );
}

export type ResearchFilterState = {
  domainId: string;
  themeId: string;
  actionLabel: string;
  snapshotDate: string;
  chainNodeId: string;
  recognitionMode: string;
  decisionChainStatus: string;
  startDate: string;
  endDate: string;
  asOfDate: string;
  horizonDays: number;
};

export function readResearchFiltersFromUrl(): ResearchFilterState {
  const params = new URLSearchParams(window.location.search);
  const horizon = Number(params.get('horizon_days') || 5);
  return {
    domainId: params.get('domain_id') || '',
    themeId: params.get('theme_id') || '',
    actionLabel: params.get('action_label') || '',
    snapshotDate: params.get('snapshot_date') || '',
    chainNodeId: params.get('chain_node_id') || '',
    recognitionMode: params.get('recognition_mode') || '',
    decisionChainStatus: params.get('decision_chain_status') || '',
    startDate: params.get('start_date') || '',
    endDate: params.get('end_date') || '',
    asOfDate: params.get('as_of_date') || '',
    horizonDays: Number.isFinite(horizon) && horizon > 0 ? horizon : 5,
  };
}

export function readStockResearchContextFromUrl(): StockResearchContext | null {
  const v = researchViewFromUrl();
  if (v !== 'research' && v !== 'stock') return null;
  const filters = readResearchFiltersFromUrl();
  const params = new URLSearchParams(window.location.search);
  if (!filters.domainId && !filters.themeId && !filters.actionLabel && !filters.snapshotDate && !params.get('cohort_key')) return null;
  const contribution = Number(params.get('contribution_pct_points'));
  const forwardReturn = Number(params.get('forward_return_pct'));
  return {
    domainId: filters.domainId || undefined,
    themeId: filters.themeId || undefined,
    snapshotDate: filters.snapshotDate || undefined,
    actionLabel: filters.actionLabel || undefined,
    cohortKey: params.get('cohort_key') || undefined,
    contributionPctPoints: Number.isFinite(contribution) ? contribution : undefined,
    forwardReturnPct: Number.isFinite(forwardReturn) ? forwardReturn : undefined,
  };
}

export function researchViewFromUrl(): ViewKey {
  const view = new URLSearchParams(window.location.search).get('view');
  return view && view in viewLabels ? view as ViewKey : 'workspace';
}

export interface SyncResearchUrlOptions {
  mode?: 'push' | 'replace';
  symbol?: string;
  state?: Record<string, unknown>;
  quantTab?: string;
  newsTab?: string;
  globalRefTab?: string;
  globalRefKey?: string;
  adminPage?: string;
  terminalSymbol?: string;
  terminalMode?: string;
  terminalIntradayDate?: string;
}

export function buildResearchUrl(
  view: ViewKey,
  filters: ResearchFilterState,
  context?: StockResearchContext,
  section?: SectionKey,
  options?: SyncResearchUrlOptions,
): string {
  const url = new URL(window.location.href);
  url.searchParams.delete('object_id');
  url.searchParams.delete('as_of');
  url.searchParams.set('view', view);
  const normalizedSection = normalizeSection(view, section);
  if (section && normalizedSection !== defaultSections[view]) url.searchParams.set('section', normalizedSection);
  else url.searchParams.delete('section');
  const values: Array<[string, string]> = [
    ['domain_id', filters.domainId],
    ['theme_id', filters.themeId],
    ['action_label', filters.actionLabel],
    ['snapshot_date', filters.snapshotDate],
    ['chain_node_id', filters.chainNodeId],
    ['recognition_mode', filters.recognitionMode],
    ['decision_chain_status', filters.decisionChainStatus],
    ['start_date', filters.startDate],
    ['end_date', filters.endDate],
    ['as_of_date', filters.asOfDate],
  ];
  values.forEach(([key, value]) => {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  });
  if (filters.horizonDays > 0) url.searchParams.set('horizon_days', String(filters.horizonDays));
  else url.searchParams.delete('horizon_days');
  const contextValues: Array<[string, string | undefined]> = [
    ['cohort_key', context?.cohortKey],
    ['contribution_pct_points', context?.contributionPctPoints === undefined || context?.contributionPctPoints === null ? undefined : String(context.contributionPctPoints)],
    ['forward_return_pct', context?.forwardReturnPct === undefined || context?.forwardReturnPct === null ? undefined : String(context.forwardReturnPct)],
  ];
  contextValues.forEach(([key, value]) => {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  });

  if (options?.symbol !== undefined) {
    if (options.symbol) url.searchParams.set('symbol', options.symbol);
    else url.searchParams.delete('symbol');
  } else if (view !== 'stock') {
    url.searchParams.delete('symbol');
  }

  if (view === 'quant') {
    if (options?.quantTab) url.searchParams.set('quant_tab', options.quantTab);
    else if (options && 'quantTab' in options) url.searchParams.delete('quant_tab');
  } else {
    url.searchParams.delete('quant_tab');
  }

  if (view === 'news') {
    if (options?.newsTab) url.searchParams.set('news_tab', options.newsTab);
    else if (options && 'newsTab' in options) url.searchParams.delete('news_tab');
  } else {
    url.searchParams.delete('news_tab');
  }

  if (view === 'global_ref') {
    if (options?.globalRefTab) url.searchParams.set('global_ref_tab', options.globalRefTab);
    else if (options && 'globalRefTab' in options) url.searchParams.delete('global_ref_tab');
    if (options?.globalRefKey) url.searchParams.set('global_ref_key', options.globalRefKey);
    else if (options && 'globalRefKey' in options) url.searchParams.delete('global_ref_key');
  } else {
    url.searchParams.delete('global_ref_tab');
    url.searchParams.delete('global_ref_key');
  }

  if (view === 'admin') {
    if (options?.adminPage) url.searchParams.set('admin_page', options.adminPage);
  } else {
    url.searchParams.delete('admin_page');
    url.searchParams.delete('admin_evidence');
  }

  if (view === 'workspace' && normalizedSection === 'terminal') {
    if (options?.terminalSymbol) url.searchParams.set('t_sym', options.terminalSymbol);
    if (options?.terminalMode) url.searchParams.set('t_mode', options.terminalMode);
    if (options?.terminalIntradayDate) url.searchParams.set('t_day', options.terminalIntradayDate);
    else if (options && 'terminalIntradayDate' in options) url.searchParams.delete('t_day');
  } else {
    url.searchParams.delete('t_sym');
    url.searchParams.delete('t_mode');
    url.searchParams.delete('t_day');
  }

  return `${url.pathname}${url.search}${url.hash}`;
}

export function syncResearchUrl(
  view: ViewKey,
  filters: ResearchFilterState,
  context?: StockResearchContext,
  section?: SectionKey,
  options?: SyncResearchUrlOptions,
): string {
  const nextUrl = buildResearchUrl(view, filters, context, section, options);
  const historyState = options?.state ?? {};
  if (options?.mode === 'push') {
    window.history.pushState(historyState, '', nextUrl);
  } else {
    window.history.replaceState(historyState, '', nextUrl);
  }
  return nextUrl;
}

export function researchEventIdFromUrl() {
  return new URLSearchParams(window.location.search).get('research_event_id') || '';
}

export function tradeConstraintStatusLabel(status: string | undefined) {
  return ({ passed: '已通过', partial: '部分核验', blocked: '已阻断', warning: '待核验', not_checked: '未检查' } as Record<string, string>)[status ?? ''] ?? '未知';
}

export function constraintObservedText(value: unknown) {
  if (value === null || value === undefined || value === '') {
    return '无';
  }
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, item]) => `${key}=${textValue(item, '无')}`)
      .join('，');
  }
  return String(value);
}

export function compactNumber(value: unknown) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) {
    return '-';
  }
  if (Math.abs(parsed) >= 100000000) {
    return `${(parsed / 100000000).toFixed(2)}亿`;
  }
  if (Math.abs(parsed) >= 10000) {
    return `${(parsed / 10000).toFixed(1)}万`;
  }
  return parsed.toFixed(0);
}

export function researchStatusLabel(status: string) {
  if (status === 'settled') return '已结算';
  if (status === 'ongoing') return '进行中';
  if (status === 'insufficient_data') return '数据不足';
  if (status === 'active') return '跟踪中';
  return status || '-';
}

export function percentValue(value: unknown, digits = 2) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? `${parsed.toFixed(digits)}%` : '-';
}

export function scoreWeightMeta(score?: { source_quality?: Record<string, unknown> } | null) {
  const quality = score?.source_quality ?? {};
  const source = quality.weight_source === 'domain_config'
    ? '领域配置'
    : quality.weight_source === 'rule_default'
      ? '规则默认'
      : textValue(quality.weight_source, '未标注');
  const section = textValue(quality.weight_section, '');
  return `权重来源 ${source}${section ? ` · ${section}` : ''}`;
}

export function todayDateValue() {
  return new Date().toISOString().slice(0, 10);
}

export function researchEventTimeFromDate(value: string) {
  return value ? `${value}T09:30:00+08:00` : undefined;
}

export function basketReasonText(reason: Record<string, unknown>) {
  const method = textValue(reason.method, 'theme_stock_mapping');
  const themeName = textValue(reason.theme_name, '题材映射');
  const bottleneck = numberValue(reason.bottleneck_score, 1);
  if (bottleneck !== '-') {
    return `${themeName} / ${method} / 瓶颈 ${bottleneck}`;
  }
  return `${themeName} / ${method}`;
}


export function DataState({ loading, error, children }: { loading?: boolean; error?: string | null; children: React.ReactNode }) {
  if (loading) {
    return <div className="data-state">加载中</div>;
  }
  if (error) {
    return <div className="data-state data-state-error">{error}</div>;
  }
  return <>{children}</>;
}

export function SourceBadges({ sources }: { sources?: Array<Record<string, unknown>> }) {
  const rows = sources ?? [];
  if (!rows.length) {
    return <span className="muted">暂无来源</span>;
  }
  return (
    <div className="source-badges">
      {rows.map((source, index) => (
        <span className={source.ok ? 'source-badge source-badge-ok' : 'source-badge source-badge-bad'} key={`${source.label}-${index}`}>
          {textValue(source.label)} · {textValue(source.source_id)}
        </span>
      ))}
    </div>
  );
}


export function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="metric-card">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}


export function universeScopeStatusLabel(status: string | undefined) {
  if (status === 'scope_missing') return '\u672a\u7ed1\u5b9a';
  if (status === 'scope_not_found') return '\u5feb\u7167\u4e0d\u5b58\u5728';
  if (status === 'scope_not_completed') return '\u5feb\u7167\u672a\u5b8c\u6210';
  if (status === 'resolved') return '\u5df2\u89e3\u6790';
  return status || '-';
}



