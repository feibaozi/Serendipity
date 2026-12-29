import React, { useCallback, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts';
import { Layers, Play, ShieldCheck } from 'lucide-react';
import {
  fetchQuantOptionsIvTiming,
  runQuantFuturesHedge,
  runQuantMultiAssetBacktest,
  type QuantBacktestRunItem,
  type QuantFuturesHedgeResponse,
  type QuantMultiAssetBacktestResponse,
  type QuantOptionsIvTimingResponse,
} from '../../api/quant';
import { QuantProSvgChart } from './QuantProSvgChart';
import { toast } from '../../components/ui';
import { useRequestGuard } from './useLatestAsync';

function MultiAssetSvgChart({
  option,
  height,
  testId,
}: {
  option: echarts.EChartsOption | null;
  height: number;
  testId: string;
}) {
  return <QuantProSvgChart option={option} height={height} testId={testId} enableZoom={true} />;
}

interface HedgeAndAssetPanelProps {
  runs: QuantBacktestRunItem[];
  selectedRunId: string;
}

const OBJECTIVE_ETF_STANDARD_POOL = [
  '510300.XSHG', // 沪深300
  '510500.XSHG', // 中证500
  '159915.XSHE', // 创业板
  '513100.XSHG', // 纳指100
  '518880.XSHG', // 黄金ETF
  '511010.XSHG', // 国债ETF
  '510880.XSHG', // 红利ETF
];

export function HedgeAndAssetPanel({ runs, selectedRunId }: HedgeAndAssetPanelProps) {
  // Multi-asset ETF / CB state
  const [assetClass, setAssetClass] = useState<'cn_etf' | 'cn_cb'>('cn_etf');
  const [topK, setTopK] = useState(5);
  const [useStandardPool, setUseStandardPool] = useState(false);
  const [maRunning, setMaRunning] = useState(false);
  const [maResult, setMaResult] = useState<QuantMultiAssetBacktestResponse | null>(null);

  // Futures hedge state
  const [hedgeRunId, setHedgeRunId] = useState(selectedRunId);
  const [variety, setVariety] = useState<'IF' | 'IH' | 'IC' | 'IM'>('IF');
  const [hedgeRatio, setHedgeRatio] = useState(1.0);
  const [dynamicBeta, setDynamicBeta] = useState(true);
  const [hedgeRunning, setHedgeRunning] = useState(false);
  const [hedgeResult, setHedgeResult] = useState<QuantFuturesHedgeResponse | null>(null);

  // Options IV timing state
  const [ivTiming, setIvTiming] = useState<QuantOptionsIvTimingResponse | null>(null);
  const ivGuard = useRequestGuard();

  useEffect(() => {
    if (selectedRunId) {
      setHedgeRunId(selectedRunId);
    } else if (runs.length > 0) {
      setHedgeRunId((prev) => prev || runs[0].run_id);
    }
  }, [selectedRunId, runs]);

  const loadIv = useCallback(async () => {
    const token = ivGuard.nextToken();
    try {
      const res = await fetchQuantOptionsIvTiming('index');
      if (ivGuard.isCurrent(token)) setIvTiming(res);
    } catch (err) {
      if (ivGuard.isCurrent(token)) {
        toast.error(err instanceof Error ? err.message : '加载期权 IV 择时指标失败');
      }
    }
  }, [ivGuard]);

  useEffect(() => {
    void loadIv();
  }, [loadIv]);

  const handleRunMultiAsset = async () => {
    setMaRunning(true);
    try {
      const res = await runQuantMultiAssetBacktest({
        asset_class: assetClass,
        top_k: topK,
        lookback_days: 15,
        rebalance_interval: 5,
        symbols: assetClass === 'cn_etf' && useStandardPool ? OBJECTIVE_ETF_STANDARD_POOL : undefined,
        persist_as_pod: true,
      });
      setMaResult(res);
      toast.success(
        `${assetClass === 'cn_etf' ? 'ETF' : '可转债'} 回测完成：收益 ${(res.kpis.total_return * 100).toFixed(2)}%，印花税 ${res.stamp_duty_paid}`,
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '多资产回测失败');
    } finally {
      setMaRunning(false);
    }
  };

  const handleRunHedge = async () => {
    if (!hedgeRunId) {
      toast.error('请先选择一条股票回测记录');
      return;
    }
    setHedgeRunning(true);
    try {
      const res = await runQuantFuturesHedge({
        run_id: hedgeRunId,
        variety,
        hedge_ratio: hedgeRatio,
        dynamic_beta: dynamicBeta,
        persist_as_pod: true,
      });
      setHedgeResult(res);
      toast.success(
        `${variety} 期货对冲完成：净 Beta ${res.summary.unhedged_beta.toFixed(2)} → ${res.summary.hedged_beta.toFixed(2)}`,
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '股指期货对冲计算失败');
    } finally {
      setHedgeRunning(false);
    }
  };

  const hedgeChartOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!hedgeResult?.curve?.length) return null;
    const days = hedgeResult.curve.map((c) => c.trade_day);
    return {
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      grid: { left: 48, right: 20, top: 32, bottom: 26 },
      xAxis: { type: 'category', data: days, axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', name: 'NAV', scale: true },
      series: [
        {
          name: `股票+${hedgeResult.variety}空头对冲净值`,
          type: 'line',
          showSymbol: false,
          lineStyle: { width: 2.5 },
          data: hedgeResult.curve.map((c) => c.hedged_nav),
        },
        {
          name: '未对冲多头净值',
          type: 'line',
          showSymbol: false,
          lineStyle: { type: 'dashed' },
          data: hedgeResult.curve.map((c) => c.unhedged_nav),
        },
      ],
    };
  }, [hedgeResult]);

  const maChartOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!maResult?.curve?.length) return null;
    return {
      tooltip: { trigger: 'axis' },
      grid: { left: 48, right: 20, top: 20, bottom: 26 },
      xAxis: { type: 'category', data: maResult.curve.map((c) => c.trade_day), axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', name: 'NAV', scale: true },
      series: [
        {
          name: maResult.asset_class === 'cn_etf' ? 'ETF 轮动净值' : '可转债双低净值',
          type: 'line',
          showSymbol: false,
          data: maResult.curve.map((c) => c.nav),
        },
      ],
    };
  }, [maResult]);

  return (
    <section className="quant-card" style={{ marginTop: 14 }} data-testid="quant-hedge-asset-panel">
      <div className="quant-card-header">
        <div className="quant-card-title">
          <ShieldCheck size={15} />
          <span>多资产扩展（ETF / 可转债）与股指期货市场中性对冲（IF / IH / IC / IM + 期权 IV 择时）</span>
        </div>
        {ivTiming?.latest && (
          <span className="quant-badge quant-badge-ok" data-testid="quant-iv-timing-badge">
            期权 ATM IV {(ivTiming.latest.atm_iv * 100).toFixed(1)}% · 分位 {(ivTiming.latest.iv_percentile * 100).toFixed(0)}% · 建议仓位系数 {ivTiming.latest.timing_scaler}x
          </span>
        )}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 14 }}>
        {/* Left: Index Futures Hedge */}
        <div className="quant-kpi-card">
          <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>
            股指期货动态 Beta 对冲（真实主力移仓与贴水基差核算）
          </div>
          <div className="quant-form-grid" style={{ marginBottom: 8 }}>
            <label className="quant-field">
              <span>对冲目标股票回测</span>
              <select
                className="quant-select"
                value={hedgeRunId}
                onChange={(e) => setHedgeRunId(e.target.value)}
              >
                {runs.map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    {r.strategy_id} · {r.run_id.slice(-8)}
                  </option>
                ))}
              </select>
            </label>
            <label className="quant-field">
              <span>期货品种 / 对冲比例</span>
              <div style={{ display: 'flex', gap: 6 }}>
                <select
                  className="quant-select"
                  value={variety}
                  onChange={(e) => setVariety(e.target.value as typeof variety)}
                  data-testid="quant-hedge-variety-select"
                >
                  <option value="IF">IF (沪深300 · 300元/点)</option>
                  <option value="IH">IH (上证50 · 300元/点)</option>
                  <option value="IC">IC (中证500 · 200元/点)</option>
                  <option value="IM">IM (中证1000 · 200元/点)</option>
                </select>
                <input
                  type="number"
                  step={0.1}
                  min={0.1}
                  max={1.5}
                  className="quant-input"
                  style={{ width: 72 }}
                  value={hedgeRatio}
                  onChange={(e) => setHedgeRatio(Number(e.target.value) || 1.0)}
                />
              </div>
            </label>
          </div>
          <div
            style={{
              fontSize: 11.5,
              padding: '6px 8px',
              borderRadius: 6,
              marginBottom: 8,
              background: 'rgba(245, 158, 11, 0.10)',
              border: '1px solid rgba(245, 158, 11, 0.28)',
              color: 'var(--fg-secondary)',
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 6,
            }}
          >
            <span>⚠️ 后视镜选池偏差提示：请勿用事后涨幅最高的主题 ETF 凑池回测。</span>
            {assetClass === 'cn_etf' && (
              <button
                type="button"
                className={`quant-chip-btn ${useStandardPool ? 'quant-chip-active' : ''}`}
                style={{ fontSize: 11, padding: '2px 8px' }}
                onClick={() => {
                  setUseStandardPool((v) => !v);
                  setTopK(3);
                }}
                data-testid="quant-etf-standard-pool-btn"
              >
                {useStandardPool ? '✓ 已启用客观全宽基+股债商品标准池 (7只)' : '一键套用客观全宽基+股债商品标准池'}
              </button>
            )}
          </div>
          <div className="quant-toolbar" style={{ marginBottom: 8 }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
              <input
                type="checkbox"
                checked={dynamicBeta}
                onChange={(e) => setDynamicBeta(e.target.checked)}
              />
              <span>启用滚动动态 Beta 对冲手数</span>
            </label>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              disabled={hedgeRunning || !hedgeRunId}
              onClick={() => void handleRunHedge()}
              data-testid="quant-hedge-run-btn"
            >
              <Play size={12} />
              <span>{hedgeRunning ? '对冲计算中…' : '运行期货对冲'}</span>
            </button>
          </div>

          {hedgeResult && (
            <div data-testid="quant-hedge-result">
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 8, fontSize: 11.5 }}>
                <span className="quant-chip">
                  净 Beta: {hedgeResult.summary.unhedged_beta.toFixed(2)} → {hedgeResult.summary.hedged_beta.toFixed(2)}
                </span>
                <span className="quant-chip">
                  对冲后收益: {(hedgeResult.summary.hedged_total_return * 100).toFixed(2)}%
                </span>
                <span className="quant-chip">
                  移仓次数: {hedgeResult.summary.roll_count} · 基差损益: {hedgeResult.summary.total_basis_roll_drag_yuan.toFixed(0)}元
                </span>
                {hedgeResult.pod_run_id && (
                  <span className="quant-badge quant-badge-ok">
                    已落盘 Multi-Pod 轨道：{hedgeResult.pod_run_id.slice(-10)}
                  </span>
                )}
              </div>
              <MultiAssetSvgChart option={hedgeChartOption} height={220} testId="quant-hedge-nav-chart" />
            </div>
          )}
        </div>

        {/* Right: Multi-Asset ETF / CB Rotation */}
        <div className="quant-kpi-card">
          <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>
            <Layers size={13} style={{ display: 'inline', marginRight: 4 }} />
            ETF / 可转债多资产规则轮动（0 印花税 · 可转债 T+0 / 10张/手）
          </div>
          <div className="quant-form-grid" style={{ marginBottom: 8 }}>
            <label className="quant-field">
              <span>资产类别</span>
              <select
                className="quant-select"
                value={assetClass}
                onChange={(e) => setAssetClass(e.target.value as typeof assetClass)}
                data-testid="quant-multi-asset-select"
              >
                <option value="cn_etf">场内 ETF 动量轮动（0 印花税 / 100股/手）</option>
                <option value="cn_cb">可转债双低轮动（T+0 / 0 印花税 / 10张/手）</option>
              </select>
            </label>
            <label className="quant-field">
              <span>持仓标的数 Top-K</span>
              <input
                type="number"
                className="quant-input"
                min={2}
                max={20}
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value) || 5)}
              />
            </label>
          </div>
          <div
            style={{
              fontSize: 11.5,
              padding: '6px 8px',
              borderRadius: 6,
              marginBottom: 8,
              background: 'rgba(245, 158, 11, 0.10)',
              border: '1px solid rgba(245, 158, 11, 0.28)',
              color: 'var(--fg-secondary)',
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 6,
            }}
          >
            <span>⚠️ 后视镜选池偏差提示：请勿用事后涨幅最高的主题 ETF 凑池回测。</span>
            {assetClass === 'cn_etf' && (
              <button
                type="button"
                className={`quant-chip-btn ${useStandardPool ? 'quant-chip-active' : ''}`}
                style={{ fontSize: 11, padding: '2px 8px' }}
                onClick={() => {
                  setUseStandardPool((v) => !v);
                  setTopK(3);
                }}
                data-testid="quant-etf-standard-pool-btn"
              >
                {useStandardPool ? '✓ 已启用客观全宽基+股债商品标准池 (7只)' : '一键套用客观全宽基+股债商品标准池'}
              </button>
            )}
          </div>
          <div className="quant-toolbar" style={{ marginBottom: 8 }}>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              disabled={maRunning}
              onClick={() => void handleRunMultiAsset()}
              data-testid="quant-multi-asset-run-btn"
            >
              <Play size={12} />
              <span>{maRunning ? '回测计算中…' : '运行多资产回测'}</span>
            </button>
          </div>

          {maResult && (
            <div data-testid="quant-multi-asset-result">
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 8, fontSize: 11.5 }}>
                <span className="quant-chip">
                  总收益: {(maResult.kpis.total_return * 100).toFixed(2)}%
                </span>
                <span className="quant-chip">Sharpe: {maResult.kpis.sharpe.toFixed(2)}</span>
                <span className="quant-chip">
                  印花税: {maResult.stamp_duty_paid}元 · {maResult.t_plus_0 ? 'T+0' : 'T+1'} · {maResult.lot_size}/手
                </span>
                {maResult.pod_run_id && (
                  <span className="quant-badge quant-badge-ok">
                    已落盘 Multi-Pod 轨道：{maResult.pod_run_id.slice(-10)}
                  </span>
                )}
              </div>
              <MultiAssetSvgChart option={maChartOption} height={220} testId="quant-multi-asset-nav-chart" />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
