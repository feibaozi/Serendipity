import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { Layers, Play, RefreshCw, Trash2 } from 'lucide-react';
import {
  composeQuantMultiPod,
  deleteQuantMultiPod,
  fetchQuantBacktests,
  fetchQuantMultiPods,
  type QuantBacktestRunItem,
  type QuantMultiPodItem,
} from '../../api/quant';
import { QuantProSvgChart } from './QuantProSvgChart';
import { toast } from '../../components/ui';
import { useRequestGuard } from './useLatestAsync';

function MultiPodSvgChart({
  option,
  height,
  testId,
}: {
  option: echarts.EChartsOption | null;
  height: number;
  testId: string;
}) {
  return (
    <QuantProSvgChart
      option={option}
      height={height}
      testId={testId}
      enableZoom={testId === 'quant-multipod-nav-chart'}
    />
  );
}

function MultiPodWeightHistoryChart({
  weightHistory,
  runIds,
}: {
  weightHistory: Array<{ trade_day: string; weights: Record<string, number> }>;
  runIds: string[];
}) {
  const option = useMemo<echarts.EChartsOption | null>(() => {
    if (!weightHistory.length || !runIds.length) return null;
    const days = weightHistory.map((h) => h.trade_day);
    return {
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      grid: { left: 48, right: 20, top: 32, bottom: 26 },
      xAxis: { type: 'category', data: days, axisLabel: { fontSize: 10 } },
      yAxis: {
        type: 'value',
        min: 0,
        max: 100,
        axisLabel: { fontSize: 10, formatter: '{value}%' },
      },
      series: runIds.map((rid) => ({
        name: rid.slice(-8),
        type: 'line',
        stack: 'pod_weights',
        areaStyle: { opacity: 0.45 },
        showSymbol: false,
        data: weightHistory.map((h) => Number((((h.weights[rid] ?? 0) * 100)).toFixed(2))),
      })),
    };
  }, [weightHistory, runIds]);

  return <MultiPodSvgChart option={option} height={220} testId="quant-multipod-weight-history-chart" />;
}

export function MultiPodPanel({
  refreshTick,
  focusMultipodId,
  onComposed,
  onDeleted,
  onSendToBacktest,
}: {
  refreshTick: number;
  focusMultipodId?: string | null;
  onComposed?: () => void;
  onDeleted?: () => void;
  onSendToBacktest?: (strategyId: string) => void;
}) {
  const [runs, setRuns] = useState<QuantBacktestRunItem[]>([]);
  const [pods, setPods] = useState<QuantMultiPodItem[]>([]);
  const [selectedRunIds, setSelectedRunIds] = useState<string[]>([]);
  const [name, setName] = useState('多策略 Multi-Pod 组合');
  const [method, setMethod] = useState<
    'inv_volatility' | 'risk_parity' | 'max_diversification' | 'fixed' | 'bandit_dynamic'
  >('risk_parity');
  const [banditAlgo, setBanditAlgo] = useState<'exp3_ix' | 'decay_linucb'>('exp3_ix');
  const [rebalanceMode, setRebalanceMode] = useState<'causal_monthly' | 'static_full_sample'>('causal_monthly');
  const [covLookbackDays, setCovLookbackDays] = useState<number>(120);
  const [cashParkingRatePct, setCashParkingRatePct] = useState<number>(1.8);
  const [ddControlEnabled, setDdControlEnabled] = useState<boolean>(true);
  const [ddStep1Pct, setDdStep1Pct] = useState<number>(8);
  const [ddStep1Scale, setDdStep1Scale] = useState<number>(0.7);
  const [ddStep2Pct, setDdStep2Pct] = useState<number>(15);
  const [ddStep2Scale, setDdStep2Scale] = useState<number>(0.4);
  const [benchmarkCode, setBenchmarkCode] = useState<string>('000905.XSHG');
  const [composing, setComposing] = useState(false);
  const [activePod, setActivePod] = useState<QuantMultiPodItem | null>(null);
  const appliedFocusRef = useRef<string | null>(null);
  const loadGuard = useRequestGuard();
  const focusGuard = useRequestGuard();

  const loadData = useCallback(async () => {
    const token = loadGuard.nextToken();
    try {
      const [rRes, pRes] = await Promise.all([fetchQuantBacktests({ limit: 50 }), fetchQuantMultiPods()]);
      if (!loadGuard.isCurrent(token)) return;
      // Exclude nested multi_pod composite runs from base pod picker
      const baseRuns = rRes.items.filter(
        (r) =>
          r.capabilities?.execution_mode !== 'multi_pod' &&
          r.kpis?.pod_track_type !== 'multi_pod' &&
          r.universe_id !== 'MULTI_POD',
      );
      setRuns(baseRuns);
      setPods(pRes.items);
      if (pRes.items.length > 0) {
        setActivePod((prev) => prev ?? pRes.items[0]);
      }
      if (baseRuns.length >= 2) {
        setSelectedRunIds((prev) => (prev.length > 0 ? prev : baseRuns.slice(0, 2).map((r) => r.run_id)));
      }
    } catch (err) {
      if (!loadGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载 Multi-Pod 列表失败');
    }
  }, [loadGuard]);

  useEffect(() => {
    void loadData();
  }, [loadData, refreshTick]);

  useEffect(() => {
    if (!focusMultipodId || appliedFocusRef.current === focusMultipodId) return;
    const hit = pods.find((p) => p.multipod_id === focusMultipodId);
    if (hit) {
      appliedFocusRef.current = focusMultipodId;
      setActivePod(hit);
    } else {
      const token = focusGuard.nextToken();
      void fetchQuantMultiPods()
        .then((pRes) => {
          if (!focusGuard.isCurrent(token)) return;
          setPods(pRes.items);
          const found = pRes.items.find((p) => p.multipod_id === focusMultipodId);
          if (found) {
            appliedFocusRef.current = focusMultipodId;
            setActivePod(found);
          }
        })
        .catch((err: unknown) => {
          if (!focusGuard.isCurrent(token)) return;
          toast.error(err instanceof Error ? err.message : '定位目标 Multi-Pod 失败');
        });
    }
  }, [focusMultipodId, pods, focusGuard]);

  const toggleRun = (rid: string) => {
    setSelectedRunIds((prev) => (prev.includes(rid) ? prev.filter((x) => x !== rid) : [...prev, rid].slice(0, 10)));
  };

  const handleCompose = async () => {
    if (selectedRunIds.length < 2) {
      toast.error('请至少勾选 2 个回测子策略以合成 Multi-Pod 组合');
      return;
    }
    setComposing(true);
    try {
      const s1 = Math.max(1, Math.min(80, Math.abs(ddStep1Pct) || 8));
      const s2 = Math.max(s1 + 1, Math.min(90, Math.abs(ddStep2Pct) || 15));
      const res = await composeQuantMultiPod({
        name: name.trim() || 'Multi-Pod 组合',
        run_ids: selectedRunIds,
        allocation_method: method,
        bandit_algorithm: method === 'bandit_dynamic' ? banditAlgo : undefined,
        rebalance_mode: rebalanceMode,
        cov_lookback_days: Math.max(20, Math.min(504, covLookbackDays)),
        rebalance_cost_bps: 5.0,
        cash_parking_rate_annual: Math.max(0, Math.min(0.1, cashParkingRatePct / 100)),
        dd_control_enabled: ddControlEnabled,
        dd_step1_threshold: -s1 / 100,
        dd_step1_scale: Math.max(0.1, Math.min(1, ddStep1Scale)),
        dd_step2_threshold: -s2 / 100,
        dd_step2_scale: Math.max(0.1, Math.min(1, ddStep2Scale)),
        benchmark_code: benchmarkCode,
        persist_backtest_run: true,
      });
      setActivePod(res);
      toast.success(
        `Multi-Pod 合成完成并已同步入策略库与 Tab 4 回测记录：年化 ${(res.kpis.annual_return * 100).toFixed(2)}%，Sharpe ${res.kpis.sharpe.toFixed(2)}`,
      );
      void loadData();
      onComposed?.();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Multi-Pod 合成失败');
    } finally {
      setComposing(false);
    }
  };

  const handleDeleteActivePod = async () => {
    if (!activePod) return;
    if (
      !window.confirm(
        `确认删除 Multi-Pod 组合「${activePod.name}」(${activePod.multipod_id}) 及其在策略版本库中的同步记录吗？`,
      )
    ) {
      return;
    }
    try {
      await deleteQuantMultiPod(activePod.multipod_id);
      toast.success(`已删除 Multi-Pod 组合「${activePod.name}」`);
      const nextPods = pods.filter((p) => p.multipod_id !== activePod.multipod_id);
      setPods(nextPods);
      setActivePod(nextPods[0] ?? null);
      onDeleted?.();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '删除 Multi-Pod 组合失败');
    }
  };

  const corrHeatmapOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!activePod?.correlation?.pod_ids?.length) return null;
    const labels = activePod.correlation.pod_ids.map((id) => id.slice(-8));
    const data: Array<[number, number, number]> = [];
    activePod.correlation.matrix.forEach((row, i) => {
      row.forEach((val, j) => {
        data.push([j, i, Number(val.toFixed(2))]);
      });
    });
    return {
      tooltip: { position: 'top' },
      grid: { left: 72, right: 20, top: 18, bottom: 42 },
      xAxis: { type: 'category', data: labels, axisLabel: { fontSize: 10 } },
      yAxis: { type: 'category', data: labels, axisLabel: { fontSize: 10 } },
      visualMap: {
        min: -1,
        max: 1,
        calculable: false,
        orient: 'horizontal',
        left: 'center',
        bottom: 0,
        itemHeight: 80,
        textStyle: { fontSize: 10 },
      },
      series: [
        {
          type: 'heatmap',
          data,
          label: { show: true, fontSize: 10 },
        },
      ],
    };
  }, [activePod]);

  const navOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!activePod?.curve?.length) return null;
    const days = activePod.curve.map((c) => c.trade_day);
    return {
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      grid: { left: 48, right: 44, top: 32, bottom: 26 },
      xAxis: { type: 'category', data: days, axisLabel: { fontSize: 10 } },
      yAxis: [
        { type: 'value', name: 'NAV', scale: true, nameTextStyle: { fontSize: 10 } },
        { type: 'value', name: '仓位', min: 0, max: 1.1, nameTextStyle: { fontSize: 10 } },
      ],
      series: [
        { name: '回撤控仓净值', type: 'line', showSymbol: false, data: activePod.curve.map((c) => c.nav) },
        {
          name: '原始合成净值',
          type: 'line',
          showSymbol: false,
          lineStyle: { type: 'dashed' },
          data: activePod.curve.map((c) => c.unscaled_nav),
        },
        {
          name: '仓位系数',
          type: 'line',
          step: 'end',
          yAxisIndex: 1,
          showSymbol: false,
          data: activePod.curve.map((c) => c.exposure),
        },
      ],
    };
  }, [activePod]);

  return (
    <section className="quant-card" style={{ marginTop: 14 }} data-testid="quant-multipod-panel">
      <div className="quant-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600 }}>
          <Layers size={15} />
          <span>Multi-Pod 多策略组合与组合级回撤阶梯减仓（2–10 子策略）</span>
        </div>
        <button type="button" className="quant-btn" onClick={() => void loadData()}>
          <RefreshCw size={12} />
          <span>刷新</span>
        </button>
      </div>

      <div className="quant-form-grid" style={{ marginBottom: 10 }}>
        <label className="quant-field">
          <span>组合名称</span>
          <input className="quant-input" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="quant-field">
          <span>资金分配方式</span>
          <select
            className="quant-select"
            value={method}
            onChange={(e) => setMethod(e.target.value as typeof method)}
          >
            <option value="risk_parity">风险平价 (risk_parity · 推荐)</option>
            <option value="inv_volatility">逆波动率加权 (inv_volatility)</option>
            <option value="max_diversification">最大分散化 (max_diversification)</option>
            <option value="bandit_dynamic">因果 Bandit 动态风险预算 (bandit_dynamic · ADR-19 短样本门禁)</option>
            <option value="fixed">等权固定 (fixed)</option>
          </select>
        </label>
        {method === 'bandit_dynamic' && (
          <label className="quant-field">
            <span>Bandit 因果算法（仅调子策略预算，不选股）</span>
            <select
              className="quant-select"
              value={banditAlgo}
              onChange={(e) => setBanditAlgo(e.target.value as typeof banditAlgo)}
              data-testid="quant-multipod-bandit-algo"
            >
              <option value="exp3_ix">EXP3-IX（隐式探索对抗 Bandit）</option>
              <option value="decay_linucb">衰减 Ridge LinUCB（上下文 Bandit）</option>
            </select>
          </label>
        )}
        <label className="quant-field">
          <span>协方差重平衡模式（防前视）</span>
          <select
            className="quant-select"
            value={rebalanceMode}
            onChange={(e) => setRebalanceMode(e.target.value as typeof rebalanceMode)}
            data-testid="quant-multipod-rebal-mode"
          >
            <option value="causal_monthly">因果月末滚动（默认 · 零前视）</option>
            <option value="static_full_sample">全样本静态权重（仅参考）</option>
          </select>
        </label>
        <label className="quant-field">
          <span>协方差窗口（日）</span>
          <input
            type="number"
            className="quant-input"
            min={20}
            max={504}
            value={covLookbackDays}
            onChange={(e) => setCovLookbackDays(Number(e.target.value) || 120)}
          />
        </label>
        <label className="quant-field">
          <span>降仓闲置避险年化 (%)</span>
          <input
            type="number"
            className="quant-input"
            step={0.2}
            min={0}
            max={10}
            value={cashParkingRatePct}
            onChange={(e) => setCashParkingRatePct(Number(e.target.value) || 0)}
          />
        </label>
        <label className="quant-field">
          <span>对比基准指数（供 Tab 4 体检）</span>
          <select
            className="quant-select"
            value={benchmarkCode}
            onChange={(e) => setBenchmarkCode(e.target.value)}
            data-testid="quant-multipod-benchmark-select"
          >
            <option value="000905.XSHG">中证500</option>
            <option value="000300.XSHG">沪深300</option>
            <option value="000852.XSHG">中证1000</option>
          </select>
        </label>
      </div>

      <div
        className="quant-form-grid"
        style={{
          marginBottom: 10,
          padding: '8px 10px',
          borderRadius: 8,
          border: '1px solid var(--border-subtle)',
          background: 'var(--bg-subtle, rgba(148,163,184,0.05))',
        }}
      >
        <label className="quant-field" style={{ justifyContent: 'center' }}>
          <span>组合级回撤阶梯减仓</span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4 }}>
            <input
              type="checkbox"
              checked={ddControlEnabled}
              onChange={(e) => setDdControlEnabled(e.target.checked)}
              data-testid="quant-multipod-dd-enabled"
            />
            <span style={{ fontSize: 12 }}>
              {ddControlEnabled ? '已启用（推荐 -8% / -15%）' : '已关闭（保留原始合成净值）'}
            </span>
          </div>
        </label>
        {ddControlEnabled && (
          <>
            <label className="quant-field">
              <span>一级减仓回撤阈值 (-%)</span>
              <input
                type="number"
                className="quant-input"
                min={1}
                max={50}
                step={1}
                value={ddStep1Pct}
                onChange={(e) => setDdStep1Pct(Number(e.target.value) || 8)}
                data-testid="quant-multipod-dd-step1-pct"
              />
            </label>
            <label className="quant-field">
              <span>一级降仓系数 (0.1–1.0)</span>
              <input
                type="number"
                className="quant-input"
                min={0.1}
                max={1}
                step={0.05}
                value={ddStep1Scale}
                onChange={(e) => setDdStep1Scale(Number(e.target.value) || 0.7)}
              />
            </label>
            <label className="quant-field">
              <span>二级减仓回撤阈值 (-%)</span>
              <input
                type="number"
                className="quant-input"
                min={2}
                max={80}
                step={1}
                value={ddStep2Pct}
                onChange={(e) => setDdStep2Pct(Number(e.target.value) || 15)}
                data-testid="quant-multipod-dd-step2-pct"
              />
            </label>
            <label className="quant-field">
              <span>二级降仓系数 (0.1–1.0)</span>
              <input
                type="number"
                className="quant-input"
                min={0.1}
                max={1}
                step={0.05}
                value={ddStep2Scale}
                onChange={(e) => setDdStep2Scale(Number(e.target.value) || 0.4)}
              />
            </label>
          </>
        )}
      </div>

      <div className="quant-field" style={{ marginBottom: 10 }}>
        <span>勾选参与合成的子策略回测运行（已选 {selectedRunIds.length} / {runs.length}）</span>
        <div className="quant-factor-picker">
          {runs.slice(0, 12).map((r) => {
            const active = selectedRunIds.includes(r.run_id);
            return (
              <button
                key={r.run_id}
                type="button"
                className={`quant-chip-btn ${active ? 'quant-chip-active' : ''}`}
                onClick={() => toggleRun(r.run_id)}
              >
                {r.strategy_id} · {r.run_id.slice(-6)} ({r.engine_type})
              </button>
            );
          })}
        </div>
      </div>

      <div className="quant-toolbar" style={{ marginBottom: 12 }}>
        <button
          type="button"
          className="quant-btn quant-btn-primary"
          disabled={composing || selectedRunIds.length < 2}
          onClick={() => void handleCompose()}
          data-testid="quant-multipod-compose-btn"
        >
          <Play size={13} />
          <span>{composing ? '合成计算中…' : '合成 Multi-Pod 组合'}</span>
        </button>
        {pods.length > 0 && (
          <>
            <select
              className="quant-select"
              style={{ width: 240 }}
              value={activePod?.multipod_id ?? ''}
              onChange={(e) => setActivePod(pods.find((p) => p.multipod_id === e.target.value) ?? null)}
              data-testid="quant-multipod-saved-select"
            >
              {pods.map((p) => (
                <option key={p.multipod_id} value={p.multipod_id}>
                  {p.name} ({p.allocation_method})
                </option>
              ))}
            </select>
            {activePod && onSendToBacktest && activePod.strategy_id && (
              <button
                type="button"
                className="quant-btn"
                onClick={() => onSendToBacktest(activePod.strategy_id!)}
                data-testid="quant-multipod-send-backtest-btn"
                title="在 Tab 4 回测实验室中以标准回测视图叠加对比、查看分年度/IS-OOS 或调参重测"
              >
                <Play size={12} />
                <span>送入 Tab 4 深度回测对比</span>
              </button>
            )}
            {activePod && (
              <button
                type="button"
                className="quant-btn"
                onClick={() => void handleDeleteActivePod()}
                data-testid="quant-multipod-delete-btn"
                style={{ color: 'var(--color-danger, #ef4444)' }}
                title="删除当前 Multi-Pod 组合及策略版本库同步记录"
              >
                <Trash2 size={12} />
                <span>删除组合</span>
              </button>
            )}
          </>
        )}
      </div>

      {activePod && (
        <div className="quant-form-stack" data-testid="quant-multipod-result">
          <div className="quant-kpi-grid">
            <div className="quant-kpi-card">
              <div className="quant-kpi-label">组合年化 / Sharpe</div>
              <div className="quant-kpi-value">
                {(activePod.kpis.annual_return * 100).toFixed(2)}% / {activePod.kpis.sharpe.toFixed(2)}
              </div>
            </div>
            <div className="quant-kpi-card">
              <div className="quant-kpi-label">最大回撤 / 触发减仓天数</div>
              <div className="quant-kpi-value">
                {(activePod.kpis.max_drawdown * 100).toFixed(2)}% · {activePod.kpis.dd_scaling_days} 日
              </div>
            </div>
            <div className="quant-kpi-card">
              <div className="quant-kpi-label">平均资金暴露</div>
              <div className="quant-kpi-value">{(activePod.kpis.avg_exposure * 100).toFixed(1)}%</div>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 12 }}>
            <div>
              <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>子策略日超额相关性热力图（SVG）</div>
              <MultiPodSvgChart option={corrHeatmapOption} height={240} testId="quant-multipod-corr-heatmap" />
            </div>
            <div>
              <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
                组合净值与回撤控仓暴露（SVG · {activePod.lookahead_free ? '因果零前视 ✓' : '静态参考'}）
              </div>
              <MultiPodSvgChart option={navOption} height={240} testId="quant-multipod-nav-chart" />
            </div>
          </div>

          {activePod.weight_history && activePod.weight_history.length >= 2 && (
            <div style={{ marginTop: 10 }}>
              <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
                Pod 动态权重月末因果演化（SVG 堆叠面积图）
              </div>
              <MultiPodWeightHistoryChart
                weightHistory={activePod.weight_history}
                runIds={activePod.run_ids}
              />
            </div>
          )}
        </div>
      )}
    </section>
  );
}
