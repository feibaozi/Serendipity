import React, { useCallback, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts';
import { Activity, Clock, Play } from 'lucide-react';
import {
  fetchQuantIntradayCatalog,
  runQuantEventStudy,
  runQuantIntradayAggregate,
  type QuantEventStudyResponse,
  type QuantIntradayCatalog,
} from '../../api/quant';
import { useECharts } from '../../components/charts/useECharts';
import { toast } from '../../components/ui';

function EventSvgChart({
  option,
  height,
  testId,
}: {
  option: echarts.EChartsOption | null;
  height: number;
  testId: string;
}) {
  const ref = useECharts(echarts, option, 'svg');
  return <div ref={ref} className="quant-chart-box" style={{ height }} data-testid={testId} />;
}

export function EventStudyPanel() {
  const [eventSource, setEventSource] = useState<
    'cn_lhb' | 'cn_earnings_preann' | 'cn_equity_holdertrade' | 'imai_revision' | 'serendipity_news'
  >('cn_lhb');
  const [model, setModel] = useState<'market_adjusted' | 'capm'>('market_adjusted');
  const [preDays, setPreDays] = useState(10);
  const [postDays, setPostDays] = useState(20);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<QuantEventStudyResponse | null>(null);

  const [intradayCat, setIntradayCat] = useState<QuantIntradayCatalog | null>(null);
  const [aggMonth, setAggMonth] = useState('2026-01');
  const [aggregating, setAggregating] = useState(false);
  const [aggResult, setAggResult] = useState<{
    elapsed_seconds: number;
    factors: Array<{ factor_id: string; rows: number; non_null_rows: number }>;
  } | null>(null);

  const loadCatalog = useCallback(async () => {
    try {
      const cat = await fetchQuantIntradayCatalog();
      setIntradayCat(cat);
      if (cat.available_partitions.stocks_5m.length > 0) {
        setAggMonth(cat.available_partitions.stocks_5m[0]);
      }
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  const handleRunEventStudy = async () => {
    setRunning(true);
    try {
      const res = await runQuantEventStudy({
        event_source: eventSource,
        model,
        pre_days: preDays,
        post_days: postDays,
        max_events: 250,
      });
      setResult(res);
      toast.success(`事件研究完成：匹配 ${res.matched_events} 条事件`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '事件研究运行失败');
    } finally {
      setRunning(false);
    }
  };

  const handleRun5mAggregate = async () => {
    setAggregating(true);
    try {
      const res = await runQuantIntradayAggregate({
        source: '5m',
        month: aggMonth,
        persist_to_lake: false,
        max_files: 1,
      });
      setAggResult(res);
      toast.success(`5m 流式聚合完成 (${res.elapsed_seconds}s · ${res.factors.length} 因子)`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '高频流式聚合失败');
    } finally {
      setAggregating(false);
    }
  };

  const carChartOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!result?.curve?.length) return null;
    const xData = result.curve.map((c) => `t${c.tau >= 0 ? `+${c.tau}` : c.tau}`);
    return {
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      grid: { left: 52, right: 48, top: 34, bottom: 28 },
      xAxis: { type: 'category', data: xData, axisLabel: { fontSize: 10 } },
      yAxis: [
        {
          type: 'value',
          name: 'CAR (%)',
          axisLabel: { fontSize: 10, formatter: (v: number) => `${(v * 100).toFixed(1)}%` },
        },
        {
          type: 'value',
          name: 'AAR (%)',
          axisLabel: { fontSize: 10, formatter: (v: number) => `${(v * 100).toFixed(1)}%` },
        },
      ],
      series: [
        {
          name: 'CAR 累计异常收益',
          type: 'line',
          smooth: true,
          lineStyle: { width: 2.5 },
          data: result.curve.map((c) => c.car),
        },
        {
          name: '95% CI 上界',
          type: 'line',
          showSymbol: false,
          lineStyle: { type: 'dashed', width: 1 },
          data: result.curve.map((c) => c.ci95_high),
        },
        {
          name: '95% CI 下界',
          type: 'line',
          showSymbol: false,
          lineStyle: { type: 'dashed', width: 1 },
          data: result.curve.map((c) => c.ci95_low),
        },
        {
          name: 'AAR 日均异常收益',
          type: 'bar',
          yAxisIndex: 1,
          itemStyle: { opacity: 0.45 },
          data: result.curve.map((c) => c.aar),
        },
      ],
    };
  }, [result]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="quant-event-study-panel">
      {/* Event Study CAR Workbench */}
      <section className="quant-card">
        <div className="quant-card-header">
          <div className="quant-card-title">
            <Activity size={15} />
            <span>事件研究专项工作台（Event Study · AAR / CAR &amp; 95% 置信带）</span>
          </div>
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            disabled={running}
            onClick={() => void handleRunEventStudy()}
            data-testid="quant-event-study-run-btn"
          >
            <Play size={13} />
            <span>{running ? '计算 CAR 中…' : '运行事件研究'}</span>
          </button>
        </div>

        <div className="quant-form-grid" style={{ marginBottom: 12 }}>
          <label className="quant-field">
            <span>事件源（严格按 available_date / 公告日 t=0）</span>
            <select
              className="quant-select"
              value={eventSource}
              onChange={(e) => setEventSource(e.target.value as typeof eventSource)}
              data-testid="quant-event-source-select"
            >
              <option value="cn_lhb">龙虎榜营业部净买 (cn_lhb)</option>
              <option value="cn_earnings_preann">业绩预告 (cn_earnings/preann)</option>
              <option value="cn_equity_holdertrade">股东增减持 (cn_equity_events)</option>
              <option value="imai_revision">盈余预期修正 (imai_events)</option>
              <option value="serendipity_news">Serendipity 冻结新闻流 (ADR-14)</option>
            </select>
          </label>
          <label className="quant-field">
            <span>异常收益模型</span>
            <select
              className="quant-select"
              value={model}
              onChange={(e) => setModel(e.target.value as typeof model)}
            >
              <option value="market_adjusted">市场调整模型 (R_i - R_m)</option>
              <option value="capm">CAPM 残差模型（仅用事件前窗估计 α/β）</option>
            </select>
          </label>
          <label className="quant-field">
            <span>事件窗口 [-pre, +post]</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                type="number"
                className="quant-input"
                min={2}
                max={30}
                value={preDays}
                onChange={(e) => setPreDays(Number(e.target.value) || 10)}
              />
              <input
                type="number"
                className="quant-input"
                min={5}
                max={60}
                value={postDays}
                onChange={(e) => setPostDays(Number(e.target.value) || 20)}
              />
            </div>
          </label>
        </div>

        {result && (
          <div className="quant-form-stack" data-testid="quant-event-study-result">
            <div className="quant-kpi-grid">
              <div className="quant-kpi-card">
                <div className="quant-kpi-label">匹配有效事件数</div>
                <div className="quant-kpi-value">{result.matched_events}</div>
              </div>
              <div className="quant-kpi-card">
                <div className="quant-kpi-label">期末累计 CAR</div>
                <div className="quant-kpi-value">{((result.final_car ?? 0) * 100).toFixed(2)}%</div>
              </div>
              <div className="quant-kpi-card">
                <div className="quant-kpi-label">跨截面 t 值 / p 值</div>
                <div className="quant-kpi-value">
                  {(result.final_t_stat ?? 0).toFixed(2)} (p={(result.final_p_value ?? 1).toFixed(3)})
                </div>
              </div>
            </div>

            {carChartOption && (
              <EventSvgChart option={carChartOption} height={270} testId="quant-event-car-chart" />
            )}

            {Object.keys(result.sub_type_slices).length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {Object.entries(result.sub_type_slices).map(([k, v]) => (
                  <span key={k} className="quant-chip">
                    {k}: n={v.n_events}, CAR={(v.final_car * 100).toFixed(2)}% (t={v.t_stat.toFixed(2)})
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Intraday 1m/5m/tick -> 1d Microstructure Aggregator */}
      <section className="quant-card" data-testid="quant-intraday-panel">
        <div className="quant-card-header">
          <div className="quant-card-title">
            <Clock size={15} />
            <span>分钟 / 逐笔日内微观结构聚合插件（1m_to_1d · 10 因子 · DuckDB 流式 &lt; 2 GB）</span>
          </div>
          <div className="quant-toolbar">
            <select
              className="quant-select"
              value={aggMonth}
              onChange={(e) => setAggMonth(e.target.value)}
            >
              {(intradayCat?.available_partitions.stocks_5m ?? ['2026-01']).map((m) => (
                <option key={m} value={m}>
                  {m} 分卷
                </option>
              ))}
            </select>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              disabled={aggregating}
              onClick={() => void handleRun5mAggregate()}
              data-testid="quant-intraday-agg-btn"
            >
              <Play size={13} />
              <span>{aggregating ? '流式聚合中…' : '试算单月 5m 聚合'}</span>
            </button>
          </div>
        </div>

        <div style={{ fontSize: 11.5, color: 'var(--fg-muted)', marginBottom: 8 }}>
          cn_tick 绝对口径（ADR-04/19）：必按 (code, trade_date, seq) 排序 · 剔除 bs=8 竞价零量行 · 单独识别 09:25/bs=2 集合竞价 · volume 单位手(×100) · 绝不伪造五档盘口 OFI。
        </div>

        {aggResult && (
          <div className="quant-kpi-card" style={{ marginBottom: 8 }} data-testid="quant-intraday-result">
            <div style={{ fontWeight: 600, fontSize: 12.5 }}>
              单月流式聚合完成（耗时 {aggResult.elapsed_seconds}s）：
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 4 }}>
              {aggResult.factors.map((f) => (
                <span key={f.factor_id} className="quant-chip">
                  {f.factor_id}: {f.non_null_rows.toLocaleString()} / {f.rows.toLocaleString()} 行
                </span>
              ))}
            </div>
          </div>
        )}

        {intradayCat && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {intradayCat.factors.map((f) => (
              <span key={f.factor_id} className="quant-chip">
                [{f.source_freq}] {f.name}
              </span>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
