import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, Database, RefreshCw, Search, ShieldAlert } from 'lucide-react';

import {
  fetchFullMarketSectorCoverage,
  investigateDataExceptionCase,
  fetchSectorMembershipBulkJob,
  fetchSectorTaxonomyCrosswalk,
  type CoverageGapJob,
  type FullMarketSectorCoverage,
  type HistoricalTableQuality,
  type HistoryQualityCoverage,
  type HistoryQualityOverview,
  type QualityDomainStatus,
  type PipelineRun,
  type SectorTaxonomyCrosswalkOverview,
} from '../api/client';
import { SectorCapabilitySummary } from './SectorCapabilitySummary';

type GapCategory = 'source' | 'sector' | 'derived' | 'low_frequency';
type GapStatus = 'passed' | 'attention' | 'blocked' | 'known_exception' | 'unknown';
type DataLayer = 'source_fact' | 'board_capability' | 'derived_materialization' | 'low_frequency_extension';
type GapAction = { category: GapCategory; objectKey: string; objectLabel: string };
type GapActionResult = { message: string; jobId?: string; jobType?: 'coverage' | 'sector' | 'scheduler' | 'immediate' };

type GapRow = {
  id: string;
  category: GapCategory;
  objectKey: string;
  objectLabel: string;
  status: GapStatus;
  impact: 'P0' | 'P1' | 'P2';
  coverage: string;
  missing: string;
  range: string;
  source: string;
  action: string;
  dataLayer?: DataLayer;
  dataLayerLabel?: string;
  reason?: string;
  ruleNote?: string;
  impactScope?: string[];
  repairable?: boolean;
  detail: Record<string, unknown>;
};

const CATEGORY_META: Record<GapCategory, { label: string; description: string; className: string }> = {
  source: { label: '源事实缺口', description: '外部原始数据、交易日历和基础事实的覆盖与质量', className: 'source' },
  sector: { label: '板块能力缺口', description: '全市场板块目录、成员和板块日行情的能力缺口', className: 'sector' },
  derived: { label: '派生物化缺口', description: '评分、阶段、产业链机会等再生快照是否已经落库', className: 'derived' },
  low_frequency: { label: '低频扩展缺口', description: '新闻、政策、宏观和其他解释性资料的覆盖缺口', className: 'low-frequency' },
};

const SOURCE_TABLES: Array<[string, string, 'P0' | 'P1' | 'P2']> = [
  ['stock_basic_v2', '个股基础信息', 'P0'],
  ['stock_daily_v2', '个股日行情', 'P0'],
  ['stock_financial_v2', '个股财务数据', 'P1'],
  ['market_breadth_daily_v2', '市场宽度', 'P0'],
  ['market_moneyflow_daily_v2', '市场资金流', 'P1'],
  ['market_snapshot_daily_v2', '市场日快照', 'P0'],
  ['market_environment_snapshot_v2', '市场环境快照', 'P0'],
];

const DERIVED_TABLES: Array<[string, string, 'P0' | 'P1' | 'P2']> = [
  ['theme_score_snapshot_v2', '题材评分快照', 'P0'],
  ['theme_stage_snapshot_v2', '题材阶段快照', 'P0'],
  ['chain_opportunity_snapshot_v2', '产业链机会快照', 'P1'],
  ['catalyst_event_v2', '结构化催化事件', 'P1'],
];

const LOW_FREQUENCY_TABLES: Array<[string, string, 'P0' | 'P1' | 'P2']> = [
  ['news_policy_raw_v2', '新闻政策原文', 'P2'],
];

const DATA_LAYER_META: Record<DataLayer, { label: string; description: string; category: GapCategory }> = {
  source_fact: { label: '源事实', description: '数据源返回并标准化落库的原始业务事实。', category: 'source' },
  board_capability: { label: '板块能力', description: '板块目录、成员、日行情和历史口径能力。', category: 'sector' },
  derived_materialization: { label: '派生物化', description: '根据事实与规则生成的评分、阶段、信号和快照。', category: 'derived' },
  low_frequency_extension: { label: '低频扩展', description: '新闻、政策、宏观及其他非逐日资料。', category: 'low_frequency' },
};

const ACTION_LABELS: Record<string, string> = {
  none: '持续监控',
  refresh_trade_calendar: '刷新交易日历',
  rerun_target_day: '重跑目标日校验',
  refresh_stock_master: '刷新股票主数据',
  create_financial_gap_job: '创建财务缺口任务',
  refresh_industry_membership: '刷新行业成员',
  review_mapping_quality: '人工复核映射',
  review_history_universe_backfill: '评估历史宇宙回填',
  create_universe_backfill_job: '创建历史宇宙回填',
  create_coverage_gap_job: '创建覆盖缺口任务',
  review_missing_dates: '复核缺失日期',
  review_source_capability_gap: '复核来源能力',
  review_source_contract: '复核来源契约',
  review_snapshot_quality: '复核快照质量',
  refresh_theme_snapshot: '刷新题材快照',
  review_catalyst_mapping: '复核催化关联',
  review_quality_evidence: '查看质量证据',
};

function textValue(value: unknown, fallback = '-') {
  if (value === null || value === undefined || value === '') return fallback;
  return String(value);
}

function dateValue(value: unknown) {
  return textValue(value).slice(0, 10);
}

function rangeValue(row?: HistoricalTableQuality) {
  if (!row) return '-';
  const start = row.start_date ?? row.min_business_date ?? row.min_trade_date ?? row.min_snapshot_date ?? row.min_event_date;
  const end = row.end_date ?? row.max_business_date ?? row.max_trade_date ?? row.max_snapshot_date ?? row.max_event_date;
  if (!start && !end) return '-';
  return `${dateValue(start)} → ${dateValue(end)}`;
}

function qualityStatus(row?: HistoricalTableQuality): GapStatus {
  if (!row) return 'unknown';
  const value = String(row.coverage_status ?? row.mapping_quality_status ?? '').toLowerCase();
  if (value === 'passed' || value === 'complete' || value === 'ready') return 'passed';
  if (value === 'failed' || value === 'blocked' || value === 'missing') return 'blocked';
  if (row.missing_date_count && row.missing_date_count > 0) return 'attention';
  if (typeof row.coverage_pct === 'number' && row.coverage_pct < 100) return 'attention';
  if (row.row_count > 0) return 'attention';
  return 'unknown';
}

function statusLabel(status: GapStatus) {
  return ({ passed: '已覆盖', attention: '需关注', blocked: '阻断', known_exception: '已知例外', unknown: '待检查' } as Record<GapStatus, string>)[status];
}

function statusClass(status: GapStatus) {
  return `gap-ledger-status gap-ledger-status-${status}`;
}

function domainStatus(status?: string): GapStatus {
  if (status === 'passed') return 'passed';
  if (status === 'known_exception') return 'known_exception';
  if (status === 'failed' || status === 'missing') return 'blocked';
  if (status === 'warning' || status === 'pending') return 'attention';
  return 'unknown';
}

function domainCoverage(domain: QualityDomainStatus) {
  if (typeof domain.coverage_pct === 'number') {
    const base = `${domain.coverage_pct.toFixed(1)}%`;
    return domain.table_key === 'stock_financial_v2' && Number(domain.exception_count ?? 0) > 0
      ? `${base} · 已隔离 ${Number(domain.exception_count).toLocaleString()} 条案例`
      : base;
  }
  if (domain.row_count > 0) return `${domain.row_count.toLocaleString()} 行`;
  return '-';
}

function domainMissing(domain: QualityDomainStatus) {
  if (typeof domain.missing_date_count === 'number') return `${domain.missing_date_count} 个交易日`;
  if (domain.missing_items?.length) return `${domain.missing_items.length} 项`;
  if (domain.table_key === 'stock_financial_v2' && Number(domain.exception_count ?? 0) > 0) {
    return `已隔离 ${Number(domain.exception_count).toLocaleString()} 条案例`;
  }
  return domain.status === 'passed' ? '无明确缺口' : '待确认';
}

function domainRange(domain: QualityDomainStatus) {
  const start = domain.observed_range?.start ?? domain.expected_range?.start;
  const end = domain.observed_range?.end ?? domain.expected_range?.end;
  if (!start && !end) return '-';
  return `${dateValue(start)} → ${dateValue(end)}`;
}

function domainGapRow(domain: QualityDomainStatus, jobs: CoverageGapJob[]): GapRow {
  const layer: DataLayer = DATA_LAYER_META[domain.data_layer as DataLayer]
    ? domain.data_layer as DataLayer
    : 'source_fact';
  const layerMeta = DATA_LAYER_META[layer] ?? DATA_LAYER_META.source_fact;
  const status = domainStatus(domain.status);
  const job = jobs.find((item) => item.table_key === domain.table_key && ['queued', 'running'].includes(item.status));
  const actionText = ACTION_LABELS[domain.recommended_action ?? ''] ?? domain.recommended_action ?? '查看质量证据';
  return {
    id: `domain-${domain.domain_id}`,
    category: layerMeta.category,
    objectKey: domain.table_key,
    objectLabel: domain.label,
    status,
    impact: (domain.action_priority === 'P0' || domain.action_priority === 'P1' || domain.action_priority === 'P2') ? domain.action_priority : 'P2',
    coverage: domainCoverage(domain),
    missing: domainMissing(domain),
    range: domainRange(domain),
    source: domain.source_ids?.join(', ') || '-',
    action: status === 'passed'
      ? '持续监控'
      : status === 'known_exception'
        ? '待公开资料核验'
        : job ? `任务${job.status === 'running' ? '运行中' : '排队中'}` : actionText,
    dataLayer: layer,
    dataLayerLabel: domain.data_layer_label ?? layerMeta.label,
    reason: domain.status_reason,
    ruleNote: domain.rule_note,
    impactScope: domain.impact_scope ?? [],
    repairable: domain.repairable,
    detail: {
      domain_id: domain.domain_id,
      table_key: domain.table_key,
      status: domain.status,
      status_reason: domain.status_reason,
      blocking_reasons: domain.blocking_reasons,
      blocking_scope: domain.blocking_scope,
      quality_flags: domain.quality_flags,
      missing_items: domain.missing_items,
      source_details: domain.source_details,
      observed_range: domain.observed_range,
      expected_range: domain.expected_range,
      latest_business_date: domain.latest_business_date,
      latest_ingested_at: domain.latest_ingested_at,
      coverage_pct: domain.coverage_pct,
      exception_count: domain.exception_count,
      exception_cases: domain.exception_cases,
      linked_job: job ?? null,
    },
  };
}

function tableGapRow(
  tableKey: string,
  label: string,
  impact: 'P0' | 'P1' | 'P2',
  category: GapCategory,
  table: HistoricalTableQuality | undefined,
  jobs: CoverageGapJob[],
): GapRow {
  const status = qualityStatus(table);
  const coverage = typeof table?.coverage_pct === 'number' ? `${table.coverage_pct.toFixed(1)}%` : '-';
  const missingCount = table?.missing_date_count;
  const missing = typeof missingCount === 'number'
    ? `${missingCount} 个交易日`
    : table
      ? '暂无明确日期缺口'
      : '暂无质量记录';
  const job = jobs.find((item) => item.table_key === tableKey && ['queued', 'running'].includes(item.status))
    ?? jobs.find((item) => item.table_key === tableKey);
  const action = status === 'passed'
    ? '持续监控'
    : job?.status === 'running' || job?.status === 'queued'
      ? `补齐任务${job.status === 'running' ? '运行中' : '排队中'}`
      : impact === 'P0' ? '优先检查并补齐' : '查看明细后处理';
  return {
    id: `${category}-${tableKey}`,
    category,
    objectKey: tableKey,
    objectLabel: label,
    status,
    impact,
    coverage,
    missing,
    range: rangeValue(table),
    source: table?.sources?.map((item) => textValue(item.source_id ?? item.source)).filter(Boolean).join(', ') || '-',
    action,
    dataLayer: category === 'source' ? 'source_fact' : category === 'sector' ? 'board_capability' : category === 'derived' ? 'derived_materialization' : 'low_frequency_extension',
    dataLayerLabel: CATEGORY_META[category].label,
    reason: table ? textValue(table.coverage_status ?? table.mapping_quality_status, '当前范围内数据可用') : '尚未读取质量记录',
    repairable: Boolean(tableKey && ['trade_calendar_v2', 'stock_basic_v2', 'stock_daily_v2', 'stock_financial_v2', 'sector_daily_v2', 'market_breadth_daily_v2', 'market_moneyflow_daily_v2', 'market_snapshot_daily_v2', 'market_environment_snapshot_v2', 'news_policy_raw_v2', 'theme_score_snapshot_v2', 'theme_stage_snapshot_v2', 'chain_opportunity_snapshot_v2', 'catalyst_event_v2'].includes(tableKey)),
    detail: {
      table_key: tableKey,
      row_count: table?.row_count ?? 0,
      covered_date_count: table?.covered_date_count ?? null,
      expected_date_count: table?.expected_date_count ?? null,
      missing_dates: table?.missing_dates ?? [],
      not_applicable_dates: table?.not_applicable_dates ?? [],
      latest_business_date: table?.latest_business_date ?? table?.max_trade_date ?? null,
      latest_ingested_at: table?.latest_ingested_at ?? table?.latest_fetched_at ?? null,
      latest_update_at: table?.latest_update_at ?? table?.latest_updated_at ?? null,
      quality_status: table?.coverage_status ?? table?.mapping_quality_status ?? null,
      linked_job: job ?? null,
    },
  };
}

function sectorRows(coverage: FullMarketSectorCoverage | null): GapRow[] {
  if (!coverage) {
    return [{
      id: 'sector-status',
      category: 'sector',
      objectKey: 'full_market_sector',
      objectLabel: '全市场板块能力',
      status: 'unknown',
      impact: 'P1',
      coverage: '-',
      missing: '尚未读取板块质量概览',
      range: '-',
      source: '-',
      action: '刷新板块质量概览',
      detail: {},
    }];
  }
  const rows: GapRow[] = [];
  const gaps = coverage.gaps;
  const currentCount = gaps?.current_membership?.length ?? 0;
  const dailyCount = gaps?.daily?.length ?? 0;
  const historicalCount = gaps?.historical_industry?.length ?? 0;
  const total = currentCount + dailyCount + historicalCount;
  const overallStatus: GapStatus = total === 0 && coverage.ready_for_full_market_use ? 'passed' : total > 0 ? 'attention' : 'unknown';
  rows.push({
    id: 'sector-capability-summary',
    category: 'sector',
    objectKey: 'full_market_sector',
    objectLabel: '全市场板块能力总览',
    status: overallStatus,
    impact: 'P1',
    coverage: coverage.ready_for_full_market_use ? '可用于全市场' : '未达到全量可用',
    missing: `${total} 项能力缺口`,
    range: dateValue(coverage.as_of_date),
     source: 'choice_sector_registry_v2 / choice_sector_membership_v2 / sector_daily_canonical_v2',
    action: total === 0 ? '持续监控' : '进入板块能力补齐流程',
    detail: {
      status: coverage.status,
      ready_for_full_market_use: coverage.ready_for_full_market_use,
      blockers: coverage.blockers,
      warnings: coverage.warnings,
      catalog: coverage.catalog,
      current_membership: coverage.current_membership,
      daily: coverage.daily,
      system_daily: coverage.system_daily,
      raw_daily: coverage.gaps.raw_daily,
      historical_industry: coverage.historical_industry,
    },
  });
  const addSectorGap = (key: string, label: string, items: Array<Record<string, unknown>>) => {
    if (!items.length) return;
    rows.push({
      id: `sector-${key}`,
      category: 'sector',
      objectKey: key,
      objectLabel: label,
      status: 'blocked',
      impact: 'P1',
      coverage: '-',
      missing: `${items.length} 项`,
      range: dateValue(coverage.as_of_date),
      source: '全市场板块质量概览',
      action: '查看缺口明细并分批补齐',
      detail: { count: items.length, items },
    });
  };
  addSectorGap('current_membership', '板块当前成员缺口', gaps.current_membership as unknown as Array<Record<string, unknown>>);
  addSectorGap('daily', '板块日行情缺口', gaps.daily as unknown as Array<Record<string, unknown>>);
  if (gaps.historical_industry.length) {
    rows.push({
      id: 'sector-historical_industry',
      category: 'sector',
      objectKey: 'historical_industry',
      objectLabel: '历史行业口径对照待办',
      status: 'attention',
      impact: 'P1',
      coverage: `${coverage.historical_industry.covered_sector_count ?? 0} 个 SW 行业事实`,
      missing: '尚无可复核的 THS 对照',
      range: dateValue(coverage.historical_industry.max_out_date ?? coverage.as_of_date),
       source: '历史 SW/申万区间（独立证据）',
       action: '仅作历史证据查看，不阻断 Choice 当前口径',
      detail: { ...gaps.historical_industry[0], historical_industry: coverage.historical_industry },
    });
  }
  return rows;
}

export function DataGapLedgerPanel({
  quality,
  coverage,
  gapJobs,
  loading,
  onRefresh,
  onAction,
  pipelineRun,
  pipelineLoading,
}: {
  quality: HistoryQualityOverview | null;
  coverage: HistoryQualityCoverage | null;
  gapJobs: CoverageGapJob[];
  loading: boolean;
  onRefresh: () => void;
  onAction: (action: GapAction) => Promise<GapActionResult>;
  pipelineRun: PipelineRun | null;
  pipelineLoading: boolean;
}) {
  const [sectorCoverage, setSectorCoverage] = useState<FullMarketSectorCoverage | null>(null);
  const [sectorLoading, setSectorLoading] = useState(false);
  const [sectorError, setSectorError] = useState<string | null>(null);
  const [crosswalk, setCrosswalk] = useState<SectorTaxonomyCrosswalkOverview | null>(null);
  const [crosswalkError, setCrosswalkError] = useState<string | null>(null);
  const [category, setCategory] = useState<'all' | GapCategory>('all');
  const [status, setStatus] = useState<'all' | GapStatus>('all');
  const [query, setQuery] = useState('');
  const [expandedRows, setExpandedRows] = useState<Set<string>>(new Set());
  const [actionStates, setActionStates] = useState<Record<string, { status: 'running' | 'success' | 'error'; message: string; jobId?: string; jobType?: 'coverage' | 'sector' | 'scheduler' | 'immediate'; beforeCoverage?: string; beforeMissing?: string }>>({});
  const [exceptionActionStates, setExceptionActionStates] = useState<Record<string, { status: 'running' | 'success' | 'error'; message: string }>>({});

  const refreshSectorCoverage = async () => {
    setSectorLoading(true);
    setSectorError(null);
    try {
      const result = await fetchFullMarketSectorCoverage();
      if (!result.ok || !result.data) throw new Error(result.error || '读取板块能力概览失败');
      setSectorCoverage(result.data);
    } catch (error) {
      setSectorError(error instanceof Error ? error.message : '读取板块能力概览失败');
    } finally {
      setSectorLoading(false);
    }
  };

  const refreshSectorCapability = async () => {
    setSectorLoading(true);
    setSectorError(null);
    setCrosswalkError(null);
    const [coverageResult, crosswalkResult] = await Promise.allSettled([
      fetchFullMarketSectorCoverage(),
      fetchSectorTaxonomyCrosswalk(),
    ]);
    if (coverageResult.status === 'rejected') {
      setSectorError(coverageResult.reason instanceof Error ? coverageResult.reason.message : '读取板块能力概览失败');
    } else if (!coverageResult.value.ok || !coverageResult.value.data) {
      setSectorError(coverageResult.value.error || '读取板块能力概览失败');
    } else {
      setSectorCoverage(coverageResult.value.data);
    }
    if (crosswalkResult.status === 'rejected') {
      setCrosswalkError(crosswalkResult.reason instanceof Error ? crosswalkResult.reason.message : '读取口径对照统计失败');
    } else if (!crosswalkResult.value.ok || !crosswalkResult.value.data) {
      setCrosswalkError(crosswalkResult.value.error || '读取口径对照统计失败');
    } else {
      setCrosswalk(crosswalkResult.value.data);
    }
    setSectorLoading(false);
  };

  useEffect(() => {
    void refreshSectorCapability();
  }, []);

  const rows = useMemo(() => {
    const qualityDomainRows = (quality?.quality_domains ?? []).map((domain) => domainGapRow(domain, gapJobs));
    if (qualityDomainRows.length > 0) {
      return [...qualityDomainRows, ...sectorRows(sectorCoverage)];
    }
    const overviewTables = (quality?.tables ?? {}) as Record<string, HistoricalTableQuality | undefined>;
    const coverageTables = new Map((coverage?.tables ?? []).map((item) => [String(item.table_key ?? ''), item]));
    const tableMap: Record<string, HistoricalTableQuality | undefined> = {};
    const table = (key: string) => {
      const overview = overviewTables[key];
      const matrix = coverageTables.get(key);
      if (!overview && !matrix) return undefined;
      return {
        row_count: Number(overview?.row_count ?? matrix?.row_count ?? 0),
        ...(matrix ?? {}),
        ...(overview ?? {}),
      } as HistoricalTableQuality;
    };
    [...SOURCE_TABLES, ...DERIVED_TABLES, ...LOW_FREQUENCY_TABLES].forEach(([key]) => { tableMap[key] = table(key); });
    const sourceRows = [
      ...SOURCE_TABLES.map(([key, label, impact]) => tableGapRow(key, label, impact, 'source', tableMap[key], gapJobs)),
      tableGapRow(
        'trade_calendar_v2',
        '交易日历',
        'P0',
        'source',
        coverage?.calendar ? {
          row_count: coverage.calendar.row_count,
          expected_date_count: coverage.calendar.open_date_count,
          covered_date_count: coverage.calendar.open_date_count,
          coverage_pct: coverage.calendar.calendar_status === 'ready' ? 100 : null,
          coverage_status: coverage.calendar.calendar_status,
          min_trade_date: coverage.calendar.min_trade_date,
          max_trade_date: coverage.calendar.max_trade_date,
          latest_fetched_at: coverage.calendar.latest_fetched_at,
          sources: coverage.calendar.sources,
        } : undefined,
        gapJobs,
      ),
    ];
    const derivedRows = DERIVED_TABLES.map(([key, label, impact]) => tableGapRow(key, label, impact, 'derived', tableMap[key], gapJobs));
    const lowFrequencyRows = LOW_FREQUENCY_TABLES.map(([key, label, impact]) => tableGapRow(key, label, impact, 'low_frequency', tableMap[key], gapJobs));
    return [...sourceRows, ...sectorRows(sectorCoverage), ...derivedRows, ...lowFrequencyRows];
  }, [quality, coverage, sectorCoverage, gapJobs]);

  const filteredRows = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase();
    return rows.filter((row) => {
      if (category !== 'all' && row.category !== category) return false;
      if (status !== 'all' && row.status !== status) return false;
      if (!normalizedQuery) return true;
      return [row.objectKey, row.objectLabel, row.missing, row.source, row.action].join(' ').toLowerCase().includes(normalizedQuery);
    });
  }, [rows, category, status, query]);

  const counts = useMemo(() => ({
    total: rows.length,
    blocked: rows.filter((row) => row.status === 'blocked').length,
    attention: rows.filter((row) => row.status === 'attention').length,
    passed: rows.filter((row) => row.status === 'passed').length,
    knownException: rows.filter((row) => row.status === 'known_exception').length,
  }), [rows]);
  const openExceptionCases = (quality?.exceptions?.cases ?? []).filter(
    (item) => !['resolved', 'dismissed'].includes(item.resolution_state),
  );
  const systemHealthLabel = ({
    passed: '运行正常',
    passed_with_exceptions: '运行正常 · 已隔离例外',
    attention: '运行中 · 需关注',
    blocked: '存在阻断',
  } as Record<string, string>)[quality?.summary?.system_health_status ?? ''] ?? '状态待读取';
  const operationalBlockingCount = quality?.summary?.operational_blocking_domain_count ?? 0;
  const historicalBlockingCount = quality?.summary?.historical_blocking_domain_count ?? 0;

  const toggleRow = (id: string) => {
    setExpandedRows((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const expandAll = filteredRows.length > 0 && filteredRows.every((row) => expandedRows.has(row.id));
  const toggleAll = () => {
    if (expandAll) {
      setExpandedRows((previous) => {
        const next = new Set(previous);
        filteredRows.forEach((row) => next.delete(row.id));
        return next;
      });
    } else {
      setExpandedRows((previous) => new Set([...previous, ...filteredRows.map((row) => row.id)]));
    }
  };

  const runRowAction = async (row: GapRow) => {
    const current = actionStates[row.id];
    if (current?.status === 'running') return;
    if (row.status === 'passed') {
      setActionStates((previous) => ({ ...previous, [row.id]: { status: 'success', message: '当前已覆盖，无需再次执行修复。' } }));
      return;
    }
    setActionStates((previous) => ({
      ...previous,
      [row.id]: { status: 'running', message: '正在创建并启动任务…', beforeCoverage: row.coverage, beforeMissing: row.missing },
    }));
    try {
      const result = await onAction({ category: row.category, objectKey: row.objectKey, objectLabel: row.objectLabel });
      setActionStates((previous) => ({
        ...previous,
        [row.id]: {
          ...previous[row.id],
          status: 'success',
          message: result.message,
          jobId: result.jobId,
          jobType: result.jobType,
        },
      }));
    } catch (error) {
      setActionStates((previous) => ({
        ...previous,
        [row.id]: { status: 'error', message: error instanceof Error ? error.message : '任务启动失败' },
      }));
    }
  };

  const runExceptionInvestigation = async (caseId: string) => {
    const current = exceptionActionStates[caseId];
    if (current?.status === 'running') return;
    setExceptionActionStates((previous) => ({
      ...previous,
      [caseId]: { status: 'running', message: '正在查询官方公开资料并提交结构化复核…' },
    }));
    try {
      const result = await investigateDataExceptionCase(caseId);
      if (!result.ok || !result.data) throw new Error(result.error || '公开资料核验失败');
      const review = result.data.review;
      const message = review.status === 'reviewed'
        ? `已完成：${review.classification || '待分类'} · 置信度 ${Math.round(Number(review.confidence || 0) * 100)}%`
        : review.reason === 'public_source_unavailable'
          ? '公开来源暂不可用，已转人工复核。'
          : '证据不足，已转人工复核。';
      setExceptionActionStates((previous) => ({ ...previous, [caseId]: { status: 'success', message } }));
      onRefresh();
    } catch (error) {
      setExceptionActionStates((previous) => ({
        ...previous,
        [caseId]: { status: 'error', message: error instanceof Error ? error.message : '公开资料核验失败' },
      }));
    }
  };

  useEffect(() => {
    const sectorActions = Object.entries(actionStates).filter(([, state]) => state.jobType === 'sector' && state.jobId && state.status === 'success');
    if (!sectorActions.length) return undefined;
    let cancelled = false;
    const poll = async () => {
      await Promise.all(sectorActions.map(async ([rowId, state]) => {
        if (!state.jobId) return;
        const result = await fetchSectorMembershipBulkJob(state.jobId);
        if (cancelled || !result.ok || !result.data) return;
        const job = result.data.job;
        const terminal = ['succeeded', 'partial', 'failed'].includes(job.status);
        const progress = `${job.processed_sector_count ?? 0}/${job.total_sector_count ?? 0}`;
        const message = terminal
          ? `板块成员任务${job.status === 'succeeded' ? '已完成' : job.status === 'partial' ? '部分完成' : '失败'}：${progress}${job.error_message ? ` · ${job.error_message}` : ''}`
          : `板块成员任务${job.status === 'running' ? '运行中' : '排队中'}：${progress}`;
        setActionStates((previous) => ({
          ...previous,
          [rowId]: { ...previous[rowId], message, jobType: terminal ? undefined : previous[rowId]?.jobType },
        }));
        if (terminal) void refreshSectorCoverage();
      }));
    };
    void poll();
    const timer = window.setInterval(() => { void poll(); }, 2500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [Object.entries(actionStates).map(([id, state]) => `${id}:${state.jobId ?? ''}:${state.jobType ?? ''}:${state.status}`).join('|')]);

  useEffect(() => {
    const coverageActions = Object.entries(actionStates).filter(([, state]) => state.jobType === 'coverage' && state.jobId && state.status === 'success');
    if (!coverageActions.length) return;
    coverageActions.forEach(([rowId, state]) => {
      const job = gapJobs.find((item) => item.job_id === state.jobId);
      if (!job || !['succeeded', 'partial', 'failed'].includes(job.status)) return;
      const row = rows.find((item) => item.id === rowId);
      const afterCoverage = row?.coverage ?? '-';
      const afterMissing = row?.missing ?? '-';
      const resultLabel = job.status === 'succeeded' ? '已完成' : job.status === 'partial' ? '部分完成' : '失败';
      const changed = afterCoverage !== (state.beforeCoverage ?? '-') || afterMissing !== (state.beforeMissing ?? '-');
      if (job.status === 'succeeded' && !changed) {
        setActionStates((previous) => ({
          ...previous,
          [rowId]: { ...previous[rowId], message: '任务已完成，正在刷新质量结果…' },
        }));
        return;
      }
      setActionStates((previous) => ({
        ...previous,
        [rowId]: {
          ...previous[rowId],
          message: `任务${resultLabel}：修复前 ${state.beforeCoverage ?? '-'} / ${state.beforeMissing ?? '-'}，当前 ${afterCoverage} / ${afterMissing}${job.error_message ? ` · ${job.error_message}` : ''}`,
          jobType: undefined,
        },
      }));
    });
  }, [gapJobs, rows, Object.entries(actionStates).map(([id, state]) => `${id}:${state.jobId ?? ''}:${state.jobType ?? ''}:${state.status}`).join('|')]);

  useEffect(() => {
    const schedulerActions = Object.entries(actionStates).filter(([, state]) => state.jobType === 'scheduler' && state.jobId && state.status === 'success');
    if (!schedulerActions.length || !pipelineRun || ['queued', 'running'].includes(pipelineRun.status)) return;
    schedulerActions.forEach(([rowId, state]) => {
      if (state.jobId !== pipelineRun.run_id) return;
      const resultLabel = pipelineRun.status === 'succeeded' ? '已完成' : pipelineRun.status === 'partial' ? '部分完成' : '失败';
      setActionStates((previous) => ({
        ...previous,
        [rowId]: { ...previous[rowId], message: `调度任务${resultLabel}${pipelineRun.error_message ? ` · ${pipelineRun.error_message}` : ''}`, jobType: undefined },
      }));
    });
  }, [pipelineRun?.run_id, pipelineRun?.status, actionStates]);

  return (
    <section className="gap-ledger-page">
      <div className="gap-ledger-hero">
        <div>
          <div className="panel-kicker">V2 DATA GOVERNANCE</div>
          <h2><Database size={19} /> 数据覆盖与缺口</h2>
          <p>将源事实、板块能力、派生物化和低频扩展放在同一张台账中，回答“缺什么、影响什么、下一步怎么处理”。台账本身只读，处理按钮直接调用后端统一修复执行器。</p>
        </div>
        <div className="gap-ledger-hero-meta">
          <span>{systemHealthLabel}</span>
          {operationalBlockingCount > 0 && <span>{operationalBlockingCount} 项核心运行阻断</span>}
          {historicalBlockingCount > 0 && <span>{historicalBlockingCount} 项历史回放缺口</span>}
          {openExceptionCases.length > 0 && <span>{openExceptionCases.length} 条特殊情况已隔离</span>}
          <strong>{counts.blocked + counts.attention}<small> 项待处理</small></strong>
          <span>{quality?.summary?.calendar_latest_date ? `官方最新日 ${dateValue(quality.summary.calendar_latest_date)}` : '官方日期待读取'}</span>
          {pipelineRun && <span>后台任务 {pipelineRun.status === 'running' ? '运行中' : pipelineRun.status === 'queued' ? '排队中' : pipelineRun.status}</span>}
        </div>
      </div>

      <div className="gap-ledger-card-grid">
        {(Object.keys(CATEGORY_META) as GapCategory[]).map((key) => {
          const meta = CATEGORY_META[key];
          const categoryRows = rows.filter((row) => row.category === key);
          const openCount = categoryRows.filter((row) => row.status === 'blocked' || row.status === 'attention').length;
          return (
            <button type="button" className={`gap-ledger-summary-card gap-ledger-summary-card-${meta.className}`} key={key} onClick={() => setCategory(key)}>
              <span>{meta.label}</span>
              <strong>{openCount}</strong>
              <small>{meta.description}</small>
            </button>
          );
        })}
      </div>

      <div className="gap-ledger-toolbar panel">
        <label><Search size={14} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索数据对象、来源或处理建议" /></label>
        <select value={category} onChange={(event) => setCategory(event.target.value as 'all' | GapCategory)}>
          <option value="all">全部缺口分类</option>
          {(Object.keys(CATEGORY_META) as GapCategory[]).map((key) => <option value={key} key={key}>{CATEGORY_META[key].label}</option>)}
        </select>
        <select value={status} onChange={(event) => setStatus(event.target.value as 'all' | GapStatus)}>
          <option value="all">全部状态</option>
          <option value="blocked">阻断</option>
          <option value="attention">需关注</option>
          <option value="known_exception">已知例外</option>
          <option value="passed">已覆盖</option>
          <option value="unknown">待检查</option>
        </select>
        <button type="button" className="quiet-button" onClick={() => { onRefresh(); void refreshSectorCapability(); }} disabled={loading || sectorLoading}>
          <RefreshCw size={14} /> {loading || sectorLoading ? '刷新中' : '刷新台账'}
        </button>
        <button type="button" className="quiet-button" onClick={toggleAll} disabled={!filteredRows.length}>
          {expandAll ? '全部收起' : '全部展开'}
        </button>
      </div>

      <SectorCapabilitySummary coverage={sectorCoverage} crosswalk={crosswalk} />
      {sectorError && <p className="quality-error">板块能力概览：{sectorError}</p>}
      {crosswalkError && <p className="quality-error">口径对照统计：{crosswalkError}</p>}
      <div className="gap-ledger-note"><ShieldAlert size={15} />点击“一键修复”会在当前页面直接创建并启动任务；台账本身不直接写数据，任务进度和失败原因会原地反馈。</div>
      {openExceptionCases.length > 0 && (
        <section className="gap-ledger-exception-panel">
          <div className="gap-ledger-exception-heading">
            <div>
              <strong>已隔离的特殊情况</strong>
              <p>这些对象的源端暂未返回目标记录，属于对象级待核验事项，不会把整个数据域标记为阻断。</p>
            </div>
            <span>{openExceptionCases.length} 条</span>
          </div>
          <div className="gap-ledger-exception-list">
            {openExceptionCases.slice(0, 20).map((item) => (
              <div className="gap-ledger-exception-item" key={item.case_id}>
                <strong>{item.object_key}</strong>
                <span>{item.exception_type} · {item.resolution_state}</span>
                <small>{item.resolution_note ?? '等待公开资料核验'}</small>
                <button
                  type="button"
                  className="quiet-button"
                  onClick={() => void runExceptionInvestigation(item.case_id)}
                  disabled={exceptionActionStates[item.case_id]?.status === 'running'}
                >
                  <Search size={12} />
                  {exceptionActionStates[item.case_id]?.status === 'running' ? '核验中…' : '开始公开资料核验'}
                </button>
                {exceptionActionStates[item.case_id] && (
                  <small className={`gap-ledger-action-message gap-ledger-action-message-${exceptionActionStates[item.case_id].status}`}>
                    {exceptionActionStates[item.case_id].message}
                  </small>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
      <div className="gap-ledger-table-wrap panel">
        <div className="gap-ledger-table-head"><strong>缺口明细</strong><span>{filteredRows.length} / {rows.length} 项 · 阻断 {counts.blocked} · 需关注 {counts.attention} · 已知例外 {counts.knownException} · 已覆盖 {counts.passed}</span></div>
        <div className="gap-ledger-list">
          {filteredRows.map((row) => {
            const expanded = expandedRows.has(row.id);
            const meta = CATEGORY_META[row.category];
            return (
              <article className={`gap-ledger-row ${expanded ? 'expanded' : ''}`} key={row.id}>
                <button type="button" className="gap-ledger-row-main" onClick={() => toggleRow(row.id)} aria-expanded={expanded}>
                  <span className={`gap-ledger-category gap-ledger-category-${meta.className}`}>{meta.label}</span>
                  <span className="gap-ledger-object"><strong>{row.objectLabel}</strong><small><code>{row.objectKey}</code> · {row.source}</small></span>
                  <span className={statusClass(row.status)}>{row.status === 'blocked' ? <ShieldAlert size={13} /> : row.status === 'passed' ? <CheckCircle2 size={13} /> : row.status === 'known_exception' ? <ShieldAlert size={13} /> : <AlertTriangle size={13} />}{statusLabel(row.status)}</span>
                  <span className="gap-ledger-cell"><small>影响</small><b>{row.impact}</b></span>
                  <span className="gap-ledger-cell"><small>覆盖</small><b>{row.coverage}</b></span>
                  <span className="gap-ledger-cell"><small>缺口</small><b>{row.missing}</b></span>
                  <span className="gap-ledger-cell gap-ledger-action"><small>建议</small><b>{row.action}</b></span>
                </button>
                {expanded && (
                  <div className="gap-ledger-detail">
                    <div><span>数据层</span><strong>{row.dataLayerLabel ?? meta.label}</strong></div>
                    <div><span>日期范围</span><strong>{row.range}</strong></div>
                    <div><span>来源</span><strong>{row.source}</strong></div>
                    <div><span>质量结论</span><strong>{row.reason ?? '暂无额外说明'}</strong></div>
                    <div><span>影响门槛</span><strong>{row.detail.blocking_scope === 'historical_replay' ? '仅阻断历史回放' : row.detail.blocking_scope === 'operational' ? '阻断核心运行' : '不适用'}</strong></div>
                    <div className="gap-ledger-detail-action">
                      <span>下一步</span>
                      {row.objectKey === 'historical_industry' ? (
                        <strong className="gap-ledger-readonly-action">等待可复核的历史对照来源</strong>
                      ) : row.repairable === false ? (
                        <strong className="gap-ledger-readonly-action">{row.action} · 当前需人工或来源治理</strong>
                      ) : (
                        <button type="button" className="quiet-button" onClick={() => void runRowAction(row)} disabled={actionStates[row.id]?.status === 'running' || pipelineLoading || ['queued', 'running'].includes(pipelineRun?.status ?? '')}>
                          {actionStates[row.id]?.status === 'running' ? '处理中…' : row.status === 'passed' ? '查看当前质量' : '一键修复'}
                        </button>
                      )}
                      {actionStates[row.id] && <small className={`gap-ledger-action-message gap-ledger-action-message-${actionStates[row.id].status}`}>{actionStates[row.id].message}</small>}
                    </div>
                    <div className="gap-ledger-detail-wide"><span>规则说明</span><strong>{row.ruleNote ?? '暂无规则说明'}</strong></div>
                    <div className="gap-ledger-detail-wide"><span>影响范围</span><strong>{row.impactScope?.length ? row.impactScope.join('、') : '暂无下游影响记录'}</strong></div>
                    <pre>{JSON.stringify(row.detail, null, 2)}</pre>
                  </div>
                )}
              </article>
            );
          })}
          {!filteredRows.length && <div className="gap-ledger-empty">当前筛选条件下没有缺口记录。</div>}
        </div>
      </div>
    </section>
  );
}
