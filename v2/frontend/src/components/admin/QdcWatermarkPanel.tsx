import { useCallback, useEffect, useRef, useState } from 'react';
import {
  CheckCircle2,
  Clock,
  Database,
  PauseCircle,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  AlertTriangle,
} from 'lucide-react';
import {
  fetchQdcWatermarks,
  type PipelineRun,
  type QdcEodUpdateOptions,
  type QdcWatermarkDomain,
  type QdcWatermarksOverview,
  type SchedulerRuntime,
} from '../../api/client';
import {
  BorderBeam,
  MagicCard,
  NumberTicker,
  ShimmerButton,
  SpringSwitch,
  ThinkingOrbs,
  toast,
} from '../ui';

type QdcWatermarkPanelProps = {
  pipelineRun: PipelineRun | null;
  pipelineLoading: boolean;
  runtime: SchedulerRuntime | null;
  onStartQdcSync: (domains?: string[]) => void;
  onStartQdcEodUpdate?: (options: QdcEodUpdateOptions) => void;
};

interface EodStepSummary {
  status?: string;
  effective_trade_date?: string | null;
  llm_calls?: number;
  elapsed_seconds?: number;
  steps?: {
    market_sync?: {
      status?: string;
      total_inserted?: number;
      total_revised?: number;
      total_unchanged?: number;
      failed_domains?: string[];
    };
    domain_snapshots?: {
      status?: string;
      domain_count?: number;
      succeeded_domain_count?: number;
      theme_score_count?: number;
      error?: string;
    };
    news_import?: {
      status?: string;
      matched_count?: number;
      inserted?: number;
      reused?: number;
      skipped_reposts?: number;
      filtered_noise?: number;
      bucket_counts?: Record<string, number>;
      error?: string;
    };
    daily_brief_check?: {
      status?: string;
      brief_status?: string;
      trade_date?: string;
      regime_label?: string;
      sector_observation_count?: number;
      error?: string;
    };
    quant_pit_refresh?: {
      status?: string;
      reason?: string;
      built_years?: number[];
      total_rows?: number;
      error?: string;
    };
  };
}

function statusBadge(domain: QdcWatermarkDomain): { label: string; tone: string } {
  if (domain.paused || domain.status === 'paused') {
    return { label: '已暂停', tone: 'warning' };
  }
  if (domain.status === 'ready') {
    return { label: '已就绪', tone: 'passed' };
  }
  if (domain.status === 'empty') {
    return { label: '未同步', tone: 'muted' };
  }
  return { label: '未配置', tone: 'muted' };
}

function formatNumber(value?: number | null): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-';
  return value.toLocaleString('zh-CN');
}

function formatUtc(value?: string | null): string {
  if (!value) return '-';
  return value.replace('T', ' ').replace(/\.\d+Z$/, ' UTC').replace(/Z$/, ' UTC');
}

function stepToneColor(status: 'idle' | 'running' | 'done' | 'warn' | 'error'): string {
  if (status === 'done') return 'var(--down)';
  if (status === 'running') return 'var(--accent)';
  if (status === 'warn') return 'var(--gold)';
  if (status === 'error') return 'var(--up)';
  return 'var(--fg-muted)';
}

export function QdcWatermarkPanel({
  pipelineRun,
  pipelineLoading,
  runtime,
  onStartQdcSync,
  onStartQdcEodUpdate,
}: QdcWatermarkPanelProps) {
  const [overview, setOverview] = useState<QdcWatermarksOverview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedDomain, setSelectedDomain] = useState<string>('all');
  const [eodIncludeDomains, setEodIncludeDomains] = useState<boolean>(true);
  const [eodIncludeNews, setEodIncludeNews] = useState<boolean>(true);
  const [eodIncludeBrief, setEodIncludeBrief] = useState<boolean>(true);
  const [eodIncludeQuantPit, setEodIncludeQuantPit] = useState<boolean>(false);
  const [eodNewsLimit, setEodNewsLimit] = useState<number>(300);
  const triggeredInSessionRef = useRef<boolean>(false);
  const lastNotifiedKeyRef = useRef<string>('');

  const refreshWatermarks = useCallback(() => {
    setLoading(true);
    setError(null);
    fetchQdcWatermarks()
      .then((res) => {
        if (!res.ok || !res.data) {
          throw new Error(res.error || '读取 QDC 水位失败');
        }
        setOverview(res.data);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    refreshWatermarks();
  }, [refreshWatermarks]);

  const runProfile = String(pipelineRun?.config?.profile || '');
  const isEodRun = pipelineRun?.run_type === 'qdc_eod_update' || runProfile === 'qdc_eod_update';
  const isQdcRun = isEodRun
    || pipelineRun?.run_type === 'qdc_platform_sync'
    || runProfile === 'qdc_platform_sync';
  const isRunActive = Boolean(pipelineRun && ['queued', 'running'].includes(pipelineRun.status));

  const eodSummary = isEodRun
    ? ((pipelineRun?.summary?.qdc_eod_update ?? null) as EodStepSummary | null)
    : null;

  useEffect(() => {
    if (isQdcRun && pipelineRun && ['succeeded', 'partial', 'failed'].includes(pipelineRun.status)) {
      refreshWatermarks();
      const notifyKey = `${pipelineRun.run_id}:${pipelineRun.status}`;
      if (triggeredInSessionRef.current && lastNotifiedKeyRef.current !== notifyKey) {
        lastNotifiedKeyRef.current = notifyKey;
        const label = isEodRun ? '今日盘后一键更新（0 LLM）' : 'QDC 增量同步';
        const inserted = eodSummary?.steps?.market_sync?.total_inserted ?? 0;
        const revised = eodSummary?.steps?.market_sync?.total_revised ?? 0;
        const newsInserted = eodSummary?.steps?.news_import?.inserted;
        const detailParts = [
          eodSummary?.effective_trade_date ? `交易日 ${eodSummary.effective_trade_date}` : null,
          `同步 +${formatNumber(inserted)} / 改 ${formatNumber(revised)}`,
          typeof newsInserted === 'number' ? `新闻新入库 ${newsInserted} 条` : null,
          'LLM 调用 0 次',
        ].filter(Boolean);
        if (pipelineRun.status === 'succeeded') {
          toast.success(`${label}完成`, { description: detailParts.join(' · ') });
        } else if (pipelineRun.status === 'partial') {
          toast.warning(`${label}部分完成`, { description: detailParts.join(' · ') });
        } else {
          toast.error(`${label}失败`, { description: pipelineRun.error_message || detailParts.join(' · ') });
        }
      }
    }
  }, [isQdcRun, isEodRun, pipelineRun?.run_id, pipelineRun?.status, pipelineRun?.error_message, eodSummary, refreshWatermarks]);

  const domains = overview?.domain_list ?? [];
  const autoEnabled = Boolean(runtime?.enabled);

  const triggerSync = () => {
    triggeredInSessionRef.current = true;
    onStartQdcSync(selectedDomain === 'all' ? undefined : [selectedDomain]);
  };

  const triggerEodUpdate = () => {
    if (!onStartQdcEodUpdate) return;
    triggeredInSessionRef.current = true;
    const boundedLimit = Math.max(1, Math.min(1000, Number.isFinite(eodNewsLimit) ? Math.floor(eodNewsLimit) : 300));
    onStartQdcEodUpdate({
      domains: selectedDomain === 'all' ? undefined : [selectedDomain],
      include_domain_snapshots: eodIncludeDomains,
      include_news_import: eodIncludeNews,
      news_limit: boundedLimit,
      exclude_reposts: true,
      include_brief_check: eodIncludeBrief,
      include_quant_pit_refresh: eodIncludeQuantPit,
    });
  };

  // Compute 5-step studio progress states strictly from real pipelineRun & overview
  const marketStepStatus: 'idle' | 'running' | 'done' | 'warn' | 'error' = isRunActive && isEodRun
    ? 'running'
    : eodSummary?.steps?.market_sync?.status === 'succeeded'
      ? 'done'
      : eodSummary?.steps?.market_sync?.status === 'partial'
        ? 'warn'
        : eodSummary?.steps?.market_sync?.status === 'failed'
          ? 'error'
          : 'idle';

  const domainStepStatus: 'idle' | 'running' | 'done' | 'warn' | 'error' = !eodIncludeDomains
    ? 'idle'
    : isRunActive && isEodRun
      ? 'running'
      : eodSummary?.steps?.domain_snapshots?.status === 'succeeded'
        ? 'done'
        : eodSummary?.steps?.domain_snapshots?.status === 'skipped'
          ? 'idle'
          : eodSummary?.steps?.domain_snapshots?.error || eodSummary?.steps?.domain_snapshots?.status === 'degraded'
            ? 'warn'
            : 'idle';

  const newsStepStatus: 'idle' | 'running' | 'done' | 'warn' | 'error' = !eodIncludeNews
    ? 'idle'
    : isRunActive && isEodRun
      ? 'running'
      : eodSummary?.steps?.news_import?.status === 'succeeded' || eodSummary?.steps?.news_import?.status === 'ok'
        ? 'done'
        : eodSummary?.steps?.news_import?.status === 'skipped'
          ? 'idle'
          : eodSummary?.steps?.news_import?.error
            ? 'warn'
            : eodSummary?.steps?.news_import?.status
              ? 'done'
              : 'idle';

  const briefStepStatus: 'idle' | 'running' | 'done' | 'warn' | 'error' = !eodIncludeBrief
    ? 'idle'
    : isRunActive && isEodRun
      ? 'running'
      : eodSummary?.steps?.daily_brief_check?.status === 'succeeded' || eodSummary?.steps?.daily_brief_check?.status === 'ok'
        ? 'done'
        : eodSummary?.steps?.daily_brief_check?.error
          ? 'warn'
          : eodSummary?.steps?.daily_brief_check?.status
            ? 'done'
            : 'idle';

  const quantPitStepStatus: 'idle' | 'running' | 'done' | 'warn' | 'error' = !eodIncludeQuantPit
    ? 'idle'
    : isRunActive && isEodRun
      ? 'running'
      : eodSummary?.steps?.quant_pit_refresh?.status === 'succeeded'
        ? 'done'
        : eodSummary?.steps?.quant_pit_refresh?.status === 'skipped'
          ? 'idle'
          : eodSummary?.steps?.quant_pit_refresh?.error || eodSummary?.steps?.quant_pit_refresh?.status === 'degraded'
            ? 'warn'
            : 'idle';

  const quantLake = overview?.quant_lake_status ?? null;
  const newsBuckets = eodSummary?.steps?.news_import?.bucket_counts;
  const newsBucketSummary = newsBuckets
    ? `直${newsBuckets.direct ?? 0}/图${newsBuckets.graph ?? 0}/宏${newsBuckets.macro ?? 0}/余${newsBuckets.rest ?? 0}`
    : '';

  const fiveSteps = [
    {
      index: '01',
      title: '9 域增量同步',
      status: marketStepStatus,
      detail: eodSummary?.steps?.market_sync
        ? `+${formatNumber(eodSummary.steps.market_sync.total_inserted)} 新增 / ${formatNumber(eodSummary.steps.market_sync.total_revised)} 修订`
        : selectedDomain === 'all'
          ? '覆盖全部 9 域行情与参考'
          : `定向同步 ${selectedDomain}`,
    },
    {
      index: '02',
      title: '领域快照刷新（0 LLM）',
      status: domainStepStatus,
      detail: !eodIncludeDomains
        ? '已关闭（跳过领域快照）'
        : eodSummary?.steps?.domain_snapshots
          ? `${eodSummary.steps.domain_snapshots.succeeded_domain_count ?? 0}/${eodSummary.steps.domain_snapshots.domain_count ?? 0} 域 · 题材 ${eodSummary.steps.domain_snapshots.theme_score_count ?? 0}`
          : 'QDC 0-LLM 刷新全领域分数与阶段',
    },
    {
      index: '03',
      title: 'imai_news 四桶清洗',
      status: newsStepStatus,
      detail: !eodIncludeNews
        ? '已关闭（跳过入库）'
        : eodSummary?.steps?.news_import
          ? `新 ${eodSummary.steps.news_import.inserted ?? 0} / 复用 ${eodSummary.steps.news_import.reused ?? 0}${newsBucketSummary ? ` · ${newsBucketSummary}` : ''}`
          : `cls/em/ths/cctv 去转发 · 上限 ${eodNewsLimit} 条`,
    },
    {
      index: '04',
      title: '盘后简报只读校验',
      status: briefStepStatus,
      detail: !eodIncludeBrief
        ? '已关闭（跳过校验）'
        : eodSummary?.steps?.daily_brief_check
          ? `${eodSummary.steps.daily_brief_check.regime_label || eodSummary.steps.daily_brief_check.status} · ${eodSummary.steps.daily_brief_check.trade_date || eodSummary.effective_trade_date || '-'}`
          : '只读校验市场环境与板块覆盖',
    },
    {
      index: '05',
      title: '量化 PIT 面板（可选）',
      status: quantPitStepStatus,
      detail: !eodIncludeQuantPit
        ? `默认关闭（当前湖 ${quantLake?.pit_ready ? `${quantLake.latest_year} 年就绪` : '未建'}）`
        : eodSummary?.steps?.quant_pit_refresh
          ? `已建 ${(eodSummary.steps.quant_pit_refresh.built_years ?? []).join(', ') || '-'} · ${formatNumber(eodSummary.steps.quant_pit_refresh.total_rows)} 行`
          : '已勾选：刷新 quant_lake PIT 分区',
    },
  ];

  return (
    <article className="panel qdc-watermark-panel" id="qdc-watermark-board" data-panel="qdc-watermarks">
      <div className="panel-title split">
        <span>
          <Database size={18} />
          <div>
            <h2>QDC 9 域统一水位与盘后工作台</h2>
            <small>
              严格只读查询 qdc_market.sqlite（进入本页零写库、零全库历史扫描）；自动调度当前为{' '}
              <strong>{autoEnabled ? '已开启' : '关闭（仅显式手动触发）'}</strong>
            </small>
          </div>
        </span>
        <div className="action-row">
          <label className="qdc-domain-select-label">
            <span>同步域：</span>
            <select
              aria-label="选择 QDC 同步域"
              value={selectedDomain}
              onChange={(event) => setSelectedDomain(event.target.value)}
              disabled={pipelineLoading || isRunActive}
            >
              <option value="all">全部 9 域</option>
              {domains.map((item) => (
                <option key={item.domain} value={item.domain}>
                  {item.label} ({item.domain})
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="quiet-button"
            disabled={loading}
            onClick={refreshWatermarks}
          >
            <RefreshCw size={14} />
            {loading ? '读取中...' : '刷新水位（只读）'}
          </button>
          <button
            type="button"
            className="quiet-button"
            disabled={pipelineLoading || isRunActive || !overview?.configured}
            onClick={triggerSync}
          >
            <Play size={14} />
            {isRunActive && !isEodRun ? '同步执行中...' : '仅 QDC 增量同步'}
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {/* 5 High-density MagicCard KPI tiles */}
      <div
        className="qdc-watermark-summary-strip grid gap-2.5 mb-4"
        style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))' }}
      >
        <MagicCard className="rounded-xl p-3">
          <span className="text-[11px] block" style={{ color: 'var(--fg-muted)' }}>就绪域数</span>
          <strong className="text-lg font-bold block mt-0.5 tabular" style={{ color: 'var(--fg-primary)' }}>
            {overview ? (
              <>
                <NumberTicker value={overview.ready_count} decimals={0} />
                <span className="text-xs font-medium ml-1" style={{ color: 'var(--fg-muted)' }}>
                  / {overview.domain_count}
                </span>
              </>
            ) : '-'}
          </strong>
        </MagicCard>
        <MagicCard className="rounded-xl p-3">
          <span className="text-[11px] block" style={{ color: 'var(--fg-muted)' }}>最新行情交易日</span>
          <strong className="text-lg font-bold block mt-0.5 tabular" style={{ color: 'var(--accent)' }}>
            {overview?.latest_trade_day || '-'}
          </strong>
        </MagicCard>
        <MagicCard className="rounded-xl p-3">
          <span className="text-[11px] block" style={{ color: 'var(--fg-muted)' }}>累计事实行数</span>
          <strong className="text-lg font-bold block mt-0.5 tabular" style={{ color: 'var(--fg-primary)' }}>
            {typeof overview?.total_row_count === 'number' ? (
              <NumberTicker value={overview.total_row_count} decimals={0} />
            ) : '-'}
          </strong>
        </MagicCard>
        <MagicCard className="rounded-xl p-3">
          <span className="text-[11px] block" style={{ color: 'var(--fg-muted)' }}>暂停产品域</span>
          <strong
            className="text-lg font-bold block mt-0.5 tabular"
            style={{ color: (overview?.paused_count ?? 0) > 0 ? 'var(--gold)' : 'var(--fg-primary)' }}
          >
            {overview ? <NumberTicker value={overview.paused_count} decimals={0} /> : '-'}
          </strong>
        </MagicCard>
        <MagicCard className="rounded-xl p-3">
          <span className="text-[11px] block" style={{ color: 'var(--fg-muted)' }}>自动调度状态</span>
          <strong
            className="text-sm font-bold block mt-1.5"
            style={{ color: autoEnabled ? 'var(--gold)' : 'var(--down)' }}
          >
            {autoEnabled ? '运行中' : '已关闭（手动）'}
          </strong>
        </MagicCard>
        <MagicCard className="rounded-xl p-3" data-panel="quant-lake-status">
          <span className="text-[11px] block" style={{ color: 'var(--fg-muted)' }}>量化 PIT 列式湖</span>
          <strong
            className="text-sm font-bold block mt-1 tabular"
            style={{ color: quantLake?.pit_ready ? 'var(--down)' : 'var(--fg-muted)' }}
          >
            {quantLake?.pit_ready
              ? `${quantLake.pit_years.join(',')} 年 (${quantLake.pit_total_mb} MB)`
              : quantLake?.status === 'missing_directory'
                ? '目录未配置'
                : '暂无分区'}
          </strong>
          <small className="text-[10.5px] block tabular" style={{ color: 'var(--fg-muted)' }}>
            风格 {quantLake?.style_factor_count ?? 0} · NLP {quantLake?.nlp_factor_count ?? 0}
          </small>
        </MagicCard>
      </div>

      {/* BorderBeam EOD Update Studio (0 LLM) */}
      {onStartQdcEodUpdate && (
        <BorderBeam active={Boolean(overview?.configured)} className="mb-4">
          <div
            className="qdc-eod-workflow-card p-4 rounded-[14.5px]"
            data-panel="qdc-eod-update"
            style={{ background: 'var(--surface-1-solid)' }}
          >
            <div className="flex flex-wrap items-center justify-between gap-4 mb-3.5">
              <div className="flex items-center gap-3 min-w-0">
                <ThinkingOrbs
                  mode={isRunActive && isEodRun ? 'orbit' : 'wave'}
                  size={44}
                  boost={isRunActive && isEodRun ? 2.1 : 0.7}
                />
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Sparkles size={15} style={{ color: 'var(--accent)' }} />
                    <strong className="text-sm" style={{ color: 'var(--fg-primary)' }}>
                      今日盘后一键更新工作台（qdc_eod_update · 0 LLM 费用）
                    </strong>
                    <span
                      className="text-[11px] px-2 py-0.5 rounded-full font-semibold"
                      style={{
                        background: 'rgba(16, 185, 129, 0.14)',
                        border: '1px solid rgba(16, 185, 129, 0.32)',
                        color: 'var(--down)',
                      }}
                    >
                      LLM Calls = {eodSummary?.llm_calls ?? 0}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mt-2 text-xs" style={{ color: 'var(--fg-secondary)' }}>
                    <label className="inline-flex items-center gap-2 cursor-pointer">
                      <SpringSwitch
                        checked={eodIncludeDomains}
                        disabled={pipelineLoading || isRunActive}
                        onChange={setEodIncludeDomains}
                        ariaLabel="刷新领域快照"
                      />
                      <span>刷新领域快照（默认开）</span>
                    </label>
                    <label className="inline-flex items-center gap-2 cursor-pointer">
                      <SpringSwitch
                        checked={eodIncludeNews}
                        disabled={pipelineLoading || isRunActive}
                        onChange={setEodIncludeNews}
                        ariaLabel="导入清洗新闻"
                      />
                      <span>导入清洗新闻（默认开）</span>
                    </label>
                    <label className="inline-flex items-center gap-1.5 tabular">
                      <span style={{ color: 'var(--fg-muted)' }}>上限</span>
                      <input
                        type="number"
                        min={1}
                        max={1000}
                        value={eodNewsLimit}
                        disabled={!eodIncludeNews || pipelineLoading || isRunActive}
                        onChange={(event) => setEodNewsLimit(Number(event.target.value))}
                        className="w-16 px-2 py-0.5 rounded-lg text-xs"
                        style={{
                          background: 'var(--surface-2)',
                          border: '1px solid var(--border-subtle)',
                          color: 'var(--fg-primary)',
                        }}
                      />
                      <span style={{ color: 'var(--fg-muted)' }}>条</span>
                    </label>
                    <label className="inline-flex items-center gap-2 cursor-pointer">
                      <SpringSwitch
                        checked={eodIncludeBrief}
                        disabled={pipelineLoading || isRunActive}
                        onChange={setEodIncludeBrief}
                        ariaLabel="盘后简报只读校验"
                      />
                      <span>盘后简报只读校验</span>
                    </label>
                    <label
                      className="inline-flex items-center gap-2 cursor-pointer"
                      data-toggle="eod-quant-pit-refresh"
                    >
                      <SpringSwitch
                        checked={eodIncludeQuantPit}
                        disabled={pipelineLoading || isRunActive}
                        onChange={setEodIncludeQuantPit}
                        ariaLabel="刷新量化 PIT 面板"
                      />
                      <span>刷新量化 PIT 面板（默认关）</span>
                    </label>
                  </div>
                </div>
              </div>

              <ShimmerButton
                type="button"
                disabled={pipelineLoading || isRunActive || !overview?.configured}
                onClick={triggerEodUpdate}
              >
                <Play size={14} />
                {isRunActive && isEodRun ? '盘后更新执行中...' : '执行今日盘后一键更新'}
              </ShimmerButton>
            </div>

            {/* 5-Step Pipeline Progress Cards */}
            <div
              className="grid gap-2.5"
              data-panel="qdc-eod-steps"
              style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))' }}
            >
              {fiveSteps.map((step) => {
                const color = stepToneColor(step.status);
                return (
                  <div
                    key={step.index}
                    className="rounded-xl p-3 flex flex-col gap-1 transition-colors"
                    style={{
                      background: 'var(--surface-2)',
                      border: `1px solid ${step.status === 'running' ? 'var(--accent)' : 'var(--border-subtle)'}`,
                    }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-bold tracking-wider tabular" style={{ color }}>
                        STEP {step.index}
                      </span>
                      {step.status === 'done' ? (
                        <CheckCircle2 size={14} style={{ color }} />
                      ) : step.status === 'warn' || step.status === 'error' ? (
                        <AlertTriangle size={14} style={{ color }} />
                      ) : (
                        <Clock size={13} style={{ color }} />
                      )}
                    </div>
                    <strong className="text-xs font-semibold" style={{ color: 'var(--fg-primary)' }}>
                      {step.title}
                    </strong>
                    <small className="text-[11px] tabular leading-snug" style={{ color: 'var(--fg-muted)' }}>
                      {step.detail}
                    </small>
                  </div>
                );
              })}
            </div>
          </div>
        </BorderBeam>
      )}

      {isQdcRun && pipelineRun && (
        <div
          className="qdc-sync-run-banner rounded-xl px-3.5 py-2.5 mb-3.5 text-xs tabular"
          style={{
            background: 'var(--surface-2)',
            border: '1px solid var(--border-subtle)',
            color: 'var(--fg-secondary)',
          }}
        >
          <ShieldCheck size={14} className="inline mr-1.5 align-text-bottom" style={{ color: 'var(--accent)' }} />
          <strong style={{ color: 'var(--fg-primary)' }}>
            {isEodRun ? '最近一次盘后一键更新：' : '最近一次 QDC 同步任务：'}
          </strong>
          <code>{pipelineRun.run_id.slice(0, 8)}</code> · 状态 <strong style={{ color: 'var(--fg-primary)' }}>{pipelineRun.status}</strong>
          {eodSummary && (
            <span>
              {' '}· 交易日 <strong style={{ color: 'var(--fg-primary)' }}>{eodSummary.effective_trade_date || '-'}</strong>
              {' '}· 同步 +{formatNumber(eodSummary.steps?.market_sync?.total_inserted)} / 改 {formatNumber(eodSummary.steps?.market_sync?.total_revised)}
              {eodSummary.steps?.news_import && (
                <>
                  {' '}· 新闻入库 {eodSummary.steps.news_import.status}
                  {typeof eodSummary.steps.news_import.inserted === 'number' && (
                    <>（新 {eodSummary.steps.news_import.inserted} / 复用 {eodSummary.steps.news_import.reused ?? 0}，0 LLM）</>
                  )}
                </>
              )}
              {eodSummary.steps?.daily_brief_check && (
                <>
                  {' '}· 简报校验 {eodSummary.steps.daily_brief_check.status}
                  {eodSummary.steps.daily_brief_check.regime_label && (
                    <>（{eodSummary.steps.daily_brief_check.regime_label}）</>
                  )}
                </>
              )}
            </span>
          )}
          {pipelineRun.error_message && <span> · {pipelineRun.error_message}</span>}
        </div>
      )}

      <div className="table-scroll">
        <table className="data-table qdc-watermark-table w-full border-collapse text-xs">
          <thead>
            <tr>
              <th className="text-left p-2.5">核心域</th>
              <th className="text-left p-2.5">状态</th>
              <th className="text-left p-2.5">平台更新日</th>
              <th className="text-left p-2.5">事实日期范围</th>
              <th className="text-right p-2.5">累计行数</th>
              <th className="text-left p-2.5">暂停状态</th>
              <th className="text-left p-2.5">缺项与口径摘要</th>
            </tr>
          </thead>
          <tbody>
            {domains.map((item) => {
              const badge = statusBadge(item);
              const dateRange = item.source_min_day || item.source_max_day
                ? `${item.source_min_day || '-'} ~ ${item.source_max_day || '-'}`
                : '-';
              return (
                <tr
                  key={item.domain}
                  data-qdc-domain={item.domain}
                  style={{ borderTop: '1px solid var(--border-subtle)' }}
                >
                  <td className="p-2.5">
                    <strong style={{ color: 'var(--fg-primary)' }}>{item.label}</strong>
                    <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                      <code>{item.domain}</code>
                    </div>
                  </td>
                  <td className="p-2.5">
                    <span className={`pill pill-${badge.tone}`}>{badge.label}</span>
                  </td>
                  <td className="p-2.5 whitespace-nowrap tabular">{formatUtc(item.platform_updated_at)}</td>
                  <td className="p-2.5 whitespace-nowrap tabular">{dateRange}</td>
                  <td className="p-2.5 text-right tabular font-medium">{formatNumber(item.row_count)}</td>
                  <td className="p-2.5">
                    {item.paused ? (
                      <span style={{ color: 'var(--gold)' }}>
                        <PauseCircle size={13} className="inline mr-1 align-text-bottom" />
                        {item.pause_reason || '已暂停'}
                      </span>
                    ) : (
                      <span style={{ color: 'var(--fg-secondary)' }}>正常</span>
                    )}
                  </td>
                  <td className="p-2.5" style={{ color: 'var(--fg-secondary)' }}>{item.gap_summary}</td>
                </tr>
              );
            })}
            {!loading && domains.length === 0 && (
              <tr>
                <td colSpan={7} className="p-4 text-center" style={{ color: 'var(--fg-muted)' }}>
                  未读取到 QDC 水位记录
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </article>
  );
}
