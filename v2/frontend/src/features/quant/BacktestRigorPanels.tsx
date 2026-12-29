import React from 'react';
import { Activity, CalendarRange, ShieldCheck, SplitSquareHorizontal, Thermometer } from 'lucide-react';
import type { QuantBacktestKpis, QuantBacktestSliceMetrics } from '../../api/quant';

interface BacktestRigorPanelsProps {
  kpis: QuantBacktestKpis;
}

function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${(v * 100).toFixed(digits)}%`;
}

function fmtSignedPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  const sign = v > 0 ? '+' : '';
  return `${sign}${(v * 100).toFixed(digits)}%`;
}

function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return v.toFixed(digits);
}

function retColor(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return 'var(--fg-muted)';
  if (v > 0.0001) return '#ef4444';
  if (v < -0.0001) return '#10b981';
  return 'var(--fg-secondary)';
}

function SliceRow({ label, slice }: { label: string; slice: QuantBacktestSliceMetrics | null | undefined }) {
  if (!slice) {
    return (
      <tr>
        <td style={{ fontWeight: 500 }}>{label}</td>
        <td colSpan={6} style={{ color: 'var(--fg-muted)', textAlign: 'center' }}>
          样本交易日不足，暂无此窗口统计
        </td>
      </tr>
    );
  }
  return (
    <tr>
      <td style={{ fontWeight: 600 }}>{label}</td>
      <td className="tabular-nums">{slice.trading_days} 日</td>
      <td className="tabular-nums" style={{ color: retColor(slice.annual_return), fontWeight: 600 }}>
        {fmtSignedPct(slice.annual_return)}
      </td>
      <td className="tabular-nums" style={{ color: retColor(slice.annual_excess_return), fontWeight: 600 }}>
        {fmtSignedPct(slice.annual_excess_return)}
      </td>
      <td className="tabular-nums">{fmtNum(slice.sharpe)}</td>
      <td className="tabular-nums" style={{ color: '#10b981' }}>
        {fmtPct(slice.max_drawdown)}
      </td>
      <td className="tabular-nums">{fmtNum(slice.information_ratio)}</td>
    </tr>
  );
}

export const BacktestRigorPanels: React.FC<BacktestRigorPanelsProps> = ({ kpis }) => {
  const yearly = kpis.yearly_breakdown ?? [];
  const regimes = kpis.regime_breakdown ?? [];
  const tradeStats = kpis.trade_stats;
  const blocked = kpis.blocked_breakdown;
  const costDrag = kpis.cost_drag;
  const isOos = kpis.is_oos_split;
  const decay = kpis.period_decay;
  const sanity = kpis.data_sanity_audit;

  const hasAnyRigorData =
    yearly.length > 0 ||
    regimes.length > 0 ||
    Boolean(tradeStats) ||
    Boolean(blocked) ||
    Boolean(isOos) ||
    Boolean(decay) ||
    Boolean(sanity);

  if (!hasAnyRigorData) {
    return null;
  }

  const topReasonEntries = blocked ? Object.entries(blocked.by_reason ?? {}).slice(0, 4) : [];

  return (
    <>
      {/* Row A (12-col): FIFO Trade Quality + Dual-Track Blocked + Cost Drag + Data Sanity Audit */}
      <div className="quant-section-card sp-col-12" data-testid="quant-bt-rigor-audit-strip">
        <div className="quant-card-header" style={{ marginBottom: 10 }}>
          <div className="quant-card-title" style={{ fontSize: 13.5 }}>
            <ShieldCheck size={15} />
            <span>机构级交易质量、执行摩擦与数据健康审计</span>
          </div>
          <div className="flex flex-wrap items-center gap-2" style={{ fontSize: 11.5 }}>
            {kpis.sharpe_raw_rf0 !== undefined && (
              <span className="quant-badge">
                夏普 r_f={fmtPct(kpis.risk_free_rate ?? 0.02, 1)}：{fmtNum(kpis.sharpe_annual)}（原 r_f=0：{fmtNum(kpis.sharpe_raw_rf0)}）
              </span>
            )}
            {kpis.excess_max_drawdown !== undefined && (
              <span className="quant-badge">
                超额最大回撤：{fmtPct(kpis.excess_max_drawdown)} · 最长水下：{kpis.max_underwater_days ?? kpis.max_drawdown_days} 日
              </span>
            )}
          </div>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
            gap: 10,
          }}
        >
          {/* FIFO Closed Trade Stats */}
          <div className="quant-kpi-card" style={{ padding: '10px 12px' }}>
            <span className="quant-kpi-label">FIFO 闭环交易质量</span>
            <strong className="tabular-nums" style={{ fontSize: 15 }}>
              胜率 {fmtPct(tradeStats?.trade_win_rate, 1)} · 盈亏比 {fmtNum(tradeStats?.profit_loss_ratio)}
            </strong>
            <small style={{ color: 'var(--fg-muted)' }}>
              已闭环 {tradeStats?.closed_trades ?? 0} 笔（盈 {tradeStats?.win_trades ?? 0} / 亏 {tradeStats?.loss_trades ?? 0}）· 均持{' '}
              {tradeStats?.avg_holding_days != null ? `${tradeStats.avg_holding_days.toFixed(1)} 天` : '—'}
            </small>
            <small style={{ color: 'var(--fg-muted)' }}>
              均盈 {fmtSignedPct(tradeStats?.avg_win_pct)} / 均亏 {fmtSignedPct(tradeStats?.avg_loss_pct)}
            </small>
          </div>

          {/* Dual-Track Blocked Breakdown */}
          <div className="quant-kpi-card" style={{ padding: '10px 12px' }}>
            <span className="quant-kpi-label">双轨受阻订单拆解</span>
            <strong className="tabular-nums" style={{ fontSize: 15 }}>
              真实流动性受阻 {fmtPct(blocked?.market_blocked_rate, 1)}（{blocked?.market_blocked_count ?? 0} 笔）
            </strong>
            <small style={{ color: 'var(--fg-muted)' }}>
              碎股/尾款不足1手：{blocked?.sizing_blocked_count ?? 0} 笔（不计入流动性红牌）
            </small>
            {topReasonEntries.length > 0 && (
              <small style={{ color: 'var(--fg-muted)' }}>
                明细：{topReasonEntries.map(([k, v]) => `${k}(${v})`).join(' · ')}
              </small>
            )}
          </div>

          {/* Cost Drag & Cash Ratio */}
          <div className="quant-kpi-card" style={{ padding: '10px 12px' }}>
            <span className="quant-kpi-label">交易成本拖累与闲置现金</span>
            <strong className="tabular-nums" style={{ fontSize: 15 }}>
              总摩擦 {fmtPct(costDrag?.total_cost_pct_of_capital, 2)} · 均现金 {fmtPct(costDrag?.avg_cash_ratio, 1)}
            </strong>
            <small style={{ color: 'var(--fg-muted)' }}>
              佣金 {fmtPct(costDrag?.commission_pct, 2)} · 印花税 {fmtPct(costDrag?.stamp_duty_pct, 2)} · 滑点{' '}
              {fmtPct(costDrag?.slippage_pct, 2)}
            </small>
            {costDrag?.cash_parking_return_contrib !== undefined && costDrag.cash_parking_return_contrib > 0 && (
              <small style={{ color: '#10b981' }}>
                闲置现金停泊贡献：+{fmtPct(costDrag.cash_parking_return_contrib, 2)}
              </small>
            )}
          </div>

          {/* Data Sanity Audit */}
          <div className="quant-kpi-card" style={{ padding: '10px 12px' }}>
            <span className="quant-kpi-label">数据健康护栏（自动防污染）</span>
            <strong className="tabular-nums" style={{ fontSize: 15 }}>
              拦截脏分红 {sanity?.corrupt_dividends_blocked ?? 0} 条 · 异常跳变 {sanity?.extreme_ret_days_flagged ?? 0} 条
            </strong>
            <small style={{ color: 'var(--fg-muted)' }}>
              成分股调出全市场补齐：{sanity?.universe_exit_bars_backfilled ?? 0} 条（保障离池正常平仓）
            </small>
          </div>
        </div>
      </div>

      {/* Row B (6:6): IS/OOS & Period Decay + 5-Tier Market Regime Breakdown */}
      <div className="quant-section-card sp-col-6" data-testid="quant-bt-decay-card">
        <div className="quant-card-header">
          <div className="quant-card-title" style={{ fontSize: 13.5 }}>
            <SplitSquareHorizontal size={15} />
            <span>样本内外（IS/OOS）与近期衰减检验</span>
          </div>
          {isOos && (
            <span
              className={`quant-badge ${
                isOos.oos_sharpe_decay_ratio != null && isOos.oos_sharpe_decay_ratio < 0.5
                  ? 'quant-badge-danger'
                  : 'quant-badge-ok'
              }`}
            >
              切割日 {isOos.split_date} · OOS/IS夏普比 {fmtNum(isOos.oos_sharpe_decay_ratio)}
            </span>
          )}
        </div>

        <div className="quant-table-wrap">
          <table className="quant-table">
            <thead>
              <tr>
                <th>考察区间</th>
                <th>交易日</th>
                <th>年化收益</th>
                <th>年化超额</th>
                <th>夏普</th>
                <th>最大回撤</th>
                <th>信息比 IR</th>
              </tr>
            </thead>
            <tbody>
              {isOos && (
                <>
                  <SliceRow label={`样本内 IS (< ${isOos.split_date})`} slice={isOos.is_kpis} />
                  <SliceRow label={`样本外 OOS (≥ ${isOos.split_date})`} slice={isOos.oos_kpis} />
                </>
              )}
              <SliceRow label="近 1 年（252日）" slice={decay?.recent_1y} />
              <SliceRow label="近 3 年（756日）" slice={decay?.recent_3y} />
              <SliceRow label="全样本" slice={decay?.full} />
            </tbody>
          </table>
        </div>
      </div>

      <div className="quant-section-card sp-col-6" data-testid="quant-bt-regime-card">
        <div className="quant-card-header">
          <div className="quant-card-title" style={{ fontSize: 13.5 }}>
            <Thermometer size={15} />
            <span>5 档市场环境温度计切片</span>
          </div>
          <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>检验牛/熊/震荡环境超额来源</span>
        </div>

        {regimes.length > 0 ? (
          <div className="quant-table-wrap">
            <table className="quant-table">
              <thead>
                <tr>
                  <th>市场环境</th>
                  <th>交易日 (占比)</th>
                  <th>策略年化</th>
                  <th>基准年化</th>
                  <th>超额年化</th>
                  <th>超额日胜率</th>
                </tr>
              </thead>
              <tbody>
                {regimes.map((r) => (
                  <tr key={r.regime_label}>
                    <td style={{ fontWeight: 600 }}>{r.regime_label}</td>
                    <td className="tabular-nums">
                      {r.trading_days} ({fmtPct(r.share_pct, 0)})
                    </td>
                    <td className="tabular-nums" style={{ color: retColor(r.strategy_annual_return) }}>
                      {fmtSignedPct(r.strategy_annual_return, 1)}
                    </td>
                    <td className="tabular-nums" style={{ color: retColor(r.benchmark_annual_return) }}>
                      {fmtSignedPct(r.benchmark_annual_return, 1)}
                    </td>
                    <td className="tabular-nums" style={{ color: retColor(r.excess_annual_return), fontWeight: 600 }}>
                      {fmtSignedPct(r.excess_annual_return, 1)}
                    </td>
                    <td className="tabular-nums">{fmtPct(r.excess_win_rate, 1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="quant-empty" style={{ padding: '24px 12px' }}>
            <Activity size={14} style={{ display: 'inline', marginRight: 6 }} />
            当前回测区间暂未匹配到市场环境温度计切片数据。
          </div>
        )}
      </div>

      {/* Row C (12-col): Calendar Year Breakdown Table */}
      {yearly.length > 0 && (
        <div className="quant-section-card sp-col-12" data-testid="quant-bt-yearly-card">
          <div className="quant-card-header">
            <div className="quant-card-title" style={{ fontSize: 13.5 }}>
              <CalendarRange size={15} />
              <span>分自然年收益与超额一致性拆解</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="quant-badge">
                年度跑赢基准胜率：{fmtPct(kpis.yearly_excess_win_rate, 0)}
              </span>
              <span
                className={`quant-badge ${
                  kpis.top_year_profit_share != null && kpis.top_year_profit_share > 0.6
                    ? 'quant-badge-warn'
                    : 'quant-badge-ok'
                }`}
              >
                单年最高盈利集中度：{fmtPct(kpis.top_year_profit_share, 1)}
              </span>
            </div>
          </div>

          <div className="quant-table-wrap">
            <table className="quant-table">
              <thead>
                <tr>
                  <th>自然年</th>
                  <th>交易日</th>
                  <th>策略收益</th>
                  <th>基准收益</th>
                  <th>年度超额</th>
                  <th>年度夏普</th>
                  <th>最大回撤</th>
                  <th>超额最大回撤</th>
                </tr>
              </thead>
              <tbody>
                {yearly.map((y) => (
                  <tr key={y.year}>
                    <td style={{ fontWeight: 600 }}>{y.year}</td>
                    <td className="tabular-nums">{y.trading_days}</td>
                    <td className="tabular-nums" style={{ color: retColor(y.strategy_return), fontWeight: 600 }}>
                      {fmtSignedPct(y.strategy_return)}
                    </td>
                    <td className="tabular-nums" style={{ color: retColor(y.benchmark_return) }}>
                      {fmtSignedPct(y.benchmark_return)}
                    </td>
                    <td className="tabular-nums" style={{ color: retColor(y.excess_return), fontWeight: 600 }}>
                      {fmtSignedPct(y.excess_return)}
                    </td>
                    <td className="tabular-nums">{fmtNum(y.sharpe)}</td>
                    <td className="tabular-nums" style={{ color: '#10b981' }}>
                      {fmtPct(y.max_drawdown)}
                    </td>
                    <td className="tabular-nums" style={{ color: '#10b981' }}>
                      {fmtPct(y.excess_max_drawdown)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
};

export default BacktestRigorPanels;
