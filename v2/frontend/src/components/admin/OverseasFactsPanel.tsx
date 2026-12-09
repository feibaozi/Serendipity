import { useCallback, useEffect, useMemo, useState } from 'react';
import { BarChart3, Database, Globe2, History, Play, RefreshCw } from 'lucide-react';
import {
  fetchOverseasFactCatalog,
  fetchOverseasFactCoverage,
  fetchOverseasFactContextLinks,
  fetchOverseasFactMetrics,
  fetchOverseasFactReplayReadiness,
  type PipelineRun,
  type OverseasFactCatalog,
  type OverseasFactCoverage,
  type OverseasFactContextLink,
  type OverseasFactMetric,
  type OverseasFactReplayReadiness,
} from '../../api/client';
import { historyDate } from '../../utils/display';

function dateValue(value: Date) {
  return value.toISOString().slice(0, 10);
}

function defaultStartDate() {
  const value = new Date();
  value.setDate(value.getDate() - 30);
  return dateValue(value);
}

function statusLabel(status?: string) {
  if (status === 'passed') return '已覆盖';
  if (status === 'partial') return '部分覆盖';
  if (status === 'blocked') return '暂无覆盖';
  return status || '未检查';
}

function trendLabel(value: string) {
  if (value === 'uptrend') return '上行';
  if (value === 'downtrend') return '下行';
  if (value === 'range') return '震荡';
  return '历史不足';
}

function metricValue(value: number | null, suffix = '') {
  return value == null ? '—' : `${value.toFixed(2)}${suffix}`;
}

export function OverseasFactsPanel({
  pipelineRun,
  pipelineLoading,
  error: pipelineError,
  onStartPipeline,
}: {
  pipelineRun: PipelineRun | null;
  pipelineLoading: boolean;
  error?: string | null;
  onStartPipeline: (tradeDate?: string, profile?: 'core_daily' | 'daily_closeout' | 'legacy', tasks?: string[], endDate?: string) => void;
}) {
  const [startDate, setStartDate] = useState(defaultStartDate);
  const [endDate, setEndDate] = useState(() => dateValue(new Date()));
  const [replayAsOfDate, setReplayAsOfDate] = useState(() => dateValue(new Date()));
  const [catalog, setCatalog] = useState<OverseasFactCatalog | null>(null);
  const [coverage, setCoverage] = useState<OverseasFactCoverage | null>(null);
  const [loading, setLoading] = useState(true);
  const [coverageLoading, setCoverageLoading] = useState(false);
  const [metrics, setMetrics] = useState<Record<string, OverseasFactMetric[]>>({});
  const [metricsLoading, setMetricsLoading] = useState(false);
  const [contextLinks, setContextLinks] = useState<OverseasFactContextLink[]>([]);
  const [contextLinksLoading, setContextLinksLoading] = useState(false);
  const [replayReadiness, setReplayReadiness] = useState<OverseasFactReplayReadiness | null>(null);
  const [replayReadinessLoading, setReplayReadinessLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCatalog = useCallback(async () => {
    setLoading(true);
    setError(null);
    const response = await fetchOverseasFactCatalog();
    if (!response.ok || !response.data) {
      setError(response.error || '海外事实目录加载失败。');
      setLoading(false);
      return;
    }
    setCatalog(response.data);
    setLoading(false);
  }, []);

  const loadCoverage = useCallback(async () => {
    if (!startDate || !endDate) return;
    setCoverageLoading(true);
    setError(null);
    const response = await fetchOverseasFactCoverage({ startDate, endDate });
    if (!response.ok || !response.data) {
      setError(response.error || '海外事实覆盖查询失败。');
      setCoverageLoading(false);
      return;
    }
    setCoverage(response.data);
    setCoverageLoading(false);
  }, [endDate, startDate]);

  const loadMetrics = useCallback(async () => {
    if (!startDate || !endDate) return;
    setMetricsLoading(true);
    setError(null);
    const response = await fetchOverseasFactMetrics({ startDate, endDate });
    if (!response.ok || !response.data) {
      setError(response.error || '海外事实派生指标查询失败。');
      setMetricsLoading(false);
      return;
    }
    setMetrics(response.data.by_series);
    setMetricsLoading(false);
  }, [endDate, startDate]);

  const loadContextLinks = useCallback(async () => {
    if (!startDate || !endDate) return;
    setContextLinksLoading(true);
    setError(null);
    const response = await fetchOverseasFactContextLinks({ startDate, endDate });
    if (!response.ok || !response.data) {
      setError(response.error || '海外事实解释关联查询失败。');
      setContextLinksLoading(false);
      return;
    }
    setContextLinks(response.data.links);
    setContextLinksLoading(false);
  }, [endDate, startDate]);

  const loadReplayReadiness = useCallback(async () => {
    if (!startDate || !endDate || !replayAsOfDate) return;
    setReplayReadinessLoading(true);
    setError(null);
    const response = await fetchOverseasFactReplayReadiness({
      startDate,
      endDate,
      asOfDate: replayAsOfDate,
    });
    if (!response.ok || !response.data) {
      setError(response.error || '海外事实历史截断检查失败。');
      setReplayReadinessLoading(false);
      return;
    }
    setReplayReadiness(response.data);
    setReplayReadinessLoading(false);
  }, [endDate, replayAsOfDate, startDate]);

  useEffect(() => { void loadCatalog(); }, [loadCatalog]);

  const coverageBySeries = useMemo(() => coverage?.by_series ?? {}, [coverage]);
  const isRunning = pipelineLoading;

  return (
    <div id='source-overseas-facts' className='source-section-block overseas-facts-page'>
      <div className='source-section-heading'>
        <Globe2 size={16} />
        <span>海外事实</span>
        <small>商品与宏观序列的独立事实层，不参与国内闭环准入</small>
      </div>
      <div className='overseas-facts-hero'>
        <div>
          <strong>当前固定目录</strong>
          <p>先验证来源稳定性与日期覆盖，再决定是否接入评分和简报。当前支持 COMEX/NYMEX 商品与美国 10 年期国债收益率。</p>
        </div>
        <div className='overseas-facts-hero-badge'><Database size={15} />独立事实层</div>
      </div>
      <div className='overseas-facts-toolbar'>
        <label>查询区间</label>
        <input type='date' value={startDate} max={endDate || undefined} onChange={(event) => setStartDate(event.target.value)} />
        <span className='muted'>至</span>
        <input type='date' value={endDate} min={startDate || undefined} onChange={(event) => setEndDate(event.target.value)} />
        <label>历史截点</label>
        <input type='date' value={replayAsOfDate} min={startDate || undefined} max={endDate || undefined} onChange={(event) => setReplayAsOfDate(event.target.value)} />
        <button type='button' className='quiet-button' disabled={coverageLoading || !startDate || !endDate} onClick={() => void loadCoverage()}>
          <RefreshCw size={15} className={coverageLoading ? 'spin' : undefined} />查询覆盖
        </button>
        <button type='button' className='quiet-button' disabled={metricsLoading || !startDate || !endDate} onClick={() => void loadMetrics()}>
          <BarChart3 size={15} className={metricsLoading ? 'spin' : undefined} />查询派生指标
        </button>
        <button type='button' className='quiet-button' disabled={contextLinksLoading || !startDate || !endDate} onClick={() => void loadContextLinks()}>
          <Globe2 size={15} className={contextLinksLoading ? 'spin' : undefined} />查询解释关联
        </button>
        <button type='button' className='quiet-button' disabled={replayReadinessLoading || !startDate || !endDate || !replayAsOfDate} onClick={() => void loadReplayReadiness()}>
          <History size={15} className={replayReadinessLoading ? 'spin' : undefined} />验证历史截断
        </button>
        <button type='button' className='quiet-button' disabled={isRunning || !startDate || !endDate} onClick={() => onStartPipeline(startDate, 'legacy', ['overseas_fact_context_linkage_update'], endDate)}>
          <Play size={15} />生成解释关联
        </button>
        <button type='button' className='quiet-button' disabled={isRunning || !startDate || !endDate} onClick={() => onStartPipeline(startDate, 'legacy', ['overseas_fact_update'], endDate)}>
          <Play size={15} />执行一次更新
        </button>
        <button type='button' className='quiet-button' disabled={isRunning || !startDate || !endDate} onClick={() => onStartPipeline(startDate, 'legacy', ['overseas_fact_metrics_update'], endDate)}>
          <Play size={15} />计算派生指标
        </button>
      </div>
      <div className='overseas-facts-note'>日期按各来源实际观测日判断；来源休市或无观测会记录为“正常空档”，不等同于缺失。“执行一次更新”只抓取并写入海外事实，不触发题材评分、LLM 或每日简报。</div>
      {(pipelineLoading || pipelineRun) && (
        <div className='overseas-facts-run-status'>
          <strong>{pipelineLoading ? '正在创建海外事实任务' : `任务状态：${pipelineRun?.status || '未知'}`}</strong>
          {pipelineRun && <span>运行号：{pipelineRun.run_id} · 任务：{pipelineRun.task_names.join('、')}</span>}
        </div>
      )}
      {pipelineError && <div className='inline-error'>{pipelineError}</div>}
      <section className='overseas-facts-metrics'>
        <div className='overseas-facts-subheading'>
          <strong>确定性派生指标</strong>
          <span>1日/5日变化、5/20观测均线、60观测分位数；不进入国内评分或每日闭环。</span>
        </div>
        {metricsLoading && <div className='panel-loading'>查询派生指标中</div>}
        {!metricsLoading && Object.keys(metrics).length === 0 && <div className='overseas-facts-empty'>尚未查询派生指标。先点击“计算派生指标”，再点击“查询派生指标”。</div>}
        {!metricsLoading && Object.keys(metrics).length > 0 && (
          <div className='overseas-facts-metric-grid'>
            {Object.entries(metrics).map(([seriesId, rows]) => {
              const latest = rows[rows.length - 1];
              return latest ? (
                <article className='overseas-facts-metric-card' key={seriesId}>
                  <div className='overseas-facts-metric-title'><strong>{latest.series_name}</strong><span>{latest.trade_date}</span></div>
                  <div className='overseas-facts-metric-values'>
                    <span>最新值 <b>{metricValue(latest.base_value)}</b></span>
                    <span>1日 <b>{metricValue(latest.change_1d_pct, '%')}</b></span>
                    <span>5日 <b>{metricValue(latest.change_5d_pct, '%')}</b></span>
                    <span>MA5 <b>{metricValue(latest.moving_avg_5)}</b></span>
                    <span>MA20 <b>{metricValue(latest.moving_avg_20)}</b></span>
                    <span>60日分位 <b>{metricValue(latest.percentile_60, '%')}</b></span>
                  </div>
                  <div className='overseas-facts-metric-foot'>趋势：{trendLabel(latest.trend_label)} · {latest.quality_status} · {latest.lookback_observation_count} 个观测</div>
                  <details className='overseas-facts-details'><summary>查看时间序列</summary><div>{rows.map((row) => `${row.trade_date} ${metricValue(row.base_value)} / ${trendLabel(row.trend_label)}`).join('；')}</div></details>
                </article>
              ) : null;
            })}
          </div>
        )}
      </section>
      <section className='overseas-facts-links'>
        <div className='overseas-facts-subheading'>
          <strong>解释关联</strong>
          <span>仅使用显式规则把海外派生指标连接到领域或产业链节点，不直接改写评分。</span>
        </div>
        {contextLinksLoading && <div className='panel-loading'>查询解释关联中</div>}
        {!contextLinksLoading && contextLinks.length === 0 && (
          <div className='overseas-facts-empty'>尚未查询到已配置关联。未登记映射的海外序列仍可正常保留和展示，不代表数据失败。</div>
        )}
        {!contextLinksLoading && contextLinks.length > 0 && (
          <div className='overseas-facts-link-list'>
            {contextLinks.map((link) => {
              const targetLabel = link.target_type === 'domain' ? '领域' : link.target_type === 'theme' ? '题材' : '产业链节点';
              const rationale = String(link.evidence?.rationale || '未填写关联依据');
              return (
                <article className='overseas-facts-link-row' key={link.link_id}>
                  <div className='overseas-facts-link-main'>
                    <strong>{link.series_name}</strong>
                    <span>{link.trade_date} · {link.series_id} · {link.relation_type}</span>
                  </div>
                  <div className='overseas-facts-link-target'><b>{targetLabel}</b><span>{link.target_id}</span></div>
                  <div className='overseas-facts-link-confidence'>置信度 {metricValue(link.confidence * 100, '%')}</div>
                  <details className='overseas-facts-details'>
                    <summary>查看依据</summary>
                    <div>{rationale}</div>
                    <div>规则：{link.mapping_rule_id} · 指标版本：{link.metric_version} · 质量：{link.quality_status}</div>
                  </details>
                </article>
              );
            })}
          </div>
        )}
      </section>
      <section className='overseas-facts-replay'>
        <div className='overseas-facts-subheading'>
          <strong>历史回放截断验收</strong>
          <span>只读检查海外派生指标和解释关联是否严格截止到历史截点。</span>
        </div>
        {!replayReadinessLoading && !replayReadiness && <div className='overseas-facts-empty'>尚未执行历史截断检查。</div>}
        {replayReadinessLoading && <div className='panel-loading'>检查历史截断中</div>}
        {!replayReadinessLoading && replayReadiness && (
          <div className={`overseas-facts-replay-result status-${replayReadiness.status}`}>
            <div className='overseas-facts-replay-head'>
              <strong>{replayReadiness.status === 'passed' ? '截断通过' : '截断阻断'}</strong>
              <span>{replayReadiness.start_date} 至 {replayReadiness.end_date} · 截点 {replayReadiness.as_of_date}</span>
            </div>
            <div className='overseas-facts-replay-grid'>
              <span>派生指标可见 <b>{replayReadiness.metric_rows_visible}</b> / 区间 {replayReadiness.metric_rows_in_window}</span>
              <span>未来指标排除 <b>{replayReadiness.metric_rows_excluded_future}</b></span>
              <span>解释关联可见 <b>{replayReadiness.link_rows_visible}</b> / 区间 {replayReadiness.link_rows_in_window}</span>
              <span>未来关联排除 <b>{replayReadiness.link_rows_excluded_future}</b></span>
            </div>
            <div className='overseas-facts-replay-foot'>
              最新可见指标日 {replayReadiness.latest_visible_metric_date || '—'} · 最新可见关联日 {replayReadiness.latest_visible_link_date || '—'} · {replayReadiness.consumption_policy}
            </div>
            {replayReadiness.blocking_reasons.length > 0 && <div className='inline-error'>{replayReadiness.blocking_reasons.join('、')}</div>}
          </div>
        )}
      </section>
      {loading ? <div className='panel-loading'>加载海外事实目录中</div> : (
        <div className='overseas-facts-grid'>
          {(catalog?.series ?? []).map((series) => {
            const item = coverageBySeries[series.series_id];
            return (
              <article className='overseas-facts-row' key={series.series_id}>
                <div className='overseas-facts-row-main'>
                  <strong>{series.series_name}</strong>
                  <span>{series.series_id} · {series.category === 'macro' ? '宏观' : '商品'} · {series.frequency} · {series.value_unit}</span>
                </div>
                <div className='overseas-facts-row-source'>{series.source_id}</div>
                <div className={`overseas-facts-status status-${item?.status || 'unknown'}`}>
                  <strong>{item ? statusLabel(item.status) : '未查询'}</strong>
                  {item && <small>{item.covered_date_count}/{item.expected_date_count} 天 · 观测 {item.coverage_pct.toFixed(1)}% · resolved {item.resolution_pct?.toFixed(1) ?? item.coverage_pct.toFixed(1)}%</small>}
                </div>
                <details className='overseas-facts-details'>
                  <summary>字段与缺口</summary>
                  <div>字段：{series.fields.join('、')}</div>
                  {item && <div>缺失：{item.missing_dates.length} 天；正常空档：{item.normal_empty_dates?.length ?? 0} 天；部分：{item.partial_dates.length} 天；失败：{item.failed_dates.length} 天</div>}
                  {item && <div>日期口径：{item.coverage_rule === 'source_observed' ? '来源实际观测日' : item.coverage_rule || '未标注'}</div>}
                  {coverage && <div>区间：{historyDate(coverage.start_date)} 至 {historyDate(coverage.end_date)}</div>}
                </details>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
