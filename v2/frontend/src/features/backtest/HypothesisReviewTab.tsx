import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  LineChart,
  RefreshCw,
  TrendingUp,
} from 'lucide-react';
import {
  fetchHypothesisReview,
  type HypothesisReviewData,
  type HypothesisReviewHorizon,
  type HypothesisReviewItem,
} from '../../api/backtests';
import { MagicCard } from '../../components/ui';

type ReviewHorizonKey = '5' | '20' | '60';
type ReviewFilterKey = 'all' | 'positive' | 'beat_benchmark' | 'mistake' | 'pending';

export interface HypothesisReviewTabProps {
  benchmarkCode?: string;
  onCarryToScenario: (item: HypothesisReviewItem) => void;
  onPickStock?: (stockCode: string) => void;
}

function fmtPct(val: number | null | undefined, signed = true): string {
  if (val == null || !Number.isFinite(val)) return '待满期';
  const prefix = signed && val > 0 ? '+' : '';
  return `${prefix}${val.toFixed(2)}%`;
}

function pctTone(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return 'var(--fg-muted)';
  if (val > 0) return 'var(--up)';
  if (val < 0) return 'var(--down)';
  return 'var(--fg-secondary)';
}

function renderHorizonCell(h: HypothesisReviewHorizon | undefined) {
  if (!h || h.status !== 'settled' || h.return_pct == null) {
    return (
      <span
        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px]"
        style={{ background: 'var(--surface-2)', color: 'var(--fg-muted)' }}
      >
        <Clock size={11} />
        待满期
      </span>
    );
  }
  return (
    <div className="tabular leading-tight">
      <div className="font-bold text-xs" style={{ color: pctTone(h.return_pct) }}>
        {fmtPct(h.return_pct)}
      </div>
      <div className="text-[11px]" style={{ color: pctTone(h.excess_return_pct) }}>
        超额 {h.excess_return_pct != null ? fmtPct(h.excess_return_pct) : '—'}
      </div>
    </div>
  );
}

export function HypothesisReviewTab({
  benchmarkCode = '000300.XSHG',
  onCarryToScenario,
  onPickStock,
}: HypothesisReviewTabProps) {
  const [data, setData] = useState<HypothesisReviewData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [horizonKey, setHorizonKey] = useState<ReviewHorizonKey>('20');
  const [filterKey, setFilterKey] = useState<ReviewFilterKey>('all');

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await fetchHypothesisReview({ benchmarkCode, limit: 200 });
      if (!resp.ok || !resp.data) {
        throw new Error(resp.error || '读取假设账本兑现复盘失败');
      }
      setData(resp.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取假设账本兑现复盘失败');
    } finally {
      setLoading(false);
    }
  }, [benchmarkCode]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeSummary = data?.summary_by_horizon?.[horizonKey] ?? null;

  const filteredItems = useMemo(() => {
    const rows = data?.items ?? [];
    return rows.filter((item) => {
      const h = item.horizons?.[horizonKey];
      const settled = h?.status === 'settled' && h.return_pct != null;
      if (filterKey === 'all') return true;
      if (filterKey === 'pending') return !settled;
      if (filterKey === 'positive') return settled && (h.return_pct ?? 0) > 0;
      if (filterKey === 'beat_benchmark') return settled && h.excess_return_pct != null && h.excess_return_pct > 0;
      if (filterKey === 'mistake') return settled ? Boolean(h.is_mistake) : item.is_mistake;
      return true;
    });
  }, [data?.items, horizonKey, filterKey]);

  const filterPills: Array<{ id: ReviewFilterKey; label: string }> = [
    { id: 'all', label: '全部' },
    { id: 'positive', label: '已兑现盈利' },
    { id: 'beat_benchmark', label: '跑赢基准' },
    { id: 'mistake', label: '错题复盘' },
    { id: 'pending', label: '待到期' },
  ];

  const horizonPills: Array<{ id: ReviewHorizonKey; label: string }> = [
    { id: '5', label: 'T+5' },
    { id: '20', label: 'T+20' },
    { id: '60', label: 'T+60' },
  ];

  return (
    <div className="space-y-4" data-panel="hypothesis-review-tab">
      {/* Horizon & Filter Pill Strip */}
      <div
        className="surface-2-card rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3"
        data-testid="hypothesis-review-toolbar"
      >
        <div className="flex flex-wrap items-center gap-3">
          <div className="inline-flex items-center gap-1" role="group" aria-label="兑现窗口切换">
            <span className="text-xs font-semibold mr-1" style={{ color: 'var(--fg-muted)' }}>
              结算窗口
            </span>
            {horizonPills.map((p) => {
              const active = horizonKey === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  data-horizon-pill={p.id}
                  onClick={() => setHorizonKey(p.id)}
                  className="px-2.5 py-1 rounded-full text-xs font-semibold border cursor-pointer transition-colors"
                  style={{
                    background: active ? 'var(--accent)' : 'var(--surface-1)',
                    borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                    color: active ? '#ffffff' : 'var(--fg-secondary)',
                  }}
                >
                  {p.label}
                </button>
              );
            })}
          </div>

          <div className="inline-flex flex-wrap items-center gap-1" role="group" aria-label="假设状态筛选">
            <span className="text-xs font-semibold mr-1" style={{ color: 'var(--fg-muted)' }}>
              筛选
            </span>
            {filterPills.map((p) => {
              const active = filterKey === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  data-filter-pill={p.id}
                  onClick={() => setFilterKey(p.id)}
                  className="px-2.5 py-1 rounded-full text-xs font-medium border cursor-pointer transition-colors"
                  style={{
                    background: active ? 'var(--accent-soft)' : 'var(--surface-1)',
                    borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                    color: active ? 'var(--accent)' : 'var(--fg-secondary)',
                  }}
                >
                  {p.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--fg-muted)' }}>
          {data?.latest_trade_day && (
            <span className="tabular">
              行情截至 {data.latest_trade_day} · 基准 {data.benchmark_code}
            </span>
          )}
          <button
            type="button"
            className="quiet-button compact"
            disabled={loading}
            onClick={() => void loadData()}
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            <span>刷新复盘</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="error-banner">
          <AlertTriangle size={15} />
          <span>{error}</span>
        </div>
      )}

      {/* Top 4 KPI Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3" data-testid="hypothesis-review-kpis">
        <MagicCard className="rounded-2xl p-3.5">
          <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
            总假设数 · 已结算（T+{horizonKey}）
          </span>
          <strong className="text-xl font-bold block mt-1 tabular" style={{ color: 'var(--fg-primary)' }}>
            {activeSummary ? `${activeSummary.settled_count} / ${activeSummary.total_hypotheses}` : loading ? '…' : '0 / 0'}
          </strong>
          <small className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
            待满期 {activeSummary?.pending_count ?? 0} 条 · 错题 {activeSummary?.mistake_count ?? 0} 条
          </small>
        </MagicCard>

        <MagicCard className="rounded-2xl p-3.5">
          <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
            绝对胜率（收益 &gt; 0）
          </span>
          <strong
            className="text-xl font-bold block mt-1 tabular"
            style={{
              color:
                activeSummary?.win_rate_pct != null
                  ? activeSummary.win_rate_pct >= 50
                    ? 'var(--up)'
                    : 'var(--down)'
                  : 'var(--fg-muted)',
            }}
          >
            {activeSummary?.win_rate_pct != null ? `${activeSummary.win_rate_pct.toFixed(1)}%` : '—'}
          </strong>
          <small className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
            平均收益 {activeSummary?.avg_return_pct != null ? fmtPct(activeSummary.avg_return_pct) : '—'}
          </small>
        </MagicCard>

        <MagicCard className="rounded-2xl p-3.5">
          <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
            跑赢基准比例
          </span>
          <strong
            className="text-xl font-bold block mt-1 tabular"
            style={{
              color:
                activeSummary?.beat_benchmark_rate_pct != null
                  ? activeSummary.beat_benchmark_rate_pct >= 50
                    ? 'var(--up)'
                    : 'var(--down)'
                  : 'var(--fg-muted)',
            }}
          >
            {activeSummary?.beat_benchmark_rate_pct != null
              ? `${activeSummary.beat_benchmark_rate_pct.toFixed(1)}%`
              : '—'}
          </strong>
          <small className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            对比同期 {data?.benchmark_code || benchmarkCode}
          </small>
        </MagicCard>

        <MagicCard className="rounded-2xl p-3.5">
          <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
            平均超额 · 盈亏比
          </span>
          <strong
            className="text-xl font-bold block mt-1 tabular"
            style={{ color: pctTone(activeSummary?.avg_excess_pct) }}
          >
            {activeSummary?.avg_excess_pct != null ? fmtPct(activeSummary.avg_excess_pct) : '—'}
          </strong>
          <small className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
            盈亏比 {activeSummary?.payoff_ratio != null ? `${activeSummary.payoff_ratio.toFixed(2)}x` : '—（需盈亏双样本）'}
          </small>
        </MagicCard>
      </div>

      {/* Hypothesis Ledger Realization Table */}
      <div
        className="surface-2-card rounded-2xl overflow-hidden border"
        style={{ borderColor: 'var(--border-subtle)' }}
        data-testid="hypothesis-review-table-wrap"
      >
        {loading && !data ? (
          <p className="text-xs py-8 text-center m-0" style={{ color: 'var(--fg-muted)' }}>
            正在基于本地 qdc_market.sqlite（后复权）结算历史个股假设…
          </p>
        ) : filteredItems.length === 0 ? (
          <div className="py-8 px-4 text-center space-y-1">
            <p className="text-xs font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
              {data && data.total_hypotheses > 0
                ? '当前筛选条件下暂无匹配的假设记录'
                : '尚未记录个股研究假设'}
            </p>
            <p className="text-[11px] m-0" style={{ color: 'var(--fg-muted)' }}>
              在「04 个股尽调」点击“记一笔研究假设”或在「情景验算」点击“一键推送为研究事件”即可自动进入兑现复盘。
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr
                  className="text-left border-b"
                  style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}
                >
                  <th className="py-2.5 px-3">研究假设与逻辑笔记</th>
                  <th className="py-2.5 px-2 whitespace-nowrap">建仓日</th>
                  <th className="py-2.5 px-2">标的篮子</th>
                  <th className="py-2.5 px-2 text-right whitespace-nowrap">T+5</th>
                  <th className="py-2.5 px-2 text-right whitespace-nowrap">T+20</th>
                  <th className="py-2.5 px-2 text-right whitespace-nowrap">T+60</th>
                  <th className="py-2.5 px-2 text-right whitespace-nowrap">最大回撤</th>
                  <th className="py-2.5 px-2 text-center whitespace-nowrap">状态</th>
                  <th className="py-2.5 px-3 text-right whitespace-nowrap">联动操作</th>
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((item) => {
                  const activeH = item.horizons?.[horizonKey];
                  const isSettled = activeH?.status === 'settled' && activeH.return_pct != null;
                  const rowIsMistake = isSettled ? Boolean(activeH.is_mistake) : item.is_mistake;
                  const badge = !isSettled
                    ? { label: '待满期', bg: 'var(--surface-1)', color: 'var(--fg-muted)' }
                    : rowIsMistake
                      ? { label: '错题', bg: 'rgba(16,185,129,0.14)', color: 'var(--down)' }
                      : activeH.excess_return_pct != null && activeH.excess_return_pct > 0
                        ? { label: '跑赢', bg: 'rgba(244,63,94,0.14)', color: 'var(--up)' }
                        : { label: '跑输', bg: 'rgba(245,158,11,0.14)', color: 'var(--gold)' };

                  const mddVal = activeH?.max_drawdown_pct ?? item.max_drawdown_pct;
                  const primaryCode = item.symbols[0] || '';

                  return (
                    <tr
                      key={item.research_event_id}
                      data-hypothesis-row={item.research_event_id}
                      className="border-b last:border-b-0"
                      style={{ borderColor: 'var(--border-subtle)' }}
                    >
                      <td className="py-2.5 px-3 max-w-[280px]">
                        <div className="font-bold truncate" style={{ color: 'var(--fg-primary)' }} title={item.title}>
                          {item.title}
                        </div>
                        {item.user_note && (
                          <div
                            className="text-[11px] mt-0.5 line-clamp-2"
                            style={{ color: 'var(--fg-secondary)' }}
                            title={item.user_note}
                          >
                            {item.user_note}
                          </div>
                        )}
                        <div className="text-[10px] mt-0.5 font-mono" style={{ color: 'var(--fg-muted)' }}>
                          {item.domain_id ? `${item.domain_id} · ` : ''}
                          {item.research_event_id}
                        </div>
                      </td>
                      <td className="py-2.5 px-2 whitespace-nowrap font-mono tabular" style={{ color: 'var(--fg-secondary)' }}>
                        {item.entry_date || '—'}
                      </td>
                      <td className="py-2.5 px-2">
                        <div className="flex flex-wrap gap-1 max-w-[220px]">
                          {item.stocks.slice(0, 4).map((s) => (
                            <button
                              key={`${item.research_event_id}-${s.stock_code}`}
                              type="button"
                              onClick={() => onPickStock?.(s.stock_code)}
                              className="px-1.5 py-0.5 rounded border text-[11px] cursor-pointer"
                              style={{
                                background: 'var(--surface-1)',
                                borderColor: 'var(--border-subtle)',
                                color: 'var(--fg-primary)',
                              }}
                              title={`查看 ${s.stock_name} (${s.stock_code}) 个股 K 线与尽调`}
                            >
                              {s.stock_name || s.stock_code}
                            </button>
                          ))}
                          {item.stocks.length > 4 && (
                            <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                              +{item.stocks.length - 4}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="py-2.5 px-2 text-right">{renderHorizonCell(item.horizons?.['5'])}</td>
                      <td className="py-2.5 px-2 text-right">{renderHorizonCell(item.horizons?.['20'])}</td>
                      <td className="py-2.5 px-2 text-right">{renderHorizonCell(item.horizons?.['60'])}</td>
                      <td className="py-2.5 px-2 text-right font-mono tabular" style={{ color: mddVal != null ? 'var(--down)' : 'var(--fg-muted)' }}>
                        {mddVal != null ? `${mddVal.toFixed(2)}%` : '—'}
                      </td>
                      <td className="py-2.5 px-2 text-center">
                        <span
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap"
                          style={{ background: badge.bg, color: badge.color }}
                        >
                          {badge.label === '跑赢' ? <TrendingUp size={11} /> : badge.label === '待满期' ? <Clock size={11} /> : <CheckCircle2 size={11} />}
                          {badge.label}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            className="quiet-button compact"
                            data-action="carry-hypothesis-to-scenario"
                            onClick={() => onCarryToScenario(item)}
                            style={{ borderColor: 'var(--accent)', color: 'var(--accent)' }}
                          >
                            <span>带入情景验算</span>
                            <ArrowRight size={12} />
                          </button>
                          {primaryCode && onPickStock && (
                            <button
                              type="button"
                              className="quiet-button compact"
                              data-action="hypothesis-open-stock"
                              onClick={() => onPickStock(primaryCode)}
                            >
                              <LineChart size={12} />
                              <span>看个股 K 线</span>
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
