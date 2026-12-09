import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Database,
  RefreshCw,
  Search,
  ShieldCheck,
} from 'lucide-react';
import {
  auditChoiceSectorMembership,
  createSchedulerRun,
  fetchChoiceSectorCatalogRecord,
  fetchChoiceSourceBoundaries,
  fetchFullMarketSectorCoverage,
  fetchSchedulerRun,
  fetchSchedulerRuns,
  fetchSystemSectorDailyQuality,
  runFullMarketSectorAudit,
  type FullMarketSectorCoverage,
  type SystemSectorDailyQuality,
  type FullMarketSectorAuditReport,
  type ChoiceSectorAuditResult,
  type ChoiceSourceBoundary,
  type PipelineRun,
} from '../api/client';

function statusLabel(status: string | undefined) {
  return ({
    passed: '通过',
    ready: '可写入',
    succeeded: '已完成',
    degraded: '部分可用',
    partial: '待继续',
    pending: '待执行',
    queued: '排队中',
    running: '运行中',
    failed: '失败',
  } as Record<string, string>)[status ?? ''] ?? status ?? '未知';
}

function statusClass(status: string | undefined) {
  if (status === 'passed' || status === 'ready' || status === 'succeeded') return 'succeeded';
  if (status === 'degraded' || status === 'partial' || status === 'pending' || status === 'queued' || status === 'running') return 'partial';
  return 'failed';
}

function today() {
  return new Date().toISOString().slice(0, 10);
}

function sourceLabel(sourceId: string) {
  if (sourceId === 'choice/sector/catalog') return 'Choice 固定目录';
  if (sourceId === 'choice/sector/daily') return 'Choice 板块日行情';
  if (sourceId === 'choice/sector/membership') return 'Choice 当前成分';
  if (sourceId === 'choice/sector/history') return 'Choice 行业历史成分';
  if (sourceId === 'derived/sector_daily_canonical_v1') return '系统板块口径';
  return sourceId;
}

function coverageValue(value: unknown) {
  return typeof value === 'number' ? value.toLocaleString() : String(value ?? '-');
}

function coveragePercent(value: unknown) {
  return typeof value === 'number' ? `${value.toFixed(2)}%` : '-';
}

function coverageStatusClass(status: unknown) {
  return statusClass(typeof status === 'string' ? status : undefined);
}

function sectorTypeLabel(value: string) {
  return ({ industry: '行业', concept: '概念', board: '板块' } as Record<string, string>)[value] ?? value;
}

function gapReasonLabel(value: string) {
  return ({
    no_membership_fact: '没有严格成员事实',
    latest_task_failed: '最近任务失败',
    latest_task_incomplete: '最近任务未完成',
    no_task_for_selected_date: '没有对应日期任务',
    source_no_observation: '来源未返回板块行情',
    system_unresolved_sector_daily: '系统口径仍缺少成员或个股行情证据',
    no_historical_interval: '没有历史成分区间',
    catalog_identity_alignment_required: '缺少可复核的跨口径对照',
  } as Record<string, string>)[value] ?? value;
}

export function FullMarketSectorPanel() {
  const [auditDate, setAuditDate] = useState(today());
  const [audit, setAudit] = useState<FullMarketSectorAuditReport | null>(null);
  const [auditLoading, setAuditLoading] = useState(false);
  const [coverage, setCoverage] = useState<FullMarketSectorCoverage | null>(null);
  const [choiceSystemQuality, setChoiceSystemQuality] = useState<SystemSectorDailyQuality | null>(null);
  const [coverageLoading, setCoverageLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [choiceRuns, setChoiceRuns] = useState<PipelineRun[]>([]);
  const [selectedChoiceRunId, setSelectedChoiceRunId] = useState('');
  const [selectedChoiceRun, setSelectedChoiceRun] = useState<PipelineRun | null>(null);
  const [choiceRunsLoading, setChoiceRunsLoading] = useState(false);
  const [choiceRunLoading, setChoiceRunLoading] = useState(false);
  const [choiceUpdateDate, setChoiceUpdateDate] = useState(today());
  const [choiceUpdateMessage, setChoiceUpdateMessage] = useState<string | null>(null);
  const [choiceSectorType, setChoiceSectorType] = useState<'concept' | 'industry'>('industry');
  const [choiceSectorCode, setChoiceSectorCode] = useState('004001');
  const [choiceSectorName, setChoiceSectorName] = useState('农林牧渔');
  const [choiceAsOfDate, setChoiceAsOfDate] = useState(today());
  const [choiceAudit, setChoiceAudit] = useState<ChoiceSectorAuditResult | null>(null);
  const [choiceAuditLoading, setChoiceAuditLoading] = useState(false);
  const [choiceCatalogLoading, setChoiceCatalogLoading] = useState(false);
  const [choiceCatalogMessage, setChoiceCatalogMessage] = useState<string | null>(null);
  const [choiceSourceBoundaries, setChoiceSourceBoundaries] = useState<ChoiceSourceBoundary[]>([]);

  const refreshChoiceRuns = async () => {
    setChoiceRunsLoading(true);
    try {
      const response = await fetchSchedulerRuns(50);
      if (!response.ok || !response.data) throw new Error(response.error ?? 'Choice 更新任务读取失败');
      const runs = (response.data.runs ?? []).filter((run) =>
        run.task_names.includes('choice_sector_membership_update')
        || run.task_names.includes('choice_sector_canonical_update'),
      );
      setChoiceRuns(runs);
      if (!selectedChoiceRunId && runs[0]) setSelectedChoiceRunId(runs[0].run_id);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Choice 更新任务读取失败');
    } finally {
      setChoiceRunsLoading(false);
    }
  };

  const refreshCoverage = async () => {
    setCoverageLoading(true);
    try {
      const [coverageResponse, choiceQualityResponse, boundaryResponse] = await Promise.all([
        fetchFullMarketSectorCoverage(),
        fetchSystemSectorDailyQuality({ sectorSourceId: 'choice/sector' }),
        fetchChoiceSourceBoundaries(),
      ]);
      if (!coverageResponse.ok || !coverageResponse.data) throw new Error(coverageResponse.error ?? '板块覆盖读取失败');
      if (!choiceQualityResponse.ok || !choiceQualityResponse.data) throw new Error(choiceQualityResponse.error ?? 'Choice 板块口径读取失败');
      if (!boundaryResponse.ok || !boundaryResponse.data) throw new Error(boundaryResponse.error ?? 'Choice 历史边界读取失败');
      setCoverage(coverageResponse.data);
      setChoiceSystemQuality(choiceQualityResponse.data);
      setChoiceSourceBoundaries(boundaryResponse.data.boundaries ?? []);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '板块覆盖读取失败');
    } finally {
      setCoverageLoading(false);
    }
  };

  const loadSelectedChoiceRun = async (runId: string) => {
    if (!runId) return;
    try {
      const response = await fetchSchedulerRun(runId);
      if (!response.ok || !response.data) throw new Error(response.error ?? 'Choice 更新任务详情读取失败');
      setSelectedChoiceRun(response.data);
      setChoiceRuns((current) => current.map((run) => run.run_id === runId ? response.data! : run));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Choice 更新任务详情读取失败');
    }
  };

  useEffect(() => {
    void refreshChoiceRuns();
    void refreshCoverage();
  }, []);

  useEffect(() => {
    if (!selectedChoiceRunId) return undefined;
    void loadSelectedChoiceRun(selectedChoiceRunId);
    const timer = window.setInterval(() => {
      if (selectedChoiceRun?.status === 'running' || selectedChoiceRun?.status === 'queued') void loadSelectedChoiceRun(selectedChoiceRunId);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [selectedChoiceRunId, selectedChoiceRun?.status]);

  useEffect(() => {
    const code = choiceSectorCode.trim();
    if (!/^\d{4,12}$/.test(code)) {
      setChoiceCatalogMessage(code ? '请输入 4-12 位数字板块代码。' : null);
      return undefined;
    }
    let active = true;
    const timer = window.setTimeout(async () => {
      setChoiceCatalogLoading(true);
      try {
        const response = await fetchChoiceSectorCatalogRecord({ sectorType: choiceSectorType, sectorCode: code });
        if (!active) return;
        if (!response.ok) {
          setChoiceCatalogMessage(response.error ?? 'Choice 目录匹配失败。');
          return;
        }
        const record = response.data?.sector;
        if (!record) {
          setChoiceCatalogMessage('Choice 目录未找到该代码，名称可手动填写。');
          return;
        }
        setChoiceSectorName(record.board_name);
        setChoiceCatalogMessage(`已自动匹配：${record.board_name}`);
      } catch (caught) {
        if (active) setChoiceCatalogMessage(caught instanceof Error ? caught.message : 'Choice 目录匹配失败。');
      } finally {
        if (active) setChoiceCatalogLoading(false);
      }
    }, 300);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [choiceSectorCode, choiceSectorType]);

  const startAudit = async () => {
    if (!auditDate) return;
    setAuditLoading(true);
    setError(null);
    try {
      const response = await runFullMarketSectorAudit({ tradeDates: [auditDate] });
      if (!response.ok || !response.data) throw new Error(response.error ?? '全市场板块审计失败');
      setAudit(response.data);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '全市场板块审计失败');
    } finally {
      setAuditLoading(false);
    }
  };

  const startChoiceUpdate = async () => {
    if (!choiceUpdateDate) return;
    if (!window.confirm(`确认开始 ${choiceUpdateDate} 的 Choice 板块成员和 canonical 指标更新？`)) return;
    setChoiceRunLoading(true);
    setError(null);
    setChoiceUpdateMessage(null);
    try {
      const response = await createSchedulerRun({
        profile: 'legacy',
        tasks: ['choice_sector_membership_update', 'choice_sector_canonical_update'],
        choiceSectorAsOfDate: choiceUpdateDate,
        choiceSectorDryRun: false,
        choiceSectorMaxRetries: 2,
      });
      if (!response.ok || !response.data) throw new Error(response.error ?? 'Choice 更新任务创建失败');
      setSelectedChoiceRunId(response.data.run_id);
      setSelectedChoiceRun(response.data);
      setChoiceUpdateMessage(`已创建 Choice 更新任务：${response.data.run_id}`);
      await refreshChoiceRuns();
      await refreshCoverage();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Choice 更新任务创建失败');
    } finally {
      setChoiceRunLoading(false);
    }
  };

  const runChoiceAudit = async () => {
    if (!choiceSectorCode || !choiceAsOfDate) return;
    setChoiceAuditLoading(true);
    setError(null);
    try {
      const response = await auditChoiceSectorMembership({
        sectorType: choiceSectorType,
        sectorCode: choiceSectorCode.trim(),
        sectorName: choiceSectorName.trim() || undefined,
        asOfDate: choiceAsOfDate,
      });
      if (!response.ok || !response.data) throw new Error(response.error ?? 'Choice 成员核验失败');
      setChoiceAudit(response.data);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Choice 成员核验失败');
    } finally {
      setChoiceAuditLoading(false);
    }
  };

  const auditMember = audit?.sources.find((source) => source.source_id === 'choice/sector/membership');

  return (
    <section className="full-market-sector-panel">
      <div className="source-section-heading">
        <Database size={16} />
        <span>全市场板块</span>
        <small>目录、当前成分和任务进度</small>
      </div>

      <article className="panel full-sector-coverage-card">
        <div className="panel-title split">
          <span><ShieldCheck size={17} /><h2>本地事实覆盖</h2></span>
          <button type="button" onClick={() => void refreshCoverage()} disabled={coverageLoading} title="刷新覆盖概览">
            <RefreshCw size={14} />{coverageLoading ? '读取中' : '刷新'}
          </button>
        </div>
        {coverage ? (
          <>
            <div className="full-sector-coverage-grid">
              <div className="full-sector-coverage-item">
                <span>板块目录</span>
                <strong>{coverageValue(coverage.catalog.sector_count)}</strong>
                <small>行业 {coverageValue(coverage.catalog.by_type.industry?.sector_count)} · 概念 {coverageValue(coverage.catalog.by_type.concept?.sector_count)} · 其他 {coverageValue(coverage.catalog.by_type.board?.sector_count)}</small>
              </div>
              <div className="full-sector-coverage-item">
                <span>板块日行情</span>
                <strong>{coveragePercent(coverage.system_daily?.coverage_pct ?? coverage.daily.coverage_pct)}</strong>
                <small>{coverageValue(coverage.daily.trade_date)} · {coverageValue(coverage.system_daily?.resolved_sector_count ?? coverage.daily.covered_sector_count)} / {coverageValue(coverage.system_daily?.expected_sector_count ?? coverage.daily.expected_sector_count)} 个板块</small>
              </div>
              <div className="full-sector-coverage-item">
                <span>当前成分</span>
                <strong>{coverage.current_membership.selected_date ?? '-'}</strong>
                <small>行业 {coverageValue(coverage.current_membership.by_type.industry?.covered_sector_count)} / {coverageValue(coverage.current_membership.by_type.industry?.expected_sector_count)} · 概念 {coverageValue(coverage.current_membership.by_type.concept?.covered_sector_count)} / {coverageValue(coverage.current_membership.by_type.concept?.expected_sector_count)}</small>
              </div>
              <div className="full-sector-coverage-item">
                <span>历史行业来源</span>
                <strong>{coverage.historical_industry.identity_alignment_status === 'unavailable' ? coverageValue(coverage.historical_industry.covered_sector_count) : coveragePercent(coverage.historical_industry.coverage_pct)}</strong>
                <small>{coverage.historical_industry.identity_alignment_status === 'unavailable' ? `已存 ${coverageValue(coverage.historical_industry.covered_sector_count)} 个来源行业 · 当前目录 ${coverageValue(coverage.historical_industry.expected_sector_count)} 个，暂无代码对照` : `${coverageValue(coverage.historical_industry.covered_sector_count)} / ${coverageValue(coverage.historical_industry.expected_sector_count)} 个行业`}</small>
              </div>
            </div>
            <div className="full-sector-coverage-status">
              <span className={`pill pill-${coverageStatusClass(coverage.status)}`}>{statusLabel(coverage.status)}</span>
              {coverage.daily.missing_amount_count ? <small>成交额字段缺失 {coverageValue(coverage.daily.missing_amount_count)} 条，属于来源能力缺口</small> : null}
               {coverage.system_daily ? <small>Choice 系统板块口径：已解析 {coverageValue(coverage.system_daily.resolved_sector_count)} / {coverageValue(coverage.system_daily.expected_sector_count)}，其中 canonical 指标 {coverageValue(coverage.system_daily.canonical_sector_count)} 条；不混用 THS/SW</small> : null}
              {coverage.blockers.length > 0 ? <small>板块完整使用阻断项：{coverage.blockers.join('、')}</small> : <small>当前板块覆盖层没有阻断项。</small>}
              <small className="full-sector-coverage-impact">
                 当前页面的业务计算只使用 Choice 固定目录和 canonical 指标；历史 SW/THS 仅作为独立来源证据展示。
              </small>
            </div>
            <details className="full-sector-gap-ledger" open={choiceSourceBoundaries.length > 0}>
              <summary>Choice 历史源边界 · {choiceSourceBoundaries.length} 条</summary>
              {choiceSourceBoundaries.length ? (
                <div className="full-sector-boundary-list">
                  {choiceSourceBoundaries.map((boundary) => (
                    <div className="full-sector-boundary-card" key={boundary.case_id}>
                      <div className="full-sector-boundary-head">
                        <strong>{boundary.stock_code} · Choice 行业历史边界</strong>
                        <span className="pill pill-succeeded">已确认</span>
                      </div>
                      <div className="full-sector-metrics">
                        <span>不可用区间 {boundary.boundary_start} → {boundary.boundary_end}</span>
                        <span>可验证起点 {boundary.observed_available_start ?? '未记录'}</span>
                      </div>
                      <small className="full-sector-coverage-impact">
                        这是来源可观测边界，不代表停牌或系统故障。全市场审计会排除该区间；显式股票历史核验仍保持严格门槛，不用其他口径补造。
                      </small>
                    </div>
                  ))}
                </div>
              ) : <p className="muted">当前没有已确认的 Choice 历史源边界。</p>}
            </details>
            <details className="full-sector-gap-ledger" open={choiceSystemQuality?.status !== 'passed'}>
              <summary>
                Choice 系统板块口径 · {choiceSystemQuality ? statusLabel(choiceSystemQuality.status) : '读取中'}
              </summary>
              {choiceSystemQuality ? (
                <div className="full-sector-coverage-status">
                  <span className={`pill pill-${coverageStatusClass(choiceSystemQuality.status)}`}>{statusLabel(choiceSystemQuality.status)}</span>
                  <small>目标日 {choiceSystemQuality.trade_date ?? '暂无日期'}</small>
                  <small>指标 {coverageValue(choiceSystemQuality.metric_sector_count ?? choiceSystemQuality.canonical_sector_count)} / {coverageValue(choiceSystemQuality.expected_sector_count)}</small>
                  <small>确认空集 {coverageValue(choiceSystemQuality.confirmed_empty_count ?? 0)}</small>
                  <small>已处理 {coverageValue(choiceSystemQuality.resolved_sector_count)} / {coverageValue(choiceSystemQuality.expected_sector_count)} · 覆盖 {coveragePercent(choiceSystemQuality.coverage_pct)}</small>
                  <small className="full-sector-coverage-impact">此处只读取 Choice 成员生成的 canonical 结果，不混用 THS/SW 行情；确认空集是已核验的无成员板块，不生成指标行。</small>
                </div>
              ) : <p className="muted">正在读取 Choice 系统板块口径。</p>}
            </details>
            <details className="full-sector-gap-ledger" open={coverage.gaps.summary.total > 0}>
              <summary>缺口台账 · {coverage.gaps.summary.total} 项</summary>
              <div className="full-sector-gap-summary">
                <span>当前成分 {coverage.gaps.summary.current_membership_count}</span>
                <span>日行情 {coverage.gaps.summary.daily_count}</span>
                <span>历史行业 {coverage.gaps.summary.historical_industry_count}</span>
              </div>
              <div className="full-sector-gap-groups">
                <details open={coverage.gaps.summary.current_membership_count > 0}>
                  <summary>当前成分 · {coverage.gaps.summary.current_membership_count}</summary>
                  <div className="full-sector-gap-list">
                    {coverage.gaps.current_membership.map((gap) => (
                      <div className="full-sector-gap-row" key={`membership-${gap.sector_type}-${gap.sector_code}`}>
                        <span><strong>{gap.sector_name}</strong><small>{sectorTypeLabel(gap.sector_type)} · {gap.sector_code}</small></span>
                        <em>{gapReasonLabel(gap.reason)}</em>
                        <small>{gap.latest_error_type ?? gap.latest_task_status ?? '未找到任务记录'}{gap.latest_raw_member_count != null ? ` · 匹配 ${coverageValue(gap.latest_matched_stock_count)} / ${coverageValue(gap.latest_raw_member_count)}` : ''}</small>
                      </div>
                    ))}
                    {!coverage.gaps.current_membership.length && <p className="muted">当前日期的行业与概念成员已覆盖。</p>}
                  </div>
                </details>
                <details open={coverage.gaps.summary.daily_count > 0}>
                  <summary>板块日行情 · {coverage.gaps.summary.daily_count}</summary>
                  <div className="full-sector-gap-list">
                    {coverage.gaps.daily.map((gap) => (
                      <div className="full-sector-gap-row" key={`daily-${gap.sector_type}-${gap.sector_code}`}>
                        <span><strong>{gap.sector_name}</strong><small>{sectorTypeLabel(gap.sector_type)} · {gap.sector_code}</small></span>
                        <em>{gapReasonLabel(gap.reason)}</em>
                      </div>
                    ))}
                    {!coverage.gaps.daily.length && <p className="muted">选定日期的板块日行情已覆盖。</p>}
                  </div>
                </details>
                <details open={coverage.gaps.summary.historical_industry_count > 0}>
                  <summary>历史行业对照 · {coverage.gaps.summary.historical_industry_count}</summary>
                  <div className="full-sector-gap-list">
                    {coverage.gaps.historical_industry.map((gap) => (
                      <div className="full-sector-gap-row" key={`history-${gap.sector_type}-${gap.sector_code}`}>
                        <span><strong>{gap.sector_name}</strong><small>{gap.sector_code}</small></span>
                        <em>{gapReasonLabel(gap.reason)}</em>
                      </div>
                    ))}
                    {!coverage.gaps.historical_industry.length && <p className="muted">行业历史成分区间已覆盖。</p>}
                  </div>
                </details>
              </div>
            </details>
          </>
        ) : <p className="muted">正在读取本地板块事实覆盖。</p>}
      </article>

      <div className="full-sector-grid">
        <article className="panel full-sector-card">
          <div className="panel-title split">
            <span><ShieldCheck size={17} /><h2>来源审计</h2></span>
            <span className={`pill pill-${statusClass(audit?.status)}`}>{statusLabel(audit?.status)}</span>
          </div>
          <div className="full-sector-inline-form">
            <label>交易日<input type="date" value={auditDate} onChange={(event) => setAuditDate(event.target.value)} /></label>
            <button type="button" onClick={() => void startAudit()} disabled={auditLoading || !auditDate}>
              <Search size={14} />{auditLoading ? '审计中' : '只读审计'}
            </button>
          </div>
          {audit ? (
            <div className="full-sector-source-list">
              {audit.sources.map((source) => (
                <div className="full-sector-source-row" key={source.source_id}>
                  <span><strong>{sourceLabel(source.source_id)}</strong><small>{source.source_id} · {source.scope}</small></span>
                  <em className={`pill pill-${statusClass(source.status)}`}>{statusLabel(source.status)}</em>
                  <b>{source.row_count?.toLocaleString() ?? '-'}</b>
                </div>
              ))}
            </div>
          ) : <p className="muted">选择日期后执行只读审计。</p>}
          {auditMember && (
            <div className="full-sector-capability-note">
              <AlertTriangle size={14} />
              当前成分 {String(auditMember.capabilities?.current_snapshot_ready ? '可用' : '不可用')} · 历史日期化成员 {String(auditMember.capabilities?.dated_membership_ready ? '可用' : '暂不可用')}
            </div>
          )}
        </article>

        <article className="panel full-sector-card">
          <div className="panel-title"><Database size={17} /><h2>Choice 固定目录</h2></div>
          <p className="full-sector-stat">系统业务口径固定使用项目内 893 条 Choice 行业与概念目录。目录身份不会由 THS/SW 回填覆盖。</p>
          <div className="full-sector-metrics">
            <span>目录 {coverage ? coverageValue(coverage.catalog.sector_count) : '读取中'}</span>
            <span>行业 {coverage ? coverageValue(coverage.catalog.by_type.industry?.sector_count) : '-'}</span>
            <span>概念 {coverage ? coverageValue(coverage.catalog.by_type.concept?.sector_count) : '-'}</span>
            <span>来源 choice/sector</span>
          </div>
          <p className="full-sector-success">目录为固定身份层；新增目录需先更新项目目录文件并重新验收，不提供旧 THS 目录回填入口。</p>
        </article>
      </div>

      <article className="panel full-sector-card">
        <div className="panel-title split">
          <span><Search size={17} /><h2>Choice 独立成员校验</h2></span>
          <span className={`pill pill-${statusClass(choiceAudit?.status)}`}>{statusLabel(choiceAudit?.status)}</span>
        </div>
         <p className="full-sector-stat">只读核对指定日期的 Choice 板块成员与本地 A 股主表，不写入成员事实。</p>
        <div className="full-sector-inline-form">
          <label>类型<select value={choiceSectorType} onChange={(event) => setChoiceSectorType(event.target.value as 'concept' | 'industry')}><option value="industry">行业</option><option value="concept">概念</option></select></label>
          <label>Choice 板块代码<input value={choiceSectorCode} onChange={(event) => { setChoiceSectorCode(event.target.value.replace(/\D/g, '')); setChoiceSectorName(''); setChoiceCatalogMessage(null); setChoiceAudit(null); }} placeholder="如 004001" /></label>
          <label>板块名称<input value={choiceSectorName} onChange={(event) => setChoiceSectorName(event.target.value)} placeholder="可选，仅用于展示" /></label>
          <label>截至日期<input type="date" value={choiceAsOfDate} onChange={(event) => setChoiceAsOfDate(event.target.value)} /></label>
          <button type="button" onClick={() => void runChoiceAudit()} disabled={choiceAuditLoading || !choiceSectorCode || !choiceAsOfDate}>
            <Search size={14} />{choiceAuditLoading ? '核验中' : '只读核验'}
          </button>
        </div>
        <p className="full-sector-stat">{choiceCatalogLoading ? 'Choice 目录匹配中…' : choiceCatalogMessage ?? '输入代码后自动匹配板块名称。'}</p>
        {choiceAudit ? (
          <>
            <div className="full-sector-metrics">
              <span>原始成员 {coverageValue(choiceAudit.row_count)}</span>
              <span>可用 A 股 {coverageValue(choiceAudit.usable_row_count)}</span>
              <span>主表匹配 {coveragePercent((choiceAudit.capabilities.stock_master_match_rate_pct ?? 0))}</span>
              <span>排除范围外 {coverageValue(choiceAudit.capabilities.excluded_non_a_share_count)}</span>
              <span>ST 观察板块 {choiceAudit.capabilities.st_membership ? '是' : '否'}</span>
            </div>
            <div className="full-sector-capability-note">
              <AlertTriangle size={14} />
              板块日行情：{choiceAudit.capabilities.board_daily_quote_supported ? '已验证' : '未验证'}。{choiceAudit.capabilities.board_daily_quote_reason}
            </div>
            {(choiceAudit.unmatched_stock_codes?.length ?? 0) > 0 && <p className="quality-error">本地主表未匹配：{choiceAudit.unmatched_stock_codes?.join('、')}</p>}
            <details className="full-sector-gap-ledger">
              <summary>查看成员样本 · {choiceAudit.sample?.length ?? 0} 条</summary>
              <div className="full-sector-gap-list">
                {(choiceAudit.sample ?? []).map((row, index) => (
                  <div className="full-sector-gap-row" key={`${String(row.stock_code ?? '')}-${index}`}>
                    <span><strong>{String(row.stock_code ?? '-')}</strong><small>{String(row.sector_name ?? choiceAudit.sector_name ?? '-')}</small></span>
                    <em>{String(row.as_of_date ?? choiceAudit.latest_date ?? '-')}</em>
                  </div>
                ))}
              </div>
            </details>
          </>
        ) : <p className="muted">输入 Choice 板块代码和日期后执行只读核验。</p>}
      </article>

      <article className="panel full-sector-card full-sector-membership-card">
        <div className="panel-title split">
          <span><RefreshCw size={17} /><h2>Choice 板块更新任务</h2></span>
          <button type="button" onClick={() => void refreshChoiceRuns()} disabled={choiceRunsLoading} title="刷新任务">
            <RefreshCw size={14} />{choiceRunsLoading ? '读取中' : '刷新'}
          </button>
        </div>
        <p className="full-sector-stat">按指定交易日执行 Choice 成员观察，再生成 canonical 板块指标。任务直接写入 Choice 专用事实表，不经过 THS/SW 成员批任务。</p>
        <div className="full-sector-inline-form">
          <label>目标交易日<input type="date" value={choiceUpdateDate} onChange={(event) => setChoiceUpdateDate(event.target.value)} /></label>
          <button type="button" className="primary" onClick={() => void startChoiceUpdate()} disabled={choiceRunLoading || !choiceUpdateDate}>
            <Database size={14} />{choiceRunLoading ? '创建中' : '开始 Choice 更新'}
          </button>
        </div>
        {choiceUpdateMessage && <p className="full-sector-success">{choiceUpdateMessage}</p>}
        <div className="full-sector-job-layout">
          <div className="full-sector-job-list">
            <strong>最近 Choice 任务</strong>
            {choiceRuns.map((run) => (
              <button type="button" key={run.run_id} className={run.run_id === selectedChoiceRunId ? 'full-sector-job-row active' : 'full-sector-job-row'} onClick={() => setSelectedChoiceRunId(run.run_id)}>
                <span><b>{String(run.config.choice_sector_as_of_date ?? run.requested_at).slice(0, 10)}</b><small>{run.run_id}</small></span>
                <em className={`pill pill-${statusClass(run.status)}`}>{statusLabel(run.status)}</em>
              </button>
            ))}
            {!choiceRuns.length && <p className="muted">暂无 Choice 更新任务。</p>}
          </div>
          <div className="full-sector-job-detail">
            {selectedChoiceRun ? (
              <>
                <div className="full-sector-job-detail-head">
                  <div><strong>Choice 更新任务</strong><small>{selectedChoiceRun.run_id} · {selectedChoiceRun.task_names.join('、')}</small></div>
                  <span className={`pill pill-${statusClass(selectedChoiceRun.status)}`}>{statusLabel(selectedChoiceRun.status)}</span>
                </div>
                <div className="full-sector-metrics">
                  <span>目标日 {String(selectedChoiceRun.config.choice_sector_as_of_date ?? '-')}</span>
                  <span>开始 {String(selectedChoiceRun.started_at ?? '-').slice(0, 19)}</span>
                  <span>结束 {String(selectedChoiceRun.finished_at ?? '-').slice(0, 19)}</span>
                </div>
                <details className="full-sector-item-details" open={selectedChoiceRun.status !== 'succeeded'}>
                  <summary>任务结果</summary>
                  <pre className="full-sector-json-preview">{JSON.stringify(selectedChoiceRun.summary ?? {}, null, 2)}</pre>
                  {selectedChoiceRun.error_message && <p className="quality-error">{selectedChoiceRun.error_message}</p>}
                </details>
              </>
            ) : <p className="muted">创建或选择一个 Choice 更新任务查看结果。</p>}
          </div>
        </div>
      </article>
      {error && <p className="quality-error">{error}</p>}
    </section>
  );
}
