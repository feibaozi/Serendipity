import React, { useCallback, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts';
import {
  Copy,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Wallet,
} from 'lucide-react';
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
import { useECharts } from '../../components/charts/useECharts';
import { toast } from '../../components/ui';
import {
  buildPaperPortfolioObsidianMarkdown,
  copyMarkdownToClipboard,
} from '../../utils/quantObsidianCard';
import { CopilotPostmortemCard } from './CopilotPostmortemCard';

interface PaperTradingTabProps {
  refreshTick: number;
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
  const ref = useECharts(echarts, option, 'svg');
  return <div ref={ref} className="quant-chart-box" style={{ height }} data-testid={testId} />;
}

export function PaperTradingTab({ refreshTick }: PaperTradingTabProps) {
  const [strategies, setStrategies] = useState<QuantStrategyListItem[]>([]);
  const [portfolios, setPortfolios] = useState<QuantPaperPortfolioItem[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [detail, setDetail] = useState<QuantPaperPortfolioDetail | null>(null);
  const [deploying, setDeploying] = useState(false);
  const [advancing, setAdvancing] = useState(false);
  const [subTab, setSubTab] = useState<'pending' | 'positions' | 'orders'>('pending');

  // Deploy form
  const [name, setName] = useState('多因子盘后模拟组合 #1');
  const [strategyId, setStrategyId] = useState('');
  const [initialCapital, setInitialCapital] = useState(1_000_000);
  const [priceMode, setPriceMode] = useState<'next_open' | 'vwap' | 'close'>('next_open');

  const loadBase = useCallback(async () => {
    try {
      const [sRes, pRes] = await Promise.all([fetchQuantStrategies(), fetchQuantPaperPortfolios()]);
      setStrategies(sRes.items);
      setPortfolios(pRes.items);
      if (!strategyId && sRes.items.length > 0) setStrategyId(sRes.items[0].strategy_id);
      if (!selectedId && pRes.items.length > 0) setSelectedId(pRes.items[0].portfolio_id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '加载模拟盘列表失败');
    }
  }, [strategyId, selectedId]);

  useEffect(() => {
    void loadBase();
  }, [loadBase, refreshTick]);

  const loadDetail = useCallback(async (pid: string) => {
    if (!pid) {
      setDetail(null);
      return;
    }
    try {
      const res = await fetchQuantPaperPortfolioDetail(pid);
      setDetail(res);
    } catch {
      setDetail(null);
    }
  }, []);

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
    try {
      const res = await advanceQuantPaperPortfolio(selectedId);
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

  return (
    <div className="quant-tab-body" data-testid="quant-paper-trading-tab">
      {/* Safety Banner + Deploy Bar */}
      <div className="quant-section-card">
        <div className="quant-card-header">
          <div className="quant-card-title">
            <Wallet size={15} />
            <span>盘后模拟盘部署（严格手工推进 · 零实盘自动下单 · 零后台自动调度）</span>
          </div>
          <span className="quant-badge quant-badge-ok">
            <ShieldCheck size={11} /> 非自动下单护栏生效
          </span>
        </div>

        <div className="quant-launcher-grid">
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
                  {s.name} ({s.strategy_id}@{s.active_version || 'v1'})
                </option>
              ))}
            </select>
          </label>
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
              <option value="next_open">次日开盘价 (next_open)</option>
              <option value="vwap">次日成交均价 (vwap)</option>
              <option value="close">次日收盘价 (close)</option>
            </select>
          </label>
          <div className="quant-field" style={{ justifyContent: 'flex-end' }}>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              onClick={handleDeploy}
              disabled={deploying || !strategyId}
              data-testid="quant-paper-deploy-btn"
              style={{ height: 34 }}
            >
              <Plus size={13} />
              <span>{deploying ? '部署中…' : '一键部署模拟组合'}</span>
            </button>
          </div>
        </div>
      </div>

      {/* Portfolio List & Active Detail */}
      {portfolios.length > 0 && (
        <div className="quant-section-card">
          <div className="quant-card-header">
            <div className="quant-card-title">
              <span>在跑模拟组合（{portfolios.length} 个）</span>
            </div>
            <div className="quant-toolbar">
              <button type="button" className="quant-btn" onClick={() => void loadBase()}>
                <RefreshCw size={13} />
                <span>刷新</span>
              </button>
              {detail && (
                <>
                  <button
                    type="button"
                    className="quant-btn"
                    onClick={handleCopyObsidian}
                    data-testid="quant-paper-obsidian-btn"
                  >
                    <Copy size={13} />
                    <span>复制 Obsidian 月报卡片</span>
                  </button>
                  <button
                    type="button"
                    className="quant-btn quant-btn-primary"
                    onClick={handleAdvance}
                    disabled={advancing}
                    data-testid="quant-paper-advance-btn"
                  >
                    <Play size={13} />
                    <span>{advancing ? '记账推进中…' : '手动推进今日记账 (EOD)'}</span>
                  </button>
                </>
              )}
            </div>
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
                    <td>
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
        <>
          {/* KPI Strip */}
          <div className="quant-kpi-grid" data-testid="quant-paper-kpi-strip">
            <div className="quant-kpi-card">
              <span className="quant-kpi-label">模拟盘净值 / 总权益</span>
              <strong>{detail.latest_nav.toFixed(4)} / ¥{detail.latest_equity.toLocaleString('zh-CN')}</strong>
            </div>
            <div className="quant-kpi-card">
              <span className="quant-kpi-label">理论无摩擦净值</span>
              <strong>{lastNav ? lastNav.theoretical_nav.toFixed(4) : '1.0000'}</strong>
            </div>
            <div className="quant-kpi-card">
              <span className="quant-kpi-label">执行偏差 (Implementation Shortfall)</span>
              <strong>{lastNav ? `${lastNav.implementation_shortfall_bps.toFixed(1)} bps` : '0.0 bps'}</strong>
            </div>
            <div className="quant-kpi-card">
              <span className="quant-kpi-label">明日建议调仓 / 当前持仓</span>
              <strong>{detail.pending_orders.length} 笔 / {detail.positions.length} 只</strong>
            </div>
          </div>

          {/* Implementation Shortfall SVG Chart */}
          {navOption && (
            <div className="quant-section-card">
              <div className="quant-card-header">
                <div className="quant-card-title">
                  <span>回测理论净值 vs 盘后模拟盘净值（Implementation Shortfall 执行偏差双曲线）</span>
                </div>
              </div>
              <QuantSvgChart option={navOption} height={280} testId="quant-paper-nav-chart" />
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
              </div>
            </div>

            {subTab === 'pending' && (
              <div className="quant-table-wrap" style={{ maxHeight: 240, overflowY: 'auto' }}>
                {detail.pending_orders.length === 0 ? (
                  <div className="quant-empty">点击「手动推进今日记账 (EOD)」后将生成次日建议调仓清单。</div>
                ) : (
                  <table className="quant-table">
                    <thead>
                      <tr>
                        <th>信号日</th>
                        <th>标的</th>
                        <th>方向</th>
                        <th>目标权重</th>
                        <th>说明</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.pending_orders.map((o) => (
                        <tr key={o.order_id}>
                          <td>{o.signal_day}</td>
                          <td><strong>{o.instrument_id}</strong></td>
                          <td>{o.side}</td>
                          <td>{fmtPct(o.target_weight)}</td>
                          <td style={{ fontSize: 11.5 }}>{o.detail}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}

            {subTab === 'positions' && (
              <div className="quant-table-wrap" style={{ maxHeight: 240, overflowY: 'auto' }}>
                {detail.positions.length === 0 ? (
                  <div className="quant-empty">当前为空仓（首日推进将生成次日建仓清单，次日推进后完成建仓）。</div>
                ) : (
                  <table className="quant-table">
                    <thead>
                      <tr>
                        <th>标的</th>
                        <th>总持股 / T+1可卖</th>
                        <th>最新价</th>
                        <th>市值</th>
                        <th>权重</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.positions.map((p) => (
                        <tr key={p.instrument_id}>
                          <td><strong>{p.instrument_id}</strong></td>
                          <td>{p.total_shares} / {p.sellable_shares}</td>
                          <td>{p.last_price.toFixed(2)}</td>
                          <td>¥{p.market_value.toLocaleString('zh-CN')}</td>
                          <td>{fmtPct(p.weight)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}

            {subTab === 'orders' && (
              <div className="quant-table-wrap" style={{ maxHeight: 240, overflowY: 'auto' }}>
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
                          <td>{o.filled_qty} / {o.fill_price.toFixed(2)}</td>
                          <td style={{ fontSize: 11.5 }}>{o.block_reason || o.detail}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}
          </div>

          <CopilotPostmortemCard
            paperPortfolioId={detail.portfolio_id}
            baseObsidianMarkdown={buildPaperPortfolioObsidianMarkdown(detail)}
            title="盘后模拟盘投委会 AI 诊断与 Obsidian 卡片并入"
            testIdPrefix="quant-paper-postmortem"
          />
        </>
      )}
    </div>
  );
}
