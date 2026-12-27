import React, { useCallback, useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { HeatmapChart } from 'echarts/charts';
import {
  GridComponent,
  TooltipComponent,
  VisualMapComponent,
} from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import {
  ArrowRight,
  ArrowUpDown,
  Check,
  Play,
  Plus,
  Sparkles,
  Trophy,
} from 'lucide-react';
import {
  runQuantFactorTournament,
  type QuantTournamentResponse,
  type QuantTournamentRow,
} from '../../api/quant';
import { useECharts } from '../../components/charts/useECharts';
import type { EChartsCoreOption } from '../../components/charts/chartRuntimeTypes';
import { ProChartFrame } from '../../components/charts/pro';
import { toast } from '../../components/ui';
import { useBackgroundTasks } from '../shell/backgroundTasks';
import { useTheme } from '../theme/ThemeProvider';
import {
  evaluateTournamentRowVerdict,
  type OverallVerdictLevel,
} from './quantVerdictEngine';
import { getFactorDisplay } from './factorDisplay';

echarts.use([HeatmapChart, GridComponent, TooltipComponent, VisualMapComponent, SVGRenderer]);

export interface FactorTournamentPanelProps {
  factorCart: string[];
  onAddToFactorCart?: (factorId: string) => void;
  onBuildStrategyFromCart?: (ensureFactorId?: string) => void;
  onDrillDownDiagnostic: (factorId: string) => void;
}

type SortKey =
  | 'abs_rank_icir'
  | 'abs_rank_ic_mean'
  | 'rank_ic_nw_t'
  | 'cost_20bps_ls_annualized_return'
  | 'top_turnover_mean'
  | 'monotonicity_score';

type CategoryFilter = 'all' | 'serendipity' | 'style_barra' | 'other';
type VerdictFilter = 'all' | 'usable' | 'caution' | 'reject';

const VERDICT_BADGE_STYLE: Record<OverallVerdictLevel, { color: string; bg: string }> = {
  usable: { color: '#10b981', bg: 'rgba(16, 185, 129, 0.14)' },
  caution: { color: '#d97706', bg: 'rgba(245, 158, 11, 0.15)' },
  reject: { color: '#ef4444', bg: 'rgba(239, 68, 68, 0.14)' },
  insufficient: { color: 'var(--fg-muted)', bg: 'rgba(148, 163, 184, 0.14)' },
};

function fmt(v: number | null | undefined, digits = 4): string {
  return v != null && Number.isFinite(v) ? v.toFixed(digits) : '—';
}

function fmtPct(v: number | null | undefined, digits = 1): string {
  return v != null && Number.isFinite(v) ? `${(v * 100).toFixed(digits)}%` : '—';
}

function fmtSignedPct(v: number | null | undefined, digits = 1): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const p = v * 100;
  return `${p >= 0 ? '+' : ''}${p.toFixed(digits)}%`;
}

function classifyCategory(row: QuantTournamentRow): 'serendipity' | 'style_barra' | 'other' {
  if (row.category === 'style_barra' || row.factor_id.startsWith('style_')) return 'style_barra';
  if (
    row.category.includes('serendipity') ||
    row.category.includes('alpha') ||
    row.category.includes('chain') ||
    row.category.includes('etf') ||
    row.category.includes('news') ||
    row.category.includes('earnings') ||
    row.source_kind === 'in_house'
  ) {
    return 'serendipity';
  }
  return 'other';
}

function TournamentCorrHeatmap({
  title,
  option,
}: {
  title: string;
  option: EChartsCoreOption;
}) {
  const ref = useECharts(echarts, option, 'svg');
  return (
    <ProChartFrame
      title={title}
      exportFilename="quant_tournament_correlation"
      getEChartsInstance={() => {
        const el = ref.current;
        return el ? (echarts.getInstanceByDom(el) as unknown as import('echarts').ECharts | null) : null;
      }}
    >
      {({ isFullscreen }) => (
        <div
          ref={ref}
          style={{ height: isFullscreen ? Math.max(540, window.innerHeight - 150) : 380, width: '100%' }}
        />
      )}
    </ProChartFrame>
  );
}

export default function FactorTournamentPanel({
  factorCart,
  onAddToFactorCart,
  onBuildStrategyFromCart,
  onDrillDownDiagnostic,
}: FactorTournamentPanelProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const bgTasks = useBackgroundTasks();

  const [universeId, setUniverseId] = useState<'ALL_A' | 'HS300' | 'ZZ500' | 'ZZ1000'>('ALL_A');
  const [neutralize, setNeutralize] = useState(true);
  const [windowMode, setWindowMode] = useState<'5y' | 'all'>('5y');
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<QuantTournamentResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [catFilter, setCatFilter] = useState<CategoryFilter>('all');
  const [verdictFilter, setVerdictFilter] = useState<VerdictFilter>('all');
  const [sortKey, setSortKey] = useState<SortKey>('abs_rank_icir');
  const [sortAsc, setSortAsc] = useState(false);

  const handleRunTournament = useCallback(async () => {
    setRunning(true);
    setError(null);
    const taskId = bgTasks.registerTask({
      id: `quant_tournament:${Date.now()}`,
      kind: 'quant_job',
      title: `全因子一键赛马（${universeId}）`,
      stageText: '共享 PIT 面板批量评估全库因子与相关性矩阵…',
      targetView: 'quant',
    });
    try {
      const res = await runQuantFactorTournament({
        universe_id: universeId,
        neutralize,
        auto_peak_horizon: true,
        start_date: windowMode === '5y' ? '2022-01-01' : undefined,
      });
      setResult(res);
      bgTasks.completeTask(taskId, {
        stageText: `已完成 ${res.evaluated_count} 个因子赛马（${res.elapsed_seconds}s）`,
      });
      toast.success(`全库赛马完成：共评估 ${res.evaluated_count} 个因子（${res.elapsed_seconds}s）`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : '全因子一键赛马失败';
      setError(msg);
      bgTasks.failTask(taskId, msg);
      toast.error(msg);
    } finally {
      setRunning(false);
    }
  }, [universeId, neutralize, windowMode, bgTasks]);

  const handlePickRecommended = useCallback(() => {
    if (!result || result.recommended_low_corr_ids.length === 0) {
      toast.info('当前暂无可自动推荐的低相关优胜因子');
      return;
    }
    if (!onAddToFactorCart) return;
    let added = 0;
    for (const fid of result.recommended_low_corr_ids) {
      if (!factorCart.includes(fid)) {
        onAddToFactorCart(fid);
        added += 1;
      }
    }
    if (added > 0) {
      toast.success(`已选入 ${added} 个低相关优胜因子：${result.recommended_low_corr_ids.join('、')}`);
    } else {
      toast.info(`推荐的 ${result.recommended_low_corr_ids.length} 个低相关优胜因子均已在候选篮中`);
    }
  }, [result, onAddToFactorCart, factorCart]);

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortAsc((prev) => !prev);
    } else {
      setSortKey(key);
      setSortAsc(key === 'top_turnover_mean');
    }
  };

  const isShortSample = Boolean(
    result && (result.sample_adequacy === 'short_sample_prototype' || result.trading_days < 250),
  );

  const decoratedRows = useMemo(() => {
    if (!result) return [];
    return result.rows.map((row) => ({
      row,
      catGroup: classifyCategory(row),
      verdict: evaluateTournamentRowVerdict(row, isShortSample),
    }));
  }, [result, isShortSample]);

  const filteredSortedRows = useMemo(() => {
    const filtered = decoratedRows.filter((item) => {
      if (catFilter !== 'all' && item.catGroup !== catFilter) return false;
      if (verdictFilter !== 'all' && item.verdict.level !== verdictFilter) return false;
      return true;
    });
    const sorted = [...filtered].sort((a, b) => {
      const getVal = (r: QuantTournamentRow): number | null => {
        const raw = r[sortKey];
        if (raw == null || !Number.isFinite(raw)) return null;
        return sortKey === 'rank_ic_nw_t' ? Math.abs(raw) : raw;
      };
      const va = getVal(a.row);
      const vb = getVal(b.row);
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      return sortAsc ? va - vb : vb - va;
    });
    return sorted;
  }, [decoratedRows, catFilter, verdictFilter, sortKey, sortAsc]);

  // ECharts SVG Correlation Heatmap
  const heatmapOption = useMemo<EChartsCoreOption | null>(() => {
    if (!result || result.correlation.factors.length < 2) return null;
    const fids = result.correlation.factors;
    const mat = result.correlation.matrix;
    const data: Array<[number, number, number]> = [];
    for (let i = 0; i < fids.length; i += 1) {
      for (let j = 0; j < fids.length; j += 1) {
        const v = mat[i]?.[j];
        data.push([j, i, v != null && Number.isFinite(v) ? Number(v.toFixed(2)) : 0]);
      }
    }
    const rowMap = new Map(result.rows.map((r) => [r.factor_id, r]));
    const shortLabels = fids.map((f) => {
      const r = rowMap.get(f);
      const d = getFactorDisplay(f, r?.name, r?.category);
      return d.shortName.length > 10 ? `${d.shortName.slice(0, 9)}…` : d.shortName;
    });
    return {
      tooltip: {
        position: 'top',
        backgroundColor: isDark ? 'rgba(15, 23, 42, 0.94)' : 'rgba(255, 255, 255, 0.96)',
        borderColor: isDark ? 'rgba(148, 163, 184, 0.25)' : '#cbd5e1',
        textStyle: { color: isDark ? '#f1f5f9' : '#0f172a', fontSize: 12 },
        formatter: (params: unknown) => {
          const p = params as { value?: [number, number, number] };
          if (!p.value) return '';
          const [c, r, val] = p.value;
          const warn = c !== r && Math.abs(val) >= 0.45 ? ' ⚠️ 高相关冗余' : '';
          const dr = getFactorDisplay(fids[r], rowMap.get(fids[r])?.name, rowMap.get(fids[r])?.category);
          const dc = getFactorDisplay(fids[c], rowMap.get(fids[c])?.name, rowMap.get(fids[c])?.category);
          return `${dr.fullLabel} × ${dc.fullLabel}<br/><span style="opacity:0.7;font-size:10px">${fids[r]} × ${fids[c]}</span><br/>Spearman 相关系数：<strong>${val.toFixed(2)}</strong>${warn}`;
        },
      },
      grid: { left: 130, right: 48, top: 20, bottom: 96 },
      xAxis: {
        type: 'category',
        data: shortLabels,
        axisLabel: { color: isDark ? '#94a3b8' : '#526575', fontSize: 10, rotate: 38 },
      },
      yAxis: {
        type: 'category',
        data: shortLabels,
        axisLabel: { color: isDark ? '#94a3b8' : '#526575', fontSize: 10 },
      },
      visualMap: {
        min: -1,
        max: 1,
        calculable: false,
        orient: 'vertical',
        right: 4,
        top: 'center',
        itemHeight: 140,
        textStyle: { color: isDark ? '#94a3b8' : '#526575', fontSize: 10 },
        inRange: {
          color: isDark
            ? ['#059669', '#0f172a', '#e11d48']
            : ['#10b981', '#f8fafc', '#e11d48'],
        },
      },
      series: [
        {
          type: 'heatmap',
          data,
          label: {
            show: fids.length <= 16,
            fontSize: 9.5,
            color: isDark ? '#e2e8f0' : '#0f172a',
            formatter: (params: unknown) => {
              const p = params as { value?: [number, number, number] };
              return p.value ? p.value[2].toFixed(2) : '';
            },
          },
        },
      ],
    };
  }, [result, isDark]);

  const highCorrPairs = useMemo(() => {
    if (!result) return [];
    return (result.correlation.pairs ?? [])
      .filter((p) => p.rank_corr != null && Math.abs(p.rank_corr) >= 0.45)
      .sort((a, b) => Math.abs(b.rank_corr ?? 0) - Math.abs(a.rank_corr ?? 0))
      .slice(0, 8);
  }, [result]);

  return (
    <div className="sp-bento-12" data-testid="quant-factor-tournament-panel">
      {/* Top Control & Recommendation Bar */}
      <div className="quant-card sp-col-12 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="quant-card-title">
            <Trophy size={15} />
            <span>全因子一键赛马总榜（共享 PIT 面板单次读盘 · 0 LLM · 0 写库）</span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              className="quant-select"
              style={{ width: 'auto', minWidth: 120 }}
              value={universeId}
              onChange={(e) => setUniverseId(e.target.value as 'ALL_A' | 'HS300' | 'ZZ500' | 'ZZ1000')}
              data-testid="quant-tournament-universe-select"
            >
              <option value="ALL_A">全 A 股</option>
              <option value="HS300">沪深 300</option>
              <option value="ZZ500">中证 500</option>
              <option value="ZZ1000">中证 1000</option>
            </select>

            <select
              className="quant-select"
              style={{ width: 'auto', minWidth: 128 }}
              value={windowMode}
              onChange={(e) => setWindowMode(e.target.value as '5y' | 'all')}
              data-testid="quant-tournament-window-select"
            >
              <option value="5y">近 5 年 (2022+)</option>
              <option value="all">全历史面板</option>
            </select>

            <label
              className="inline-flex items-center gap-1.5 text-xs px-2 py-1 rounded-md border"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-secondary)' }}
            >
              <input
                type="checkbox"
                checked={neutralize}
                onChange={(e) => setNeutralize(e.target.checked)}
              />
              <span>行业+市值双中性</span>
            </label>

            <button
              type="button"
              className="quant-btn quant-btn-primary"
              onClick={() => void handleRunTournament()}
              disabled={running}
              data-testid="quant-run-tournament-btn"
            >
              <Play size={13} />
              <span>{running ? '全库赛马计算中…' : '一键开跑全库赛马'}</span>
            </button>
          </div>
        </div>

        {error && (
          <div className="quant-badge quant-badge-err" style={{ padding: '6px 10px', borderRadius: 8 }}>
            {error}
          </div>
        )}

        {result && (
          <div
            className="rounded-lg border p-3 flex flex-wrap items-center justify-between gap-3"
            style={{
              borderColor: 'var(--border-subtle)',
              background: isDark ? 'rgba(15, 118, 110, 0.12)' : 'rgba(15, 118, 110, 0.06)',
            }}
            data-testid="quant-tournament-recommendation-bar"
          >
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
                <Sparkles size={13} style={{ color: 'var(--accent)' }} />
                <span>低相关优胜组合推荐（两两 |corr| &lt; 0.45）</span>
                <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  {result.evaluated_count} 因子 · {result.trading_days} 有效日 · {result.elapsed_seconds}s
                </span>
              </div>
              <p className="text-xs" style={{ color: 'var(--fg-secondary)' }}>
                {result.recommendation_rationale}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="quant-btn quant-btn-primary"
                onClick={handlePickRecommended}
                disabled={result.recommended_low_corr_ids.length === 0}
                data-testid="quant-tournament-pick-winners-btn"
              >
                <Sparkles size={13} />
                <span>一键选中低相关优胜 {result.recommended_low_corr_ids.length} 因子入篮</span>
              </button>
              {onBuildStrategyFromCart && factorCart.length > 0 && (
                <button
                  type="button"
                  className="quant-btn"
                  onClick={() => onBuildStrategyFromCart()}
                  data-testid="quant-tournament-to-strategy-btn"
                >
                  <span>带入 Tab 3 建策略 ({factorCart.length})</span>
                  <ArrowRight size={13} />
                </button>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Leaderboard Table */}
      {result ? (
        <>
          <div className="quant-card sp-col-12 space-y-3" data-testid="quant-tournament-table-card">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {(
                  [
                    ['all', '全部类别'],
                    ['serendipity', 'Serendipity 独门'],
                    ['style_barra', 'Lite-Barra 风格'],
                    ['other', '其他'],
                  ] as const
                ).map(([k, lbl]) => (
                  <button
                    key={k}
                    type="button"
                    className={`quant-btn ${catFilter === k ? 'quant-btn-primary' : ''}`}
                    style={{ padding: '4px 10px', fontSize: 12 }}
                    onClick={() => setCatFilter(k)}
                    data-testid={`quant-tourn-cat-${k}`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {(
                  [
                    ['all', '全部结论'],
                    ['usable', '🟢 建议可用'],
                    ['caution', '🟡 谨慎观察'],
                    ['reject', '🔴 暂不建议'],
                  ] as const
                ).map(([k, lbl]) => (
                  <button
                    key={k}
                    type="button"
                    className={`quant-btn ${verdictFilter === k ? 'quant-btn-primary' : ''}`}
                    style={{ padding: '4px 10px', fontSize: 12 }}
                    onClick={() => setVerdictFilter(k)}
                    data-testid={`quant-tourn-verdict-${k}`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
            </div>

            <div className="quant-table-wrap">
              <table className="quant-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>因子 ID / 名称</th>
                    <th>最佳周期</th>
                    <th>
                      <button
                        type="button"
                        className="inline-flex items-center gap-1 font-semibold"
                        onClick={() => handleSort('abs_rank_ic_mean')}
                      >
                        <span>RankIC</span>
                        <ArrowUpDown size={11} />
                      </button>
                    </th>
                    <th>
                      <button
                        type="button"
                        className="inline-flex items-center gap-1 font-semibold"
                        onClick={() => handleSort('abs_rank_icir')}
                      >
                        <span>RankICIR</span>
                        <ArrowUpDown size={11} />
                      </button>
                    </th>
                    <th>
                      <button
                        type="button"
                        className="inline-flex items-center gap-1 font-semibold"
                        onClick={() => handleSort('rank_ic_nw_t')}
                      >
                        <span>NW-t</span>
                        <ArrowUpDown size={11} />
                      </button>
                    </th>
                    <th>
                      <button
                        type="button"
                        className="inline-flex items-center gap-1 font-semibold"
                        onClick={() => handleSort('monotonicity_score')}
                      >
                        <span>单调性</span>
                        <ArrowUpDown size={11} />
                      </button>
                    </th>
                    <th>
                      <button
                        type="button"
                        className="inline-flex items-center gap-1 font-semibold"
                        onClick={() => handleSort('top_turnover_mean')}
                      >
                        <span>日均换手</span>
                        <ArrowUpDown size={11} />
                      </button>
                    </th>
                    <th>
                      <button
                        type="button"
                        className="inline-flex items-center gap-1 font-semibold"
                        onClick={() => handleSort('cost_20bps_ls_annualized_return')}
                      >
                        <span>20bps 费后多空</span>
                        <ArrowUpDown size={11} />
                      </button>
                    </th>
                    <th>体检结论</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredSortedRows.map(({ row, verdict }, idx) => {
                    const inCart = factorCart.includes(row.factor_id);
                    const isRec = result.recommended_low_corr_ids.includes(row.factor_id);
                    const st = VERDICT_BADGE_STYLE[verdict.level];
                    return (
                      <tr
                        key={row.factor_id}
                        data-testid={`quant-tourn-row-${row.factor_id}`}
                        style={
                          isRec
                            ? { background: isDark ? 'rgba(16, 185, 129, 0.08)' : 'rgba(16, 185, 129, 0.06)' }
                            : undefined
                        }
                      >
                        <td className="font-mono">{idx + 1}</td>
                        <td>
                          {(() => {
                            const disp = getFactorDisplay(row.factor_id, row.name, row.category);
                            return (
                              <div className="flex flex-col gap-0.5">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <span
                                    style={{
                                      display: 'inline-flex',
                                      alignItems: 'center',
                                      padding: '1px 5px',
                                      borderRadius: 999,
                                      fontSize: 10,
                                      fontWeight: 700,
                                      background: disp.badgeStyle.bg,
                                      color: disp.badgeStyle.fg,
                                      border: `1px solid ${disp.badgeStyle.border}`,
                                    }}
                                  >
                                    {disp.dimension}
                                  </span>
                                  <span className="font-semibold text-xs">{disp.shortName}</span>
                                  {isRec && (
                                    <span className="quant-badge quant-badge-ok" style={{ fontSize: 10 }}>
                                      优胜推荐
                                    </span>
                                  )}
                                  {row.is_traditional_baseline && (
                                    <span className="quant-badge quant-badge-neutral" style={{ fontSize: 10 }}>
                                      经典基准
                                    </span>
                                  )}
                                </div>
                                <span className="font-mono text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>
                                  {row.factor_id}
                                </span>
                              </div>
                            );
                          })()}
                        </td>
                        <td className="font-mono">
                          T+{row.best_horizon} ({row.suggested_direction > 0 ? '+1' : '-1'})
                        </td>
                        <td className="font-mono">{fmt(row.rank_ic_mean, 4)}</td>
                        <td className="font-mono font-semibold">{fmt(row.rank_icir, 3)}</td>
                        <td className="font-mono">{fmt(row.rank_ic_nw_t, 2)}</td>
                        <td className="font-mono">
                          {fmt(row.monotonicity_score, 2)}
                          {row.is_strictly_monotonic ? ' ★' : ''}
                        </td>
                        <td className="font-mono">{fmtPct(row.top_turnover_mean, 1)}</td>
                        <td className="font-mono">{fmtSignedPct(row.cost_20bps_ls_annualized_return, 1)}</td>
                        <td>
                          <span
                            title={verdict.reason}
                            className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold"
                            style={{ color: st.color, background: st.bg }}
                          >
                            {verdict.badgeText}
                          </span>
                        </td>
                        <td>
                          <div className="flex items-center gap-1.5">
                            {onAddToFactorCart && (
                              <button
                                type="button"
                                className="quant-btn"
                                style={{ padding: '3px 8px', fontSize: 11 }}
                                onClick={() => onAddToFactorCart(row.factor_id)}
                                data-testid={`quant-tourn-cart-${row.factor_id}`}
                              >
                                {inCart ? <Check size={11} /> : <Plus size={11} />}
                                <span>{inCart ? '已入篮' : '入篮'}</span>
                              </button>
                            )}
                            <button
                              type="button"
                              className="quant-btn"
                              style={{ padding: '3px 8px', fontSize: 11 }}
                              onClick={() => onDrillDownDiagnostic(row.factor_id)}
                              data-testid={`quant-tourn-drill-${row.factor_id}`}
                            >
                              <span>全维度</span>
                              <ArrowRight size={11} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                  {filteredSortedRows.length === 0 && (
                    <tr>
                      <td colSpan={11} className="text-center py-6 text-xs" style={{ color: 'var(--fg-muted)' }}>
                        当前筛选条件下无匹配因子
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Correlation Matrix Heatmap (SVG) */}
          {heatmapOption && (
            <div className="quant-card sp-col-12" data-testid="quant-tournament-corr-heatmap">
              <TournamentCorrHeatmap
                title={`全库因子横截面 Spearman 相关性矩阵（${result.correlation.sample_days} 抽样日 · SVG）`}
                option={heatmapOption}
              />
              {highCorrPairs.length > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  <strong>高相关冗余对（|corr| ≥ 0.45）：</strong>
                  {highCorrPairs.map((p) => (
                    <span
                      key={`${p.factor_a}-${p.factor_b}`}
                      className="quant-badge quant-badge-warn font-mono"
                    >
                      {p.factor_a} ↔ {p.factor_b}: {(p.rank_corr ?? 0).toFixed(2)}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      ) : (
        <div className="quant-card sp-col-12">
          <div className="quant-empty">
            {running
              ? '正在共享读取 PIT 面板并批量评估全部已注册因子（含 6 周期自动寻峰与相关性矩阵）…'
              : '点击右上角「一键开跑全库赛马」，一次横向 PK 当前全部已注册因子并自动筛选低相关优胜组合。'}
          </div>
        </div>
      )}
    </div>
  );
}
