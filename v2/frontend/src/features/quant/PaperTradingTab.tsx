import React, { useCallback, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts';
import {
  ArrowUpRight,
  Copy,
  GitCompareArrows,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Wallet,
} from 'lucide-react';
import type { CompareCarryContext } from '../../api/stocks';
import {
  advanceQuantPaperPortfolio,
  deployQuantPaperPortfolio,
  fetchQuantPaperPortfolioDetail,
  fetchQuantPaperPortfolios,
  fetchQuantStrategies,
  type QuantPaperPortfolioDetail,
  type QuantPaperPortfolioItem,
  type QuantStrategyListItem,
} from '../../api/quant';
import { QuantProSvgChart } from './QuantProSvgChart';
import { toast } from '../../components/ui';
import {
  buildPaperPortfolioObsidianMarkdown,
  copyMarkdownToClipboard,
} from '../../utils/quantObsidianCard';
import { CopilotPostmortemCard } from './CopilotPostmortemCard';
import { MetricBenchmarkBadge } from './QuantMetricHint';
import QuantVerdictBanner from './QuantVerdictBanner';
import { evaluatePaperTradingVerdict } from './quantVerdictEngine';
import { useRequestGuard } from './useLatestAsync';

interface PaperTradingTabProps {
  refreshTick: number;
  initialStrategyId?: string;
  onOpenStock?: (symbol: string) => void;
  onCarryToCompare?: (ctx: CompareCarryContext) => void;
}

function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${(v * 100).toFixed(digits)}%`;
}

function QuantSvgChart({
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

export function PaperTradingTab({
  refreshTick,
  initialStrategyId,
  onOpenStock,
  onCarryToCompare,
}: PaperTradingTabProps) {
  const [strategies, setStrategies] = useState<QuantStrategyListItem[]>([]);
  const [portfolios, setPortfolios] = useState<QuantPaperPortfolioItem[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [detail, setDetail] = useState<QuantPaperPortfolioDetail | null>(null);
  const [deploying, setDeploying] = useState(false);
  const [advancing, setAdvancing] = useState(false);
  const [subTab, setSubTab] = useState<'pending' | 'positions' | 'orders'>('pending');
  const [advanceWarnings, setAdvanceWarnings] = useState<string[]>([]);
  const baseGuard = useRequestGuard();
  const detailGuard = useRequestGuard();

  // Deploy form
  const [name, setName] = useState('多因子盘后模拟组合 #1');
  const [strategyId, setStrategyId] = useState(initialStrategyId || '');
  const [initialCapital, setInitialCapital] = useState(1_000_000);
  const [priceMode, setPriceMode] = useState<'next_open' | 'vwap' | 'close'>('next_open');

  useEffect(() => {
    if (initialStrategyId) {
      setStrategyId(initialStrategyId);
      setName(`模拟盘 · ${initialStrategyId}`);
    }
  }, [initialStrategyId]);

  const handleCarryPaperToCompare = () => {
    if (!onCarryToCompare || !detail) return;
    const rawSyms =
      subTab === 'pending'
        ? detail.pending_orders.map((o) => o.instrument_id)
        : subTab === 'positions'
          ? detail.positions.map((p) => p.instrument_id)
          : detail.recent_orders.map((o) => o.instrument_id);
    const unique = Array.from(new Set(rawSyms.filter(Boolean)));
    if (unique.length === 0) {
      toast.info('当前清单暂无可带入对比的标的');
      return;
    }
    const endD = detail.latest_trade_day || undefined;
    let startD: string | undefined;
    if (endD && /^\d{4}-\d{2}-\d{2}$/.test(endD)) {
      const dt = new Date(`${endD}T00:00:00Z`);
      dt.setUTCDate(dt.getUTCDate() - 90);
      startD = dt.toISOString().slice(0, 10);
    }
    onCarryToCompare({
      symbols: unique,
      freq: '1d',
      startDate: startD,
      endDate: endD,
      benchmark: detail.benchmark_code || undefined,
    });
  };

  const loadBase = useCallback(async () => {
    const token = baseGuard.nextToken();
    try {
      const [sRes, pRes] = await Promise.all([fetchQuantStrategies(), fetchQuantPaperPortfolios()]);
      if (!baseGuard.isCurrent(token)) return;
      setStrategies(sRes.items);
      setPortfolios(pRes.items);
      if (sRes.items.length > 0) {
        setStrategyId((prev) => prev || sRes.items[0].strategy_id);
      }
      if (pRes.items.length > 0) {
        setSelectedId((prev) => prev || pRes.items[0].portfolio_id);
      }
    } catch (err) {
      if (!baseGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载模拟盘列表失败');
    }
  }, [baseGuard]);

  useEffect(() => {
    void loadBase();
  }, [loadBase, refreshTick]);

  const loadDetail = useCallback(
    async (pid: string) => {
      const token = detailGuard.nextToken();
      if (!pid) {
        setDetail(null);
        return;
      }
      try {
        const res = await fetchQuantPaperPortfolioDetail(pid);
        if (!detailGuard.isCurrent(token)) return;
        setDetail(res);
      } catch (err) {
        if (!detailGuard.isCurrent(token)) return;
        setDetail(null);
        toast.error(err instanceof Error ? err.message : '加载模拟盘详情失败');
      }
    },
    [detailGuard],
  );

  useEffect(() => {
    if (selectedId) void loadDetail(selectedId);
  }, [selectedId, loadDetail]);

  const handleDeploy = async () => {
    if (!strategyId || !name.trim()) {
      toast.error('请填写组合名称并选择策略');
      return;
    }
    setDeploying(true);
    try {
      const res = await deployQuantPaperPortfolio({
        name: name.trim(),
        strategy_id: strategyId,
        initial_capital: initialCapital,
        execution_price_mode: priceMode,
      });
      toast.success(`已部署盘后模拟组合：${res.name}（手工推进，非自动下单）`);
      setSelectedId(res.portfolio_id);
      await loadBase();
      await loadDetail(res.portfolio_id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '部署模拟组合失败');
    } finally {
      setDeploying(false);
    }
  };

  const handleAdvance = async () => {
    if (!selectedId) return;
    setAdvancing(true);
    setAdvanceWarnings([]);
    try {
      const res = await advanceQuantPaperPortfolio(selectedId);
      if (Array.isArray(res.degraded_warnings) && res.degraded_warnings.length > 0) {
        setAdvanceWarnings(res.degraded_warnings);
      }
      if (res.already_processed) {
        toast.info(`交易日 ${res.trade_day} 已记账（严格幂等，0 重复记录）`);
      } else {
        toast.success(
          `已推进 ${res.trade_day} 盘后记账：成交 ${res.orders_executed} 笔 / 受阻 ${res.orders_blocked} 笔 · 净值 ${res.nav.toFixed(4)}`,
        );
      }
      await loadBase();
      await loadDetail(selectedId);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '推进盘后记账失败');
    } finally {
      setAdvancing(false);
    }
  };

  const handleCopyObsidian = async () => {
    if (!detail) return;
    const md = buildPaperPortfolioObsidianMarkdown(detail);
    const ok = await copyMarkdownToClipboard(md);
    if (ok) {
      toast.success('已复制模拟盘 Obsidian Markdown 卡片至剪贴板（ADR-10 零自动写盘）');
    } else {
      toast.error('剪贴板复制失败');
    }
  };

  const isLight = typeof document !== 'undefined' && document.documentElement.dataset.theme === 'light';
  const textColor = isLight ? '#334155' : '#cbd5e1';
  const gridLineColor = isLight ? 'rgba(15,23,42,0.08)' : 'rgba(148,163,184,0.14)';

  const navOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!detail || detail.nav_curve.length === 0) return null;
    const dates = detail.nav_curve.map((p) => p.trade_day);
    return {
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      legend: { top: 4, textStyle: { color: textColor, fontSize: 11 } },
      grid: { left: 52, right: 20, top: 40, bottom: 28 },
      xAxis: { type: 'category', data: dates, axisLabel: { color: textColor, fontSize: 10.5 } },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: textColor, fontSize: 10.5 },
        splitLine: { lineStyle: { color: gridLineColor } },
      },
      series: [
        {
          name: '模拟盘实测净值',
          type: 'line',
          lineStyle: { width: 2.5, color: '#3b82f6' },
          itemStyle: { color: '#3b82f6' },
          data: detail.nav_curve.map((p) => Number(p.nav.toFixed(4))),
        },
        {
          name: '理论无摩擦净值',
          type: 'line',
          lineStyle: { width: 2, type: 'dashed', color: '#10b981' },
          itemStyle: { color: '#10b981' },
          data: detail.nav_curve.map((p) => Number(p.theoretical_nav.toFixed(4))),
        },
        {
          name: `基准 (${detail.benchmark_code})`,
          type: 'line',
          lineStyle: { width: 1.5, type: 'dotted', color: '#94a3b8' },
          itemStyle: { color: '#94a3b8' },
          data: detail.nav_curve.map((p) => Number(p.benchmark_nav.toFixed(4))),
        },
      ],
    };
  }, [detail, textColor, gridLineColor]);

  const lastNav = detail && detail.nav_curve.length > 0 ? detail.nav_curve[detail.nav_curve.length - 1] : null;
  const verdict = useMemo(() => (detail ? evaluatePaperTradingVerdict(detail) : null), [detail]);
  const detailStrategyMeta = useMemo(
    () => (detail ? strategies.find((s) => s.strategy_id === detail.strategy_id) ?? null : null),
    [detail, strategies],
  );
  const detailIsMultiPod = Boolean(
    detail &&
      (detailStrategyMeta?.capabilities?.execution_mode === 'multi_pod' ||
        detail.universe_id === 'MULTI_POD' ||
        detail.config?.strategy_kind === 'multi_pod' ||
        detail.strategy_id.startsWith('mp_')),
  );
  const lastPodAlloc = detail?.config?.last_pod_allocation ?? null;
  const mergedPaperWarnings = useMemo(() => {
    const out: string[] = [...advanceWarnings];
    for (const w of lastPodAlloc?.degraded_warnings ?? []) {
      if (w && !out.includes(w)) out.push(w);
    }
    return out;
  }, [advanceWarnings, lastPodAlloc]);
  const selectedDeployStrategy = strategies.find((s) => s.strategy_id === strategyId) ?? null;
  const selectedDeployMode =
    selectedDeployStrategy?.capabilities?.execution_mode ??
    (selectedDeployStrategy?.strategy_kind === 'multi_pod'
      ? 'multi_pod'
      : selectedDeployStrategy?.asset_scope === 'cn_etf' || selectedDeployStrategy?.strategy_id === 'sys_multi_asset_etf'
        ? 'multi_asset_etf'
        : selectedDeployStrategy?.strategy_kind === 'python_event'
          ? 'python_event'
          : 'declarative_stock');
  const canDeploySelected = selectedDeployStrategy?.capabilities?.can_paper_trade ?? selectedDeployMode !== 'python_event';

  return (
    <div
      className="sp-hero-rail"
      style={{ '--sp-aside-w': '360px' } as React.CSSProperties}
      data-testid="quant-paper-trading-tab"
    >
      {/* Left Main Column: Account KPIs + NAV Curve + Holdings/Rebalance Table + Portfolio List */}
      <div className="quant-canvas-stack" data-testid="quant-paper-main-canvas">
        {detail ? (
          <>
            {verdict && (
              <QuantVerdictBanner report={verdict} testId="quant-paper-verdict-banner" />
            )}

            {mergedPaperWarnings.length > 0 && (
              <div
                className="quant-section-card"
                data-testid="quant-paper-degraded-warnings"
                style={{
                  borderLeft: '3px solid #f59e0b',
                  background: 'rgba(245, 158, 11, 0.08)',
                  padding: '8px 12px',
                  fontSize: 12,
                  color: 'var(--fg-primary)',
                }}
              >
                <strong style={{ color: '#d97706' }}>降级提示：</strong>
                {mergedPaperWarnings.join('；')}
              </div>
            )}

            {/* Account KPI Strip */}
            <div className="quant-kpi-grid" data-testid="quant-paper-kpi-strip">
              <div className="quant-kpi-card">
                <span className="quant-kpi-label">模拟盘净值 / 总权益</span>
                <strong>{detail.latest_nav.toFixed(4)} / ¥{detail.latest_equity.toLocaleString('zh-CN')}</strong>
                <MetricBenchmarkBadge metric={verdict?.metrics.excess_vs_benchmark} />
              </div>
              <div className="quant-kpi-card">
                <span className="quant-kpi-label">理论无摩擦净值 / 偏离</span>
                <strong>{lastNav ? lastNav.theoretical_nav.toFixed(4) : '1.0000'}</strong>
                <MetricBenchmarkBadge metric={verdict?.metrics.nav_gap} />
              </div>
              <div className="quant-kpi-card">
                <span className="quant-kpi-label">执行偏差 (Shortfall)</span>
                <strong>{lastNav ? `${lastNav.implementation_shortfall_bps.toFixed(1)} bps` : '0.0 bps'}</strong>
                <MetricBenchmarkBadge metric={verdict?.metrics.implementation_shortfall_bps} />
              </div>
              <div className="quant-kpi-card">
                <span className="quant-kpi-label">明日调仓 / 当前持仓 / 受阻占比</span>
                <strong>{detail.pending_orders.length} 笔 / {detail.positions.length} 只</strong>
                <MetricBenchmarkBadge metric={verdict?.metrics.recent_blocked_ratio} />
              </div>
            </div>

            {/* Implementation Shortfall SVG Chart */}
            <div className="quant-section-card">
              <div className="quant-card-header">
                <div className="quant-card-title" style={{ fontSize: 13.5 }}>
                  <span>回测理论净值 vs 盘后模拟盘净值（Implementation Shortfall 执行偏差双曲线）</span>
                </div>
                <span className="font-mono" style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>
                  {detail.name} · {detail.benchmark_code}
                </span>
              </div>
              {navOption ? (
                <QuantSvgChart option={navOption} height={300} testId="quant-paper-nav-chart" />
              ) : (
                <div className="quant-empty">点击右侧「手动推进今日记账 (EOD)」生成首日净值与对比曲线。</div>
              )}
            </div>

            {/* Multi-Pod Live Pod Allocation & Drawdown Control Strip */}
            {detailIsMultiPod && (
              <div
                className="quant-section-card"
                style={{
                  borderColor: 'rgba(99, 102, 241, 0.32)',
                  background: 'rgba(99, 102, 241, 0.05)',
                  padding: '10px 14px',
                }}
                data-testid="quant-paper-multipod-strip"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className="quant-badge"
                      style={{ background: 'rgba(99, 102, 241, 0.16)', color: '#6366f1', fontWeight: 600 }}
                    >
                      Multi-Pod 组合模拟盘
                    </span>
                    <span style={{ color: 'var(--fg-secondary)' }}>
                      按动态子策略权重与组合级回撤控仓拆解生成个股 + ETF 联合调仓单（ETF 0% 印花税）
                    </span>
                  </div>
                  {lastPodAlloc && (
                    <span className="font-mono" style={{ color: 'var(--fg-muted)' }}>
                      当前回撤 {((lastPodAlloc.current_drawdown ?? 0) * 100).toFixed(2)}% · 控仓系数{' '}
                      <strong>{(lastPodAlloc.dd_scale ?? 1).toFixed(2)}×</strong> · 总目标仓位{' '}
                      <strong>{((lastPodAlloc.total_target_weight ?? 0) * 100).toFixed(1)}%</strong>
                    </span>
                  )}
                </div>
                {lastPodAlloc?.legs && lastPodAlloc.legs.length > 0 && (
                  <div className="flex flex-wrap items-center gap-2 mt-2 text-xs">
                    {lastPodAlloc.legs.map((leg) => (
                      <span key={leg.run_id} className="quant-chip font-mono">
                        {leg.kind === 'multi_asset_etf' ? 'ETF轮动' : '选股腿'} · {leg.strategy_id} · 权重{' '}
                        {(leg.pod_weight * 100).toFixed(1)}%（实配 {(leg.effective_weight * 100).toFixed(1)}%，
                        {leg.instrument_count} 标的）
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Orders / Positions Penetration */}
            <div className="quant-section-card">
              <div className="quant-card-header">
                <div className="quant-toolbar">
                  <button
                    type="button"
                    className={`quant-btn ${subTab === 'pending' ? 'quant-btn-primary' : ''}`}
                    onClick={() => setSubTab('pending')}
                  >
                    明日建议调仓清单 ({detail.pending_orders.length})
                  </button>
                  <button
                    type="button"
                    className={`quant-btn ${subTab === 'positions' ? 'quant-btn-primary' : ''}`}
                    onClick={() => setSubTab('positions')}
                  >
                    当前模拟持仓 ({detail.positions.length})
                  </button>
                  <button
                    type="button"
                    className={`quant-btn ${subTab === 'orders' ? 'quant-btn-primary' : ''}`}
                    onClick={() => setSubTab('orders')}
                  >
                    历史成交与受阻审计 ({detail.recent_orders.length})
                  </button>
                  {onCarryToCompare && (
                    <button
                      type="button"
                      className="quant-btn"
                      onClick={handleCarryPaperToCompare}
                      data-testid="quant-paper-carry-compare-btn"
                      title="将当前清单标的批量送入 04 通用多标的自由对比工作台做主观排雷"
                    >
                      <GitCompareArrows size={12} />
                      <span>批量带入 04 多标的对比 →</span>
                    </button>
                  )}
                </div>
              </div>

              {subTab === 'pending' && (
                <div className="quant-table-wrap" style={{ maxHeight: 260, overflowY: 'auto' }}>
                  {detail.pending_orders.length === 0 ? (
                    <div className="quant-empty">点击右侧「手动推进今日记账 (EOD)」后将生成次日建议调仓清单。</div>
                  ) : (
                    <table className="quant-table">
                      <thead>
                        <tr>
                          <th>信号日</th>
                          <th>标的</th>
                          <th>方向</th>
                          <th>目标权重</th>
                          <th>20日均额 / 占ADV</th>
                          <th>建议拆单算法（纯提示）</th>
                          <th>预估冲击</th>
                          <th>说明</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.pending_orders.map((o) => (
                          <tr key={o.order_id}>
                            <td>{o.signal_day}</td>
                            <td>
                              {onOpenStock ? (
                                <button
                                  type="button"
                                  className="inline-flex items-center gap-0.5 font-mono font-semibold text-left border-0 bg-transparent p-0 cursor-pointer hover:underline"
                                  style={{ color: 'var(--accent)' }}
                                  onClick={() => onOpenStock(o.instrument_id)}
                                  data-testid={`quant-paper-pending-stock-${o.instrument_id}`}
                                >
                                  <span>{o.instrument_id}</span>
                                  <ArrowUpRight size={11} />
                                </button>
                              ) : (
                                <strong>{o.instrument_id}</strong>
                              )}
                            </td>
                            <td>{o.side}</td>
                            <td className="font-mono">{fmtPct(o.target_weight)}</td>
                            <td className="font-mono" style={{ fontSize: 11.5 }}>
                              {o.adv_20d_yuan != null
                                ? `${(o.adv_20d_yuan / 1e8).toFixed(2)}亿 · ${fmtPct(o.order_adv_ratio)}`
                                : '—'}
                            </td>
                            <td>
                              <span
                                className={`quant-badge ${
                                  o.suggested_exec_algo?.includes('VWAP')
                                    ? 'quant-badge-danger'
                                    : o.suggested_exec_algo?.includes('TWAP')
                                      ? 'quant-badge-warn'
                                      : 'quant-badge-ok'
                                }`}
                              >
                                {o.suggested_exec_algo || '开盘限价单'}
                              </span>
                            </td>
                            <td className="font-mono" style={{ fontSize: 11.5 }}>
                              {o.estimated_impact_bps != null ? `${o.estimated_impact_bps.toFixed(1)} bps` : '—'}
                            </td>
                            <td style={{ fontSize: 11.5 }}>{o.detail}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              )}

              {subTab === 'positions' && (
                <div className="quant-table-wrap" style={{ maxHeight: 260, overflowY: 'auto' }}>
                  {detail.positions.length === 0 ? (
                    <div className="quant-empty">当前为空仓（首日推进将生成次日建仓清单，次日推进后完成建仓）。</div>
                  ) : (
                    <table className="quant-table">
                      <thead>
                        <tr>
                          <th>标的</th>
                          <th>总持股 / T+1可卖</th>
                          <th>成本 / 最新价</th>
                          <th>止损线 / 跟踪止盈线</th>
                          <th>预警状态（零自动下单）</th>
                          <th>市值</th>
                          <th>权重</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.positions.map((p) => {
                          const st = p.alert_status || 'normal';
                          const badgeCls =
                            st === 'stop_loss_triggered' || st === 'trailing_stop_triggered'
                              ? 'quant-badge-danger'
                              : st === 'near_stop_loss'
                                ? 'quant-badge-warn'
                                : 'quant-badge-ok';
                          const badgeText =
                            st === 'stop_loss_triggered'
                              ? '触及止损预警'
                              : st === 'trailing_stop_triggered'
                                ? '触及跟踪止盈'
                                : st === 'near_stop_loss'
                                  ? '逼近止损线'
                                  : '正常持仓';
                          return (
                            <tr key={p.instrument_id}>
                              <td>
                                {onOpenStock ? (
                                  <button
                                    type="button"
                                    className="inline-flex items-center gap-0.5 font-mono font-semibold text-left border-0 bg-transparent p-0 cursor-pointer hover:underline"
                                    style={{ color: 'var(--accent)' }}
                                    onClick={() => onOpenStock(p.instrument_id)}
                                    data-testid={`quant-paper-pos-stock-${p.instrument_id}`}
                                  >
                                    <span>{p.instrument_id}</span>
                                    <ArrowUpRight size={11} />
                                  </button>
                                ) : (
                                  <strong>{p.instrument_id}</strong>
                                )}
                              </td>
                              <td className="font-mono">{p.total_shares} / {p.sellable_shares}</td>
                              <td className="font-mono">{p.avg_cost.toFixed(2)} / {p.last_price.toFixed(2)}</td>
                              <td className="font-mono" style={{ fontSize: 11.5 }}>
                                {p.stop_loss_price != null ? p.stop_loss_price.toFixed(2) : '—'} /{' '}
                                {p.trailing_stop_price != null ? p.trailing_stop_price.toFixed(2) : '未激活'}
                              </td>
                              <td>
                                <span className={`quant-badge ${badgeCls}`}>{badgeText}</span>
                              </td>
                              <td className="font-mono">¥{p.market_value.toLocaleString('zh-CN')}</td>
                              <td className="font-mono">{fmtPct(p.weight)}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  )}
                </div>
              )}

              {subTab === 'orders' && (
                <div className="quant-table-wrap" style={{ maxHeight: 260, overflowY: 'auto' }}>
                  {detail.recent_orders.length === 0 ? (
                    <div className="quant-empty">暂无已撮合或受阻历史委托。</div>
                  ) : (
                    <table className="quant-table">
                      <thead>
                        <tr>
                          <th>执行日</th>
                          <th>标的</th>
                          <th>方向 / 状态</th>
                          <th>成交股数 / 均价</th>
                          <th>阻断原因 / 说明</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.recent_orders.map((o) => (
                          <tr key={o.order_id}>
                            <td>{o.exec_day || '—'}</td>
                            <td>{o.instrument_id}</td>
                            <td>
                              {o.side}{' '}
                              <span className={`quant-badge ${o.status === 'blocked' ? 'quant-badge-warn' : 'quant-badge-ok'}`}>
                                {o.status}
                              </span>
                            </td>
                            <td className="font-mono">{o.filled_qty} / {o.fill_price.toFixed(2)}</td>
                            <td style={{ fontSize: 11.5 }}>{o.block_reason || o.detail}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              )}
            </div>
          </>
        ) : (
          <div className="quant-section-card">
            <div className="quant-empty">
              暂无在跑模拟组合。请在右侧「EOD 模拟盘部署」轨道选择策略并点击「一键部署模拟组合」。
            </div>
          </div>
        )}

        {/* Portfolio List */}
        {portfolios.length > 0 && (
          <div className="quant-section-card">
            <div className="quant-card-header">
              <div className="quant-card-title" style={{ fontSize: 13.5 }}>
                <span>在跑模拟组合（{portfolios.length} 个 · 点击切换）</span>
              </div>
              <button type="button" className="quant-btn" onClick={() => void loadBase()}>
                <RefreshCw size={12} />
                <span>刷新</span>
              </button>
            </div>

            <div className="quant-table-wrap">
              <table className="quant-table">
                <thead>
                  <tr>
                    <th>组合名称 / ID</th>
                    <th>绑定策略</th>
                    <th>最新记账日</th>
                    <th>最新净值 / 权益</th>
                    <th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  {portfolios.map((p) => (
                    <tr
                      key={p.portfolio_id}
                      className={selectedId === p.portfolio_id ? 'quant-row-selected' : ''}
                      onClick={() => setSelectedId(p.portfolio_id)}
                    >
                      <td>
                        <strong>{p.name}</strong>
                        <div style={{ fontSize: 11, color: 'var(--fg-muted)' }}>{p.portfolio_id}</div>
                      </td>
                      <td>{p.strategy_id}@{p.strategy_version}</td>
                      <td>{p.latest_trade_day || '尚未推进'}</td>
                      <td className="font-mono">
                        {p.latest_nav.toFixed(4)} / ¥{p.latest_equity.toLocaleString('zh-CN')}
                      </td>
                      <td><span className="quant-badge quant-badge-ok">{p.status}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {detail && (
          <CopilotPostmortemCard
            paperPortfolioId={detail.portfolio_id}
            baseObsidianMarkdown={buildPaperPortfolioObsidianMarkdown(detail)}
            title="盘后模拟盘投委会 AI 诊断与 Obsidian 卡片并入"
            testIdPrefix="quant-paper-postmortem"
          />
        )}
      </div>

      {/* Right 360px Sticky EOD Rebalance & Check Rail */}
      <aside className="sp-sticky-rail quant-aside-stack" data-testid="quant-paper-eod-rail">
        {/* EOD Manual Advance & Verification Card */}
        <div className="quant-section-card quant-rail-card">
          <div className="quant-card-header" style={{ marginBottom: 2 }}>
            <div className="quant-card-title" style={{ fontSize: 14 }}>
              <Wallet size={15} />
              <span>EOD 调仓与核对轨</span>
            </div>
            <span className="quant-badge quant-badge-ok">
              <ShieldCheck size={11} /> 非自动下单
            </span>
          </div>

          <div style={{ fontSize: 11.5, color: 'var(--fg-muted)', lineHeight: 1.45 }}>
            严格手工推进 · 零实盘自动下单 · 零后台定时调度（幂等防重复记账）。
          </div>

          {detail && (
            <div className="quant-rail-stat-grid">
              <div className="quant-rail-stat">
                <span>当前组合</span>
                <strong title={detail.name}>{detail.name}</strong>
              </div>
              <div className="quant-rail-stat">
                <span>最新记账日</span>
                <strong>{lastNav?.trade_day || '尚未推进'}</strong>
              </div>
              <div className="quant-rail-stat">
                <span>待调仓 / 持仓</span>
                <strong>{detail.pending_orders.length} 笔 / {detail.positions.length} 只</strong>
              </div>
              <div className="quant-rail-stat">
                <span>执行偏差</span>
                <strong>{lastNav ? `${lastNav.implementation_shortfall_bps.toFixed(1)} bps` : '0.0 bps'}</strong>
              </div>
            </div>
          )}

          <div className="quant-rail-actions">
            <button
              type="button"
              className="quant-btn quant-btn-primary quant-btn-block"
              onClick={handleAdvance}
              disabled={advancing || !detail}
              data-testid="quant-paper-advance-btn"
            >
              <Play size={13} />
              <span>{advancing ? '记账推进中…' : '手动推进今日记账 (EOD)'}</span>
            </button>
            <div className="quant-rail-row-2">
              <button
                type="button"
                className="quant-btn"
                style={{ justifyContent: 'center' }}
                onClick={handleCopyObsidian}
                disabled={!detail}
                data-testid="quant-paper-obsidian-btn"
              >
                <Copy size={12} />
                <span>Obsidian 月报</span>
              </button>
              <button
                type="button"
                className="quant-btn"
                style={{ justifyContent: 'center' }}
                onClick={() => void loadBase()}
              >
                <RefreshCw size={12} />
                <span>刷新核对</span>
              </button>
            </div>
          </div>
        </div>

        {/* Deploy New Paper Portfolio Card */}
        <div className="quant-section-card quant-rail-card">
          <div className="quant-card-header" style={{ marginBottom: 2 }}>
            <div className="quant-card-title" style={{ fontSize: 13.5 }}>
              <Plus size={14} />
              <span>部署新模拟组合</span>
            </div>
          </div>

          <div className="quant-rail-form">
            <label className="quant-field">
              <span>模拟组合名称</span>
              <input
                className="quant-input"
                value={name}
                onChange={(e) => setName(e.target.value)}
                data-testid="quant-paper-name-input"
              />
            </label>
            <label className="quant-field">
              <span>绑定冻结策略</span>
              <select
                className="quant-select"
                value={strategyId}
                onChange={(e) => setStrategyId(e.target.value)}
                data-testid="quant-paper-strategy-select"
              >
                {strategies.length === 0 && <option value="">请先在 Tab 3 注册策略</option>}
                {strategies.map((s) => (
                  <option key={s.strategy_id} value={s.strategy_id}>
                    {s.capabilities?.mode_label ? `[${s.capabilities.mode_label}] ` : s.strategy_kind === 'multi_pod' ? '[Multi-Pod] ' : ''}
                    {s.name} ({s.strategy_id}@{s.active_version || 'v1'})
                  </option>
                ))}
              </select>
              {selectedDeployMode === 'multi_pod' && (
                <span style={{ fontSize: 11, color: '#6366f1', marginTop: 2 }}>
                  已原生适配 Multi-Pod：盘后推进将按子策略动态权重与回撤控仓联合拆解生成个股 + ETF 明日调仓单。
                </span>
              )}
              {selectedDeployMode === 'multi_asset_etf' && (
                <span style={{ fontSize: 11, color: '#0284c7', marginTop: 2 }}>
                  已原生适配 ETF 动量轮动（0% 印花税、100 份一手）：盘后推进自动生成最新 ETF 轮动调仓单。
                </span>
              )}
              {!canDeploySelected && selectedDeployStrategy && (
                <span style={{ fontSize: 11, color: '#d97706', marginTop: 2 }}>
                  {selectedDeployStrategy.capabilities?.unsupported_reasons?.paper_trade ||
                    '当前策略形态暂不支持直接部署现货盘后模拟盘。'}
                </span>
              )}
            </label>
            <div className="quant-rail-row-2">
              <label className="quant-field">
                <span>初始资金（元）</span>
                <input
                  type="number"
                  className="quant-input"
                  step={100000}
                  value={initialCapital}
                  onChange={(e) => setInitialCapital(Number(e.target.value) || 1_000_000)}
                />
              </label>
              <label className="quant-field">
                <span>撮合价口径</span>
                <select
                  className="quant-select"
                  value={priceMode}
                  onChange={(e) => setPriceMode(e.target.value as typeof priceMode)}
                >
                  <option value="next_open">次日开盘</option>
                  <option value="vwap">次日 VWAP</option>
                  <option value="close">次日收盘</option>
                </select>
              </label>
            </div>
          </div>

          <div className="quant-rail-actions">
            <button
              type="button"
              className="quant-btn quant-btn-primary quant-btn-block"
              onClick={handleDeploy}
              disabled={deploying || !strategyId || !canDeploySelected}
              data-testid="quant-paper-deploy-btn"
            >
              <Plus size={13} />
              <span>{deploying ? '部署中…' : '一键部署模拟组合'}</span>
            </button>
          </div>
        </div>
      </aside>
    </div>
  );
}
