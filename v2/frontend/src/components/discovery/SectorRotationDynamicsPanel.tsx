import { useEffect, useMemo, useRef, useState } from 'react';
import { ProChartFrame } from '../charts/pro';
import {
  Activity,
  CalendarRange,
  Compass,
  ExternalLink,
  Pause,
  Play,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import {
  fetchQdcSectorRotationDynamics,
  type QdcRotationDynamicsBoard,
  type QdcRotationDynamicsSelectBy,
  type QdcRrgQuadrant,
  type QdcSectorRotationDynamicsData,
} from '../../api/market';
import { useTheme } from '../../features/theme/ThemeProvider';
import { FluidTabs } from '../ui';

export interface SectorRotationDynamicsPanelProps {
  tradeDate: string;
  initialSectorType?: 'industry' | 'all' | 'concept';
  onSelectBoardForDetail?: (boardCode: string) => void;
}

type DynamicsSubMode = 'rrg' | 'calendar' | 'speed';
type CalendarViewMode = 'bump' | 'grid';

const SERIES_PALETTE = [
  '#ef4444',
  '#f97316',
  '#eab308',
  '#10b981',
  '#06b6d4',
  '#3b82f6',
  '#8b5cf6',
  '#ec4899',
  '#14b8a6',
  '#f43f5e',
  '#d97706',
  '#22c55e',
  '#0ea5e9',
  '#a855f7',
  '#6366f1',
  '#64748b',
  '#84cc16',
  '#e11d48',
  '#0284c7',
  '#7c3aed',
];

function boardColor(index: number): string {
  return SERIES_PALETTE[index % SERIES_PALETTE.length];
}

function fmtPct(val: number | null | undefined, digits = 2): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return `${val > 0 ? '+' : ''}${val.toFixed(digits)}%`;
}

function fmtAmount(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '—';
  const abs = Math.abs(val);
  if (abs >= 1e8) return `${(val / 1e8).toFixed(1)}亿`;
  if (abs >= 1e4) return `${(val / 1e4).toFixed(0)}万`;
  return val.toFixed(0);
}

function quadMeta(quad: QdcRrgQuadrant): { label: string; color: string } {
  switch (quad) {
    case 'leading':
      return { label: '领涨 Leading', color: '#ef4444' };
    case 'weakening':
      return { label: '转弱 Weakening', color: '#f59e0b' };
    case 'lagging':
      return { label: '落后 Lagging', color: '#3b82f6' };
    case 'improving':
      return { label: '改善 Improving', color: '#10b981' };
    default:
      return { label: '待样本', color: '#64748b' };
  }
}

function heatCellBg(ret: number | null, isDark: boolean): string {
  if (ret == null || !Number.isFinite(ret)) return 'transparent';
  const strength = Math.min(1, Math.abs(ret) / 4.2);
  const alpha = (isDark ? 0.14 : 0.10) + strength * (isDark ? 0.34 : 0.28);
  return ret >= 0
    ? `rgba(239, 68, 68, ${alpha.toFixed(2)})`
    : `rgba(16, 185, 129, ${alpha.toFixed(2)})`;
}

export default function SectorRotationDynamicsPanel({
  tradeDate,
  initialSectorType = 'industry',
  onSelectBoardForDetail,
}: SectorRotationDynamicsPanelProps) {
  const { theme, reducedMotion } = useTheme();
  const isDark = theme === 'dark';

  const [subMode, setSubMode] = useState<DynamicsSubMode>('rrg');
  const [sectorType, setSectorType] = useState<'industry' | 'all' | 'concept'>(initialSectorType);
  const [windowDays, setWindowDays] = useState<number>(15);
  const [topN, setTopN] = useState<number>(15);
  const [selectBy, setSelectBy] = useState<QdcRotationDynamicsSelectBy>('amount');
  const [excludeMetaBoards, setExcludeMetaBoards] = useState<boolean>(true);

  const [data, setData] = useState<QdcSectorRotationDynamicsData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // RRG interactive states
  const [dayCursor, setDayCursor] = useState<number>(0);
  const [tailLen, setTailLen] = useState<number>(6);
  const [playing, setPlaying] = useState<boolean>(false);
  const [focusedCode, setFocusedCode] = useState<string | null>(null);
  const [hoveredCode, setHoveredCode] = useState<string | null>(null);
  const [hiddenCodes, setHiddenCodes] = useState<Set<string>>(() => new Set());
  const rrgSvgRef = useRef<SVGSVGElement | null>(null);

  const exportRrgSvg = () => {
    const svgEl = rrgSvgRef.current;
    if (!svgEl) return;
    const svgStr = new XMLSerializer().serializeToString(svgEl);
    const blob = new Blob([svgStr], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `sector_rrg_${sectorType}.svg`;
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const exportRrgPng = () => {
    const svgEl = rrgSvgRef.current;
    if (!svgEl) return;
    const svgStr = new XMLSerializer().serializeToString(svgEl);
    const blob = new Blob([svgStr], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.onload = () => {
      const c = document.createElement('canvas');
      c.width = 1480;
      c.height = 920;
      const ctx = c.getContext('2d');
      if (ctx) {
        ctx.fillStyle = isDark ? '#0b1220' : '#ffffff';
        ctx.fillRect(0, 0, c.width, c.height);
        ctx.drawImage(img, 0, 0, c.width, c.height);
        const a = document.createElement('a');
        a.href = c.toDataURL('image/png');
        a.download = `sector_rrg_${sectorType}.png`;
        a.click();
      }
      URL.revokeObjectURL(url);
    };
    img.src = url;
  };

  // Calendar interactive states
  const [calMode, setCalMode] = useState<CalendarViewMode>('bump');
  const [calHighlightCode, setCalHighlightCode] = useState<string>('');

  const loadData = () => {
    setLoading(true);
    setError(null);
    fetchQdcSectorRotationDynamics({
      tradeDate: tradeDate || undefined,
      sectorType,
      windowDays,
      topN,
      selectBy,
      excludeMetaBoards,
    })
      .then((res) => {
        if (!res.ok || !res.data) {
          throw new Error(res.error || '读取 QDC 动态板块轮动轨迹失败');
        }
        setData(res.data);
        setDayCursor(Math.max(0, res.data.days.length - 1));
        setPlaying(false);
        setHiddenCodes(new Set());
        if (res.data.boards.length > 0) {
          setFocusedCode((prev) =>
            prev && res.data!.boards.some((b) => b.board_code === prev)
              ? prev
              : res.data!.boards[0].board_code,
          );
          setCalHighlightCode((prev) =>
            prev && res.data!.boards.some((b) => b.board_code === prev)
              ? prev
              : res.data!.boards[0].board_code,
          );
        } else {
          setFocusedCode(null);
          setCalHighlightCode('');
        }
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : '读取动态轮动数据失败');
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tradeDate, sectorType, windowDays, topN, selectBy, excludeMetaBoards]);

  // RRG playback timer
  useEffect(() => {
    if (!playing || !data || data.days.length < 2) return undefined;
    const maxIdx = data.days.length - 1;
    const timer = window.setInterval(() => {
      setDayCursor((prev) => {
        if (prev >= maxIdx) {
          setPlaying(false);
          return maxIdx;
        }
        return prev + 1;
      });
    }, reducedMotion ? 900 : 480);
    return () => window.clearInterval(timer);
  }, [playing, data, reducedMotion]);

  const boards = useMemo(() => data?.boards ?? [], [data]);
  const days = useMemo(() => data?.days ?? [], [data]);
  const colorByCode = useMemo(() => {
    const map = new Map<string, string>();
    boards.forEach((b, idx) => map.set(b.board_code, boardColor(idx)));
    return map;
  }, [boards]);

  // Tight adaptive RRG axis range centered symmetrically around (100, 100)
  const rrgBounds = useMemo(() => {
    let maxDx = 1.2;
    let maxDy = 1.2;
    for (const b of boards) {
      if (hiddenCodes.has(b.board_code)) continue;
      for (const p of b.points) {
        if (p.rs_ratio != null) maxDx = Math.max(maxDx, Math.abs(p.rs_ratio - 100) * 1.18);
        if (p.rs_momentum != null) maxDy = Math.max(maxDy, Math.abs(p.rs_momentum - 100) * 1.18);
      }
    }
    const snapHalf = (v: number) => Math.ceil(v * 2) / 2;
    const dx = Math.min(14, Math.max(1.5, snapHalf(maxDx)));
    const dy = Math.min(14, Math.max(1.0, snapHalf(maxDy)));
    return { xMin: 100 - dx, xMax: 100 + dx, yMin: 100 - dy, yMax: 100 + dy };
  }, [boards, hiddenCodes]);

  // Precompute daily rankings for Calendar Bump View
  const dailyRankings = useMemo(() => {
    return days.map((_, dIdx) => {
      const list: Array<{ board: QdcRotationDynamicsBoard; ret: number | null }> = boards.map((board) => ({
        board,
        ret: board.points[dIdx]?.ret_1d ?? null,
      }));
      list.sort((a, b) => {
        if (a.ret == null && b.ret == null) return a.board.board_code.localeCompare(b.board.board_code);
        if (a.ret == null) return 1;
        if (b.ret == null) return -1;
        return b.ret - a.ret || a.board.board_code.localeCompare(b.board.board_code);
      });
      return list;
    });
  }, [boards, days]);

  const activeRrgBoard = useMemo(() => {
    const code = hoveredCode || focusedCode;
    if (!code) return null;
    return boards.find((b) => b.board_code === code) ?? null;
  }, [boards, hoveredCode, focusedCode]);

  const fgPrimary = isDark ? '#e2e8f0' : '#0f172a';
  const fgMuted = isDark ? '#94a3b8' : '#64748b';
  const gridStroke = isDark ? 'rgba(148,163,184,0.16)' : 'rgba(15,23,42,0.10)';
  const chartBg = isDark ? 'rgba(15, 23, 36, 0.72)' : '#fafcfd';

  return (
    <div className="space-y-3" data-testid="sector-rotation-dynamics-panel">
      {/* Top Unified Controls: Scope Switch (Industry / All / Concept) + Window + TopN + SubMode */}
      <div
        className="rounded-xl border p-3 flex flex-wrap items-center justify-between gap-2.5"
        style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div
            className="inline-flex rounded-lg border overflow-hidden"
            style={{ borderColor: 'var(--border-subtle)' }}
            role="group"
            aria-label="板块范围切换"
          >
            {(
              [
                { id: 'industry', label: '东财行业板块' },
                { id: 'all', label: '全部板块 (行业+概念)' },
                { id: 'concept', label: '仅概念板块' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setSectorType(opt.id)}
                className="px-2.5 py-1.5 text-xs font-semibold cursor-pointer transition-colors"
                style={{
                  background: sectorType === opt.id ? 'var(--accent)' : 'var(--surface-1)',
                  color: sectorType === opt.id ? '#fff' : 'var(--fg-secondary)',
                }}
                data-testid={`dynamics-scope-${opt.id}`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <label className="inline-flex items-center gap-1.5" style={{ color: 'var(--fg-muted)' }}>
            <span>窗口</span>
            <select
              aria-label="动态轮动观察窗口天数"
              value={windowDays}
              onChange={(e) => setWindowDays(Number(e.target.value))}
              className="px-2 py-1 rounded-md border text-xs font-semibold"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
            >
              <option value={10}>近 10 交易日</option>
              <option value={15}>近 15 交易日</option>
              <option value={20}>近 20 交易日</option>
            </select>
          </label>

          <label className="inline-flex items-center gap-1.5" style={{ color: 'var(--fg-muted)' }}>
            <span>展示池</span>
            <select
              aria-label="动态轮动展示板块数量"
              value={topN}
              onChange={(e) => setTopN(Number(e.target.value))}
              className="px-2 py-1 rounded-md border text-xs font-semibold"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
            >
              <option value={12}>Top 12</option>
              <option value={15}>Top 15</option>
              <option value={20}>Top 20</option>
            </select>
          </label>

          <label className="inline-flex items-center gap-1.5" style={{ color: 'var(--fg-muted)' }}>
            <span>入选口径</span>
            <select
              aria-label="展示板块入选口径"
              value={selectBy}
              onChange={(e) => setSelectBy(e.target.value as QdcRotationDynamicsSelectBy)}
              className="px-2 py-1 rounded-md border text-xs font-semibold"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
            >
              <option value="amount">5日成交额活跃</option>
              <option value="ret_5d">5日累计涨幅</option>
              <option value="ret_1d">当日领涨</option>
            </select>
          </label>

          {sectorType !== 'industry' && (
            <label
              className="inline-flex items-center gap-1.5 px-2 py-1 rounded-md border cursor-pointer select-none"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-secondary)',
              }}
              title="剔除融资融券、沪深股通、MSCI、大盘股、基金重仓、地域板块等宽基/属性类伪概念，避免挤在原点"
            >
              <input
                type="checkbox"
                checked={excludeMetaBoards}
                onChange={(e) => setExcludeMetaBoards(e.target.checked)}
              />
              <span>过滤宽基/属性伪概念</span>
            </label>
          )}

          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="quiet-button compact inline-flex items-center gap-1"
            title="重新计算只读轮动轨迹"
          >
            <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
            <span>刷新</span>
          </button>
        </div>

        <FluidTabs<DynamicsSubMode>
          size="sm"
          layoutId="sector-rotation-dynamics-mode"
          ariaLabel="动态轮动形态切换"
          value={subMode}
          onChange={setSubMode}
          options={[
            { id: 'rrg', label: 'A · RRG 相对旋转图', icon: <Compass size={13} /> },
            { id: 'calendar', label: 'B · 日历排名热力矩阵', icon: <CalendarRange size={13} /> },
            { id: 'speed', label: 'C · 轮动速度 × 拥挤度', icon: <Activity size={13} /> },
          ]}
        />
      </div>

      {/* ADR-02 & Scope Strip */}
      <div
        className="rounded-lg px-3 py-1.5 text-[11px] flex flex-wrap items-center justify-between gap-2"
        style={{ background: 'var(--surface-2)', border: '1px solid var(--border-subtle)', color: 'var(--fg-muted)' }}
      >
        <div className="flex flex-wrap items-center gap-3 font-mono tabular">
          <span>基准 <strong style={{ color: 'var(--fg-primary)' }}>{data?.benchmark_code ?? '000300.XSHG'}</strong></span>
          <span>样本池 <strong style={{ color: 'var(--fg-primary)' }}>{data?.total_boards ?? 0}</strong> 个板块（轮动速度/拥挤度按全池统计）</span>
          <span>区间 <strong style={{ color: 'var(--fg-primary)' }}>{days.length ? `${days[0]} → ${days[days.length - 1]}` : '—'}</strong></span>
        </div>
        <span className="inline-flex items-center gap-1" style={{ color: 'var(--gold)' }}>
          <ShieldAlert size={12} />
          纯只读 qdc_market.sqlite · 0 LLM · 缺失留空不补零
        </span>
      </div>

      {error && (
        <div className="error-banner">
          <ShieldAlert size={15} />
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="p-10 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
          正在只读计算 QDC 板块多日轮动轨迹（RRG / 日历排名 / 轮动速度与拥挤度）…
        </div>
      ) : !data || days.length === 0 ? (
        <div className="p-8 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
          当前交易日暂无可用的东财板块多日历史数据。
        </div>
      ) : (
        <>
          {/* ============================================================== */}
          {/* MODE A: RRG Relative Rotation Graph                            */}
          {/* ============================================================== */}
          {subMode === 'rrg' && (
            <div className="space-y-3" data-testid="dynamics-view-rrg">
              {/* RRG Playback & Tail Controls */}
              <div className="flex flex-wrap items-center justify-between gap-2.5 text-xs">
                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    className="primary-button compact inline-flex items-center gap-1.5"
                    onClick={() => {
                      if (!playing && dayCursor >= days.length - 1) {
                        setDayCursor(Math.min(Math.max(1, tailLen - 1), days.length - 1));
                      }
                      setPlaying((p) => !p);
                    }}
                    data-testid="rrg-play-toggle"
                  >
                    {playing ? <Pause size={12} /> : <Play size={12} />}
                    <span>{playing ? '暂停回放' : '播放轮动动画'}</span>
                  </button>

                  <label className="inline-flex items-center gap-2" style={{ color: 'var(--fg-muted)' }}>
                    <span>观察日</span>
                    <input
                      type="range"
                      min={Math.min(2, Math.max(0, days.length - 1))}
                      max={Math.max(0, days.length - 1)}
                      value={Math.min(dayCursor, Math.max(0, days.length - 1))}
                      onChange={(e) => {
                        setPlaying(false);
                        setDayCursor(Number(e.target.value));
                      }}
                      className="w-28 accent-[var(--accent)]"
                    />
                    <strong className="font-mono tabular" style={{ color: 'var(--fg-primary)' }}>
                      {days[Math.min(dayCursor, days.length - 1)]}
                    </strong>
                  </label>

                  <label className="inline-flex items-center gap-2" style={{ color: 'var(--fg-muted)' }}>
                    <span>尾迹</span>
                    <input
                      type="range"
                      min={3}
                      max={Math.min(12, Math.max(3, days.length))}
                      value={tailLen}
                      onChange={(e) => setTailLen(Number(e.target.value))}
                      className="w-20 accent-[var(--accent)]"
                    />
                    <strong className="font-mono tabular" style={{ color: 'var(--fg-primary)' }}>
                      {tailLen} 日
                    </strong>
                  </label>
                </div>

                <span style={{ color: 'var(--fg-muted)' }}>
                  顺时针轮动：<strong style={{ color: 'var(--fg-primary)' }}>改善 → 领涨 → 转弱 → 落后</strong>
                </span>
              </div>

              {/* RRG Bento 8:4 */}
              <div className="sp-bento-12 items-start">
                <div className="sp-col-8 min-w-0 overflow-x-auto">
                  {(() => {
                    const W = 740;
                    const H = 460;
                    const padL = 54;
                    const padR = 24;
                    const padT = 26;
                    const padB = 40;
                    const plotW = W - padL - padR;
                    const plotH = H - padT - padB;
                    const { xMin, xMax, yMin, yMax } = rrgBounds;
                    const toX = (v: number) => padL + ((v - xMin) / (xMax - xMin)) * plotW;
                    const toY = (v: number) => padT + (1 - (v - yMin) / (yMax - yMin)) * plotH;
                    const cx = toX(100);
                    const cy = toY(100);
                    const xTicks = [xMin, (xMin + 100) / 2, 100, (xMax + 100) / 2, xMax];
                    const yTicks = [yMin, (yMin + 100) / 2, 100, (yMax + 100) / 2, yMax];
                    const effCursor = Math.min(dayCursor, days.length - 1);

                    // Draw non-focused first, focused on top
                    const ordered = [...boards].sort((a, b) =>
                      a.board_code === focusedCode ? 1 : b.board_code === focusedCode ? -1 : 0,
                    );

                    return (
                      <ProChartFrame
                        title={`RRG 相对旋转轨迹 (${days[effCursor] || ''})`}
                        exportFilename={`sector_rrg_${sectorType}`}
                        onExportSvg={exportRrgSvg}
                        onExportPng={exportRrgPng}
                        testId="rrg-pro-frame"
                      >
                        <svg
                          ref={rrgSvgRef}
                          viewBox={`0 0 ${W} ${H}`}
                          className="w-full min-w-[540px] h-auto block"
                          style={{ background: chartBg }}
                          role="img"
                          aria-label="东财板块 RRG 相对旋转图"
                          data-testid="rrg-svg-chart"
                        >
                        {/* 4 Quadrant Tints */}
                        <rect x={cx} y={padT} width={padL + plotW - cx} height={cy - padT} fill="rgba(239,68,68,0.065)" />
                        <rect x={cx} y={cy} width={padL + plotW - cx} height={padT + plotH - cy} fill="rgba(245,158,11,0.065)" />
                        <rect x={padL} y={cy} width={cx - padL} height={padT + plotH - cy} fill="rgba(59,130,246,0.065)" />
                        <rect x={padL} y={padT} width={cx - padL} height={cy - padT} fill="rgba(16,185,129,0.065)" />

                        {/* Grid & Axis Ticks */}
                        {xTicks.map((v, i) => (
                          <g key={`xt-${i}`}>
                            <line
                              x1={toX(v)}
                              y1={padT}
                              x2={toX(v)}
                              y2={padT + plotH}
                              stroke={Math.abs(v - 100) < 1e-6 ? fgMuted : gridStroke}
                              strokeWidth={Math.abs(v - 100) < 1e-6 ? 1.4 : 0.8}
                              strokeDasharray={Math.abs(v - 100) < 1e-6 ? '4 3' : undefined}
                            />
                            <text x={toX(v)} y={H - 17} textAnchor="middle" fontSize="11" fill={fgMuted}>
                              {v.toFixed(1)}
                            </text>
                          </g>
                        ))}
                        {yTicks.map((v, i) => (
                          <g key={`yt-${i}`}>
                            <line
                              x1={padL}
                              y1={toY(v)}
                              x2={padL + plotW}
                              y2={toY(v)}
                              stroke={Math.abs(v - 100) < 1e-6 ? fgMuted : gridStroke}
                              strokeWidth={Math.abs(v - 100) < 1e-6 ? 1.4 : 0.8}
                              strokeDasharray={Math.abs(v - 100) < 1e-6 ? '4 3' : undefined}
                            />
                            <text x={padL - 8} y={toY(v) + 4} textAnchor="end" fontSize="11" fill={fgMuted}>
                              {v.toFixed(1)}
                            </text>
                          </g>
                        ))}

                        {/* Quadrant Titles */}
                        <text x={padL + plotW - 10} y={padT + 18} textAnchor="end" fontSize="12" fontWeight="800" fill="#ef4444">
                          领涨 Leading ↗
                        </text>
                        <text x={padL + plotW - 10} y={padT + plotH - 8} textAnchor="end" fontSize="12" fontWeight="800" fill="#f59e0b">
                          转弱 Weakening ↘
                        </text>
                        <text x={padL + 10} y={padT + plotH - 8} textAnchor="start" fontSize="12" fontWeight="800" fill="#3b82f6">
                          ↙ 落后 Lagging
                        </text>
                        <text x={padL + 10} y={padT + 18} textAnchor="start" fontSize="12" fontWeight="800" fill="#10b981">
                          ↖ 改善 Improving
                        </text>

                        {/* Axis Labels */}
                        <text x={padL + plotW / 2} y={H - 3} textAnchor="middle" fontSize="11" fontWeight="700" fill={fgMuted}>
                          RS-Ratio（相对强弱 · &gt;100 跑赢沪深300）
                        </text>
                        <text
                          x={14}
                          y={padT + plotH / 2}
                          textAnchor="middle"
                          fontSize="11"
                          fontWeight="700"
                          fill={fgMuted}
                          transform={`rotate(-90 14 ${padT + plotH / 2})`}
                        >
                          RS-Momentum（相对动量加速度）
                        </text>

                        {/* Board Trails */}
                        {ordered.map((board) => {
                          if (hiddenCodes.has(board.board_code)) return null;
                          const start = Math.max(0, effCursor - tailLen + 1);
                          const seg = board.points
                            .slice(start, effCursor + 1)
                            .filter((p) => p.rs_ratio != null && p.rs_momentum != null);
                          if (seg.length === 0) return null;

                          const color = colorByCode.get(board.board_code) || '#38bdf8';
                          const isFocus = focusedCode === board.board_code;
                          const dim = Boolean(focusedCode) && !isFocus;
                          const pathD = seg
                            .map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${toX(p.rs_ratio!).toFixed(1)} ${toY(p.rs_momentum!).toFixed(1)}`)
                            .join(' ');
                          const head = seg[seg.length - 1];
                          const hx = toX(head.rs_ratio!);
                          const hy = toY(head.rs_momentum!);
                          const flipLabel = hx > padL + plotW - 92;

                          return (
                            <g
                              key={board.board_code}
                              opacity={dim ? 0.20 : 1}
                              style={{ cursor: 'pointer' }}
                              onClick={() =>
                                setFocusedCode((prev) => (prev === board.board_code ? null : board.board_code))
                              }
                              onMouseEnter={() => setHoveredCode(board.board_code)}
                              onMouseLeave={() => setHoveredCode(null)}
                            >
                              <title>
                                {`${board.name} (${board.board_code})\n${head.trade_day} · RS-Ratio ${head.rs_ratio?.toFixed(2)} · RS-Mom ${head.rs_momentum?.toFixed(2)} · 1D ${fmtPct(head.ret_1d)}`}
                              </title>
                              {seg.length >= 2 && (
                                <path
                                  d={pathD}
                                  fill="none"
                                  stroke={color}
                                  strokeWidth={isFocus ? 3.0 : 1.9}
                                  strokeLinecap="round"
                                  strokeLinejoin="round"
                                />
                              )}
                              {seg.slice(0, -1).map((p, idx) => (
                                <circle
                                  key={p.trade_day}
                                  cx={toX(p.rs_ratio!)}
                                  cy={toY(p.rs_momentum!)}
                                  r={2 + (idx / Math.max(1, seg.length - 1)) * 2.0}
                                  fill={color}
                                  opacity={0.62}
                                />
                              ))}
                              <circle
                                cx={hx}
                                cy={hy}
                                r={isFocus ? 7 : 5}
                                fill={color}
                                stroke={fgPrimary}
                                strokeWidth={isFocus ? 1.8 : 1.1}
                              />
                              <text
                                x={flipLabel ? hx - 9 : hx + 9}
                                y={hy + 4}
                                textAnchor={flipLabel ? 'end' : 'start'}
                                fontSize="11.5"
                                fontWeight={isFocus ? '800' : '600'}
                                fill={fgPrimary}
                              >
                                {board.name.length > 6 ? `${board.name.slice(0, 6)}…` : board.name}
                              </text>
                            </g>
                          );
                        })}
                        </svg>
                      </ProChartFrame>
                    );
                  })()}
                </div>

                {/* Right 4 cols: Active Board Inspector + Checklist */}
                <div className="sp-col-4 space-y-2.5 min-w-0">
                  <div
                    className="rounded-xl border p-3 space-y-2 text-xs"
                    style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
                  >
                    {activeRrgBoard ? (() => {
                      const effIdx = Math.min(dayCursor, activeRrgBoard.points.length - 1);
                      const pt = activeRrgBoard.points[effIdx];
                      const q = quadMeta(activeRrgBoard.latest_quadrant);
                      const color = colorByCode.get(activeRrgBoard.board_code) || 'var(--accent)';
                      return (
                        <>
                          <div className="flex items-center justify-between gap-2">
                            <strong className="text-sm flex items-center gap-1.5 truncate" style={{ color: 'var(--fg-primary)' }}>
                              <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: color }} />
                              <span className="truncate">{activeRrgBoard.name}</span>
                            </strong>
                            <span
                              className="px-2 py-0.5 rounded-md font-bold text-[11px] shrink-0"
                              style={{ background: `${q.color}22`, color: q.color }}
                            >
                              {q.label}
                            </span>
                          </div>
                          <div className="grid grid-cols-2 gap-1.5 font-mono tabular text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                            <div>RS-Ratio <strong style={{ color: 'var(--fg-primary)' }}>{pt?.rs_ratio?.toFixed(2) ?? '—'}</strong></div>
                            <div>RS-Mom <strong style={{ color: 'var(--fg-primary)' }}>{pt?.rs_momentum?.toFixed(2) ?? '—'}</strong></div>
                            <div>当日涨跌 <strong style={{ color: (pt?.ret_1d ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>{fmtPct(pt?.ret_1d)}</strong></div>
                            <div>5日累计 <strong style={{ color: (activeRrgBoard.ret_5d ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>{fmtPct(activeRrgBoard.ret_5d)}</strong></div>
                            <div>区间累计 <strong style={{ color: (activeRrgBoard.ret_window ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>{fmtPct(activeRrgBoard.ret_window)}</strong></div>
                            <div>最新成交 <strong style={{ color: 'var(--fg-primary)' }}>{fmtAmount(activeRrgBoard.latest_amount)}</strong></div>
                          </div>
                          {onSelectBoardForDetail && (
                            <button
                              type="button"
                              onClick={() => onSelectBoardForDetail(activeRrgBoard.board_code)}
                              className="quiet-button compact w-full justify-center inline-flex items-center gap-1.5 mt-1"
                            >
                              <ExternalLink size={12} />
                              <span>查看该板块成分股与面积热力</span>
                            </button>
                          )}
                        </>
                      );
                    })() : (
                      <div style={{ color: 'var(--fg-muted)' }}>点击或悬停左侧任意板块轨迹，查看 RS 强弱明细。</div>
                    )}
                  </div>

                  <div
                    className="rounded-xl border p-3 space-y-2 text-xs"
                    style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
                  >
                    <div className="flex items-center justify-between">
                      <strong style={{ color: 'var(--fg-primary)' }}>板块轨迹开关（{boards.length - hiddenCodes.size}/{boards.length}）</strong>
                      <button
                        type="button"
                        onClick={() => {
                          setHiddenCodes(new Set());
                          setFocusedCode(null);
                        }}
                        className="text-[11px] hover:underline cursor-pointer bg-transparent border-0"
                        style={{ color: 'var(--accent)' }}
                      >
                        全部显示
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-1.5 max-h-[260px] overflow-y-auto pr-0.5">
                      {boards.map((board) => {
                        const visible = !hiddenCodes.has(board.board_code);
                        const isFocus = focusedCode === board.board_code;
                        const color = colorByCode.get(board.board_code) || '#38bdf8';
                        return (
                          <div
                            key={board.board_code}
                            onClick={() => setFocusedCode((prev) => (prev === board.board_code ? null : board.board_code))}
                            className="flex items-center gap-1.5 px-2 py-1 rounded-md border cursor-pointer transition-colors"
                            style={{
                              borderColor: isFocus ? 'var(--accent)' : 'var(--border-subtle)',
                              background: isFocus ? 'var(--accent-soft)' : 'var(--surface-2)',
                              opacity: visible ? 1 : 0.45,
                            }}
                          >
                            <input
                              type="checkbox"
                              checked={visible}
                              aria-label={`显示或隐藏 ${board.name}`}
                              onClick={(e) => e.stopPropagation()}
                              onChange={() =>
                                setHiddenCodes((prev) => {
                                  const next = new Set(prev);
                                  if (next.has(board.board_code)) next.delete(board.board_code);
                                  else next.add(board.board_code);
                                  return next;
                                })
                              }
                            />
                            <span className="w-2 h-2 rounded-full shrink-0" style={{ background: color }} />
                            <span className="truncate text-[11px] font-semibold" style={{ color: 'var(--fg-primary)' }}>
                              {board.name}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* ============================================================== */}
          {/* MODE B: Calendar N-Day Rank & Heatmap Matrix                   */}
          {/* ============================================================== */}
          {subMode === 'calendar' && (
            <div className="space-y-3" data-testid="dynamics-view-calendar">
              <div className="flex flex-wrap items-center justify-between gap-2.5 text-xs">
                <div
                  className="inline-flex rounded-lg border overflow-hidden"
                  style={{ borderColor: 'var(--border-subtle)' }}
                >
                  <button
                    type="button"
                    onClick={() => setCalMode('bump')}
                    className="px-3 py-1.5 font-semibold cursor-pointer"
                    style={{
                      background: calMode === 'bump' ? 'var(--accent)' : 'var(--surface-2)',
                      color: calMode === 'bump' ? '#fff' : 'var(--fg-secondary)',
                    }}
                    data-testid="calendar-mode-bump"
                  >
                    日历排位图（每日 Top 1→{boards.length} 窜动轨迹）
                  </button>
                  <button
                    type="button"
                    onClick={() => setCalMode('grid')}
                    className="px-3 py-1.5 font-semibold cursor-pointer"
                    style={{
                      background: calMode === 'grid' ? 'var(--accent)' : 'var(--surface-2)',
                      color: calMode === 'grid' ? '#fff' : 'var(--fg-secondary)',
                    }}
                    data-testid="calendar-mode-grid"
                  >
                    固定行热力墙（板块 × {days.length} 日涨跌色块）
                  </button>
                </div>

                <label className="inline-flex items-center gap-1.5" style={{ color: 'var(--fg-muted)' }}>
                  <span>高亮追踪</span>
                  <select
                    aria-label="日历矩阵高亮板块"
                    value={calHighlightCode}
                    onChange={(e) => setCalHighlightCode(e.target.value)}
                    className="px-2 py-1 rounded-md border text-xs font-semibold"
                    style={{
                      background: 'var(--surface-1)',
                      borderColor: 'var(--border-subtle)',
                      color: 'var(--fg-primary)',
                    }}
                  >
                    <option value="">不限（全景查看）</option>
                    {boards.map((b) => (
                      <option key={b.board_code} value={b.board_code}>
                        {b.name}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {calMode === 'bump' ? (
                <div
                  className="rounded-xl border p-2.5 overflow-x-auto"
                  style={{ background: chartBg, borderColor: 'var(--border-subtle)' }}
                >
                  {(() => {
                    const colW = 74;
                    const rowH = 30;
                    const leftW = 42;
                    const topH = 26;
                    const totalW = leftW + days.length * colW + 10;
                    const totalH = topH + boards.length * rowH + 8;
                    const hiColor = calHighlightCode ? colorByCode.get(calHighlightCode) || '#f97316' : null;
                    const hiPolyline = calHighlightCode
                      ? dailyRankings
                          .map((list, di) => {
                            const rIdx = list.findIndex((x) => x.board.board_code === calHighlightCode);
                            if (rIdx < 0) return null;
                            return `${leftW + di * colW + colW / 2},${topH + rIdx * rowH + rowH / 2}`;
                          })
                          .filter((s): s is string => s !== null)
                          .join(' ')
                      : '';

                    return (
                      <svg
                        viewBox={`0 0 ${totalW} ${totalH}`}
                        className="w-full h-auto block"
                        style={{ minWidth: Math.max(760, totalW * 0.88) }}
                        role="img"
                        aria-label="板块日历排位图"
                        data-testid="calendar-bump-svg"
                      >
                        {days.map((d, di) => (
                          <text
                            key={d}
                            x={leftW + di * colW + colW / 2}
                            y={17}
                            textAnchor="middle"
                            fontSize="11"
                            fontWeight="700"
                            fill={fgMuted}
                          >
                            {d.slice(5)}
                          </text>
                        ))}
                        {boards.map((_, ri) => (
                          <text
                            key={`rk-${ri}`}
                            x={leftW - 7}
                            y={topH + ri * rowH + rowH / 2 + 4}
                            textAnchor="end"
                            fontSize="11"
                            fontWeight="700"
                            fill={fgMuted}
                          >
                            #{ri + 1}
                          </text>
                        ))}

                        {hiPolyline && hiColor && (
                          <polyline
                            points={hiPolyline}
                            fill="none"
                            stroke={hiColor}
                            strokeWidth={3}
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            opacity={0.9}
                          />
                        )}

                        {dailyRankings.map((list, di) =>
                          list.map(({ board, ret }, ri) => {
                            const x = leftW + di * colW + 3;
                            const y = topH + ri * rowH + 2.5;
                            const w = colW - 6;
                            const h = rowH - 5;
                            const isHi = calHighlightCode === board.board_code;
                            const dim = Boolean(calHighlightCode) && !isHi;
                            const fill = isHi ? hiColor || '#f97316' : heatCellBg(ret, isDark);
                            const label = board.name.length > 4 ? board.name.slice(0, 4) : board.name;
                            return (
                              <g
                                key={`${di}-${board.board_code}`}
                                opacity={dim ? 0.34 : 1}
                                style={{ cursor: 'pointer' }}
                                onClick={() =>
                                  setCalHighlightCode((prev) =>
                                    prev === board.board_code ? '' : board.board_code,
                                  )
                                }
                                onDoubleClick={() => onSelectBoardForDetail?.(board.board_code)}
                              >
                                <title>
                                  {`${days[di]} 第${ri + 1}名 · ${board.name} (${fmtPct(ret)})\n单击高亮轨迹，双击查看成分股`}
                                </title>
                                <rect
                                  x={x}
                                  y={y}
                                  width={w}
                                  height={h}
                                  rx={5}
                                  fill={fill}
                                  stroke={isHi ? fgPrimary : gridStroke}
                                  strokeWidth={isHi ? 1.5 : 0.8}
                                />
                                <text
                                  x={x + w / 2}
                                  y={y + h / 2 + 3.5}
                                  textAnchor="middle"
                                  fontSize="11"
                                  fontWeight={isHi ? '800' : '600'}
                                  fill={isHi ? '#ffffff' : fgPrimary}
                                >
                                  {label}
                                </text>
                              </g>
                            );
                          }),
                        )}
                      </svg>
                    );
                  })()}
                </div>
              ) : (
                <div
                  className="rounded-xl border overflow-x-auto"
                  style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
                >
                  <table className="w-full min-w-[820px] border-collapse text-xs tabular" data-testid="calendar-grid-table">
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--fg-muted)' }}>
                        <th className="text-left py-2 px-2.5 sticky left-0" style={{ background: 'var(--surface-2-solid)' }}>
                          板块
                        </th>
                        {days.map((d) => (
                          <th key={d} className="text-center py-2 px-1 font-mono text-[11px]">
                            {d.slice(5)}
                          </th>
                        ))}
                        <th className="text-right py-2 px-2">5D累计</th>
                        <th className="text-right py-2 px-2">{days.length}D累计</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...boards]
                        .sort((a, b) => (b.ret_window ?? -999) - (a.ret_window ?? -999))
                        .map((board) => {
                          const isHi = calHighlightCode === board.board_code;
                          const color = colorByCode.get(board.board_code) || 'var(--accent)';
                          return (
                            <tr
                              key={board.board_code}
                              onClick={() =>
                                setCalHighlightCode((prev) =>
                                  prev === board.board_code ? '' : board.board_code,
                                )
                              }
                              style={{
                                borderBottom: '1px solid var(--border-subtle)',
                                outline: isHi ? '2px solid var(--accent)' : undefined,
                                outlineOffset: -2,
                              }}
                              className="cursor-pointer"
                            >
                              <td
                                className="py-1.5 px-2.5 font-bold whitespace-nowrap sticky left-0"
                                style={{ background: 'var(--surface-1)' }}
                              >
                                <div className="flex items-center gap-1.5">
                                  <span className="w-2 h-2 rounded-full shrink-0" style={{ background: color }} />
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      onSelectBoardForDetail?.(board.board_code);
                                    }}
                                    className="hover:underline bg-transparent border-0 p-0 cursor-pointer font-bold"
                                    style={{ color: 'var(--fg-primary)' }}
                                  >
                                    {board.name}
                                  </button>
                                </div>
                              </td>
                              {board.points.map((pt) => (
                                <td
                                  key={pt.trade_day}
                                  className="text-center py-1.5 px-1 font-mono font-semibold text-[11px]"
                                  style={{
                                    background: heatCellBg(pt.ret_1d, isDark),
                                    color:
                                      pt.ret_1d == null
                                        ? 'var(--fg-muted)'
                                        : pt.ret_1d >= 0
                                          ? 'var(--up)'
                                          : 'var(--down)',
                                  }}
                                >
                                  {pt.ret_1d != null ? `${pt.ret_1d > 0 ? '+' : ''}${pt.ret_1d.toFixed(1)}` : '—'}
                                </td>
                              ))}
                              <td
                                className="text-right py-1.5 px-2 font-mono font-bold"
                                style={{ color: (board.ret_5d ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                              >
                                {fmtPct(board.ret_5d, 1)}
                              </td>
                              <td
                                className="text-right py-1.5 px-2 font-mono font-extrabold"
                                style={{ color: (board.ret_window ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                              >
                                {fmtPct(board.ret_window, 1)}
                              </td>
                            </tr>
                          );
                        })}
                    </tbody>
                  </table>
                </div>
              )}

              {/* 3 Calendar Summary Cards */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs tabular">
                <div className="surface-2-card rounded-xl p-3">
                  <div style={{ color: 'var(--fg-muted)' }}>近 {days.length} 日 Top 3 上榜最多</div>
                  <div className="text-sm font-extrabold mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                    {data.calendar_summary.top3_king
                      ? `${data.calendar_summary.top3_king.name}（${data.calendar_summary.top3_king.top3_days}/${data.calendar_summary.top3_king.total_days} 天）`
                      : '—'}
                  </div>
                </div>
                <div className="surface-2-card rounded-xl p-3">
                  <div style={{ color: 'var(--fg-muted)' }}>后半程排名蹿升最快</div>
                  <div className="text-sm font-extrabold mt-0.5" style={{ color: 'var(--up)' }}>
                    {data.calendar_summary.fastest_riser
                      ? `${data.calendar_summary.fastest_riser.name}（均排 +${data.calendar_summary.fastest_riser.rank_gain.toFixed(1)} 位）`
                      : '—'}
                  </div>
                </div>
                <div className="surface-2-card rounded-xl p-3">
                  <div style={{ color: 'var(--fg-muted)' }}>后半程高位退潮最快</div>
                  <div className="text-sm font-extrabold mt-0.5" style={{ color: 'var(--down)' }}>
                    {data.calendar_summary.fastest_fader
                      ? `${data.calendar_summary.fastest_fader.name}（均排 ${data.calendar_summary.fastest_fader.rank_gain.toFixed(1)} 位）`
                      : '—'}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* ============================================================== */}
          {/* MODE C: Rotation Speed & Crowding Regime Curves                */}
          {/* ============================================================== */}
          {subMode === 'speed' && (
            <div className="space-y-3" data-testid="dynamics-view-speed">
              {/* Regime KPI Strip */}
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs tabular">
                <div className="surface-2-card rounded-xl p-3">
                  <div style={{ color: 'var(--fg-muted)' }}>最新轮动速度指数（0–100）</div>
                  <div
                    className="text-lg font-extrabold mt-0.5"
                    style={{
                      color:
                        (data.regime_summary.latest_speed ?? 50) >= 62
                          ? '#3b82f6'
                          : (data.regime_summary.latest_speed ?? 50) <= 35
                            ? 'var(--up)'
                            : '#f59e0b',
                    }}
                  >
                    {data.regime_summary.latest_speed != null ? `${data.regime_summary.latest_speed.toFixed(1)}` : '—'}
                  </div>
                  <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    {data.regime_summary.regime_label}
                  </div>
                </div>

                <div className="surface-2-card rounded-xl p-3">
                  <div style={{ color: 'var(--fg-muted)' }}>Top 5 板块成交拥挤度</div>
                  <div
                    className="text-lg font-extrabold mt-0.5"
                    style={{
                      color:
                        (data.regime_summary.latest_crowding_pct ?? 0) >= 28 ? 'var(--up)' : 'var(--fg-primary)',
                    }}
                  >
                    {data.regime_summary.latest_crowding_pct != null
                      ? `${data.regime_summary.latest_crowding_pct.toFixed(1)}%`
                      : '—'}
                  </div>
                  <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    {(data.regime_summary.latest_crowding_pct ?? 0) >= 28 ? '高于 28% 过热警戒线' : '全池成交集中度'}
                  </div>
                </div>

                <div className="surface-2-card rounded-xl p-3">
                  <div style={{ color: 'var(--fg-muted)' }}>昨日 Top 5 次日留存率</div>
                  <div className="text-lg font-extrabold mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                    {data.regime_summary.latest_retention_pct != null
                      ? `${data.regime_summary.latest_retention_pct.toFixed(0)}%`
                      : '—'}
                  </div>
                  <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    高留存=主线延续 / 低留存=一日游
                  </div>
                </div>

                <div className="surface-2-card rounded-xl p-3">
                  <div style={{ color: 'var(--fg-muted)' }}>节奏规则建议（0 LLM）</div>
                  <div className="text-[11.5px] font-semibold mt-1 leading-snug" style={{ color: 'var(--fg-primary)' }}>
                    {data.regime_summary.strategy_hint}
                  </div>
                </div>
              </div>

              {/* Dual-Axis SVG Chart */}
              <div className="overflow-x-auto">
                {(() => {
                  const series = data.speed_series;
                  const W = 900;
                  const H = 330;
                  const padL = 52;
                  const padR = 54;
                  const padT = 24;
                  const padB = 36;
                  const plotW = W - padL - padR;
                  const plotH = H - padT - padB;
                  const n = Math.max(1, series.length);
                  const toX = (i: number) => (n === 1 ? padL + plotW / 2 : padL + (i / (n - 1)) * plotW);
                  const toYSpeed = (v: number) => padT + (1 - v / 100) * plotH;

                  const crowdVals = series
                    .map((p) => p.top5_crowding_pct)
                    .filter((v): v is number => v != null && Number.isFinite(v));
                  const cMin = crowdVals.length ? Math.max(0, Math.floor(Math.min(...crowdVals, 12) - 4)) : 0;
                  const cMax = crowdVals.length ? Math.min(100, Math.ceil(Math.max(...crowdVals, 32) + 4)) : 40;
                  const cSpan = Math.max(10, cMax - cMin);
                  const toYCrowd = (v: number) => padT + (1 - (v - cMin) / cSpan) * plotH;

                  const speedColor = '#3b82f6';
                  const crowdColor = '#f59e0b';

                  const speedCoords = series
                    .map((p, i) => (p.rotation_speed != null ? { i, x: toX(i), y: toYSpeed(p.rotation_speed), p } : null))
                    .filter((x): x is NonNullable<typeof x> => x !== null);
                  const crowdCoords = series
                    .map((p, i) => (p.top5_crowding_pct != null ? { i, x: toX(i), y: toYCrowd(p.top5_crowding_pct), p } : null))
                    .filter((x): x is NonNullable<typeof x> => x !== null);

                  const speedPath = speedCoords
                    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
                    .join(' ');
                  const speedArea =
                    speedCoords.length >= 2
                      ? `${speedPath} L ${speedCoords[speedCoords.length - 1].x.toFixed(1)} ${(padT + plotH).toFixed(1)} L ${speedCoords[0].x.toFixed(1)} ${(padT + plotH).toFixed(1)} Z`
                      : '';
                  const crowdPath = crowdCoords
                    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
                    .join(' ');

                  const yFan = toYSpeed(62);
                  const yCrowdWarn = 28 >= cMin && 28 <= cMax ? toYCrowd(28) : null;

                  return (
                    <svg
                      viewBox={`0 0 ${W} ${H}`}
                      className="w-full min-w-[640px] h-auto block rounded-xl border"
                      style={{ background: chartBg, borderColor: 'var(--border-subtle)' }}
                      role="img"
                      aria-label="板块轮动速度与 Top5 拥挤度双曲线"
                      data-testid="speed-crowding-svg"
                    >
                      {/* Electric-fan zone (>62) */}
                      <rect x={padL} y={padT} width={plotW} height={yFan - padT} fill="rgba(59,130,246,0.07)" />
                      <line x1={padL} y1={yFan} x2={padL + plotW} y2={yFan} stroke={speedColor} strokeDasharray="4 4" opacity={0.65} />
                      <text x={padL + 8} y={yFan - 6} fontSize="11" fontWeight="700" fill={speedColor}>
                        电风扇高切区（&gt;62）
                      </text>

                      {/* Crowding 28% line */}
                      {yCrowdWarn != null && (
                        <g>
                          <line x1={padL} y1={yCrowdWarn} x2={padL + plotW} y2={yCrowdWarn} stroke="#ef4444" strokeDasharray="3 3" opacity={0.7} />
                          <text x={padL + plotW - 8} y={yCrowdWarn - 6} textAnchor="end" fontSize="11" fontWeight="700" fill="#ef4444">
                            拥挤警戒 28%
                          </text>
                        </g>
                      )}

                      {/* Grid & left/right ticks */}
                      {[0, 25, 50, 75, 100].map((v) => (
                        <g key={`sy-${v}`}>
                          <line x1={padL} y1={toYSpeed(v)} x2={padL + plotW} y2={toYSpeed(v)} stroke={gridStroke} />
                          <text x={padL - 8} y={toYSpeed(v) + 4} textAnchor="end" fontSize="11" fill={speedColor}>
                            {v}
                          </text>
                        </g>
                      ))}
                      {[0, 0.25, 0.5, 0.75, 1].map((r, idx) => {
                        const val = cMin + cSpan * r;
                        return (
                          <text key={`cy-${idx}`} x={padL + plotW + 8} y={toYCrowd(val) + 4} textAnchor="start" fontSize="11" fill={crowdColor}>
                            {val.toFixed(0)}%
                          </text>
                        );
                      })}

                      {/* X-axis dates */}
                      {series.map((pt, i) =>
                        i % 2 === 0 || i === series.length - 1 ? (
                          <text key={pt.trade_day} x={toX(i)} y={H - 12} textAnchor="middle" fontSize="11" fill={fgMuted}>
                            {pt.trade_day.slice(5)}
                          </text>
                        ) : null,
                      )}

                      {speedArea && <path d={speedArea} fill={speedColor} opacity={0.12} />}
                      {speedPath && <path d={speedPath} fill="none" stroke={speedColor} strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" />}
                      {crowdPath && <path d={crowdPath} fill="none" stroke={crowdColor} strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" />}

                      {speedCoords.map((pt) => (
                        <circle key={`sp-${pt.p.trade_day}`} cx={pt.x} cy={pt.y} r={3.8} fill={speedColor}>
                          <title>
                            {`${pt.p.trade_day} · 轮动速度 ${pt.p.rotation_speed} / 100 · 次日留存 ${pt.p.top5_retention_pct ?? '—'}% · 当日领涨 ${pt.p.top1_board_name ?? '—'} (${fmtPct(pt.p.top1_ret_1d)})`}
                          </title>
                        </circle>
                      ))}
                      {crowdCoords.map((pt) => (
                        <circle key={`cr-${pt.p.trade_day}`} cx={pt.x} cy={pt.y} r={3.8} fill={crowdColor}>
                          <title>
                            {`${pt.p.trade_day} · Top 5 拥挤度 ${pt.p.top5_crowding_pct?.toFixed(2)}%（样本 ${pt.p.valid_board_count} 板块）`}
                          </title>
                        </circle>
                      ))}
                    </svg>
                  );
                })()}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                <div className="flex flex-wrap items-center gap-4">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-3 h-0.5 inline-block" style={{ background: '#3b82f6' }} />
                    轮动速度（左轴 0–100，基于连续两日全池板块涨幅 Spearman 秩相关）
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-3 h-0.5 inline-block" style={{ background: '#f59e0b' }} />
                    Top 5 板块成交额拥挤度 %（右轴）
                  </span>
                </div>
                <span>鼠标悬停数据点可查看当日领涨第 1 板块</span>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
