import { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts/core';
import { TreemapChart } from 'echarts/charts';
import { TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { useTheme } from '../../features/theme/ThemeProvider';
import { FluidTabs } from '../ui';

echarts.use([TreemapChart, TooltipComponent, CanvasRenderer]);

export interface EastmoneyBoardRow {
  system: string;
  board_code: string;
  name: string | null;
  classification: string | null;
  trade_date: string;
  publication_id: number;
  close: number | null;
  volume?: number | null;
  amount?: number | null;
  pct_change: number | null;
  directory_pct_change: number | null;
  recent_5d_closes?: number[];
  observed_member_count: number;
  matched_member_count: number | null;
  unmatched_member_count: number | null;
  mainflow_observed_count?: number | null;
  mainflow_net_amount_sum?: number | null;
  expected_member_count: number | null;
  member_status: string;
  member_ranking_ready: boolean;
}

interface SectorTreemapPanelProps {
  rows: EastmoneyBoardRow[];
  selectedBoardCode: string;
  onSelectBoard: (row: EastmoneyBoardRow) => void;
}

type SizeMetric = 'amount' | 'members';

function pctToFillColor(pct: number | null, isLight: boolean): string {
  if (pct == null || !Number.isFinite(pct)) {
    return isLight ? '#94a3b8' : '#334155';
  }
  if (pct >= 4.0) return isLight ? '#b91c1c' : '#be123c';
  if (pct >= 2.0) return isLight ? '#dc2626' : '#e11d48';
  if (pct >= 0.5) return isLight ? '#ef4444' : '#f43f5e';
  if (pct > -0.5) return isLight ? '#64748b' : '#3b4a62';
  if (pct > -2.0) return isLight ? '#16a34a' : '#059669';
  return isLight ? '#15803d' : '#047857';
}

function formatAmountYuan(amount: number | null | undefined): string {
  if (amount == null || !Number.isFinite(amount) || amount <= 0) return '—';
  if (amount >= 1e8) return `${(amount / 1e8).toFixed(2)} 亿`;
  if (amount >= 1e4) return `${(amount / 1e4).toFixed(1)} 万`;
  return amount.toFixed(0);
}

export default function SectorTreemapPanel({
  rows,
  selectedBoardCode,
  onSelectBoard,
}: SectorTreemapPanelProps) {
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const [sizeMetric, setSizeMetric] = useState<SizeMetric>('amount');
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const onSelectRef = useRef(onSelectBoard);
  onSelectRef.current = onSelectBoard;

  const topRows = useMemo(() => {
    const scored = [...rows].map((row) => {
      const amt = row.amount != null && Number.isFinite(row.amount) && row.amount > 0 ? row.amount : 0;
      const mem = row.observed_member_count || 0;
      const weight = sizeMetric === 'amount' ? (amt > 0 ? amt : mem * 1e7) : Math.max(1, mem);
      return { row, weight };
    });
    scored.sort((a, b) => b.weight - a.weight);
    return scored.slice(0, 48);
  }, [rows, sizeMetric]);

  const rowMap = useMemo(() => {
    const map = new Map<string, EastmoneyBoardRow>();
    for (const item of topRows) map.set(item.row.board_code, item.row);
    return map;
  }, [topRows]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return undefined;
    const chart = echarts.init(el, undefined, { renderer: 'canvas', useDirtyRect: true });
    chartRef.current = chart;

    chart.on('click', (params) => {
      const payload = params?.data;
      if (!payload || typeof payload !== 'object' || !('boardCode' in payload)) return;
      const code = String((payload as { boardCode?: unknown }).boardCode ?? '');
      if (!code) return;
      const found = rowMap.get(code);
      if (found) onSelectRef.current(found);
    });

    let rafId = 0;
    const resize = () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      rafId = window.requestAnimationFrame(() => {
        if (!chart.isDisposed()) chart.resize();
      });
    };
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(resize);
    observer?.observe(el);
    window.addEventListener('resize', resize, { passive: true });
    resize();

    return () => {
      observer?.disconnect();
      window.removeEventListener('resize', resize);
      if (rafId) window.cancelAnimationFrame(rafId);
      chart.dispose();
      chartRef.current = null;
    };
  }, [rowMap]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || chart.isDisposed()) return;

    const data = topRows.map(({ row, weight }) => {
      const pct = row.pct_change;
      const isSelected = row.board_code === selectedBoardCode;
      const pctStr = pct == null ? '—' : `${pct > 0 ? '+' : ''}${pct.toFixed(2)}%`;
      return {
        name: row.name || row.board_code,
        value: Math.max(1, weight),
        boardCode: row.board_code,
        pct,
        amount: row.amount ?? null,
        observedMembers: row.observed_member_count,
        mainflow: row.mainflow_net_amount_sum ?? null,
        itemStyle: {
          color: pctToFillColor(pct, isLight),
          borderColor: isSelected ? '#fbbf24' : isLight ? '#ffffff' : '#070b12',
          borderWidth: isSelected ? 3 : 1.5,
          borderRadius: 6,
        },
        label: {
          show: true,
          formatter: `{name|${row.name || row.board_code}}\n{pct|${pctStr}}`,
          rich: {
            name: {
              color: '#ffffff',
              fontSize: 12,
              fontWeight: 700,
              lineHeight: 16,
            },
            pct: {
              color: 'rgba(255,255,255,0.92)',
              fontSize: 11,
              fontWeight: 800,
              fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
              lineHeight: 15,
            },
          },
        },
      };
    });

    chart.setOption(
      {
        animationDurationUpdate: 360,
        tooltip: {
          trigger: 'item',
          backgroundColor: isLight ? 'rgba(255,255,255,0.96)' : 'rgba(15,23,36,0.96)',
          borderColor: isLight ? 'rgba(15,23,42,0.14)' : 'rgba(148,163,184,0.22)',
          textStyle: {
            color: isLight ? '#0f172a' : '#f1f5f9',
            fontSize: 12,
          },
          formatter: (params: {
            data?: {
              name?: string;
              boardCode?: string;
              pct?: number | null;
              amount?: number | null;
              observedMembers?: number;
              mainflow?: number | null;
            };
          }) => {
            const d = params.data;
            if (!d) return '';
            const pctStr = d.pct == null ? '缺失' : `${d.pct > 0 ? '+' : ''}${d.pct.toFixed(2)}%`;
            const pctColor = d.pct == null ? '#94a3b8' : d.pct >= 0 ? '#fb7185' : '#34d399';
            const flowStr =
              d.mainflow != null && Number.isFinite(d.mainflow)
                ? `${d.mainflow >= 0 ? '+' : ''}${(d.mainflow / 1e8).toFixed(2)} 亿`
                : '点选板块加载成员资金';
            return [
              `<div style="font-weight:700;margin-bottom:4px;">${d.name} <span style="opacity:.7;font-family:monospace;">${d.boardCode}</span></div>`,
              `<div>行情涨跌幅：<b style="color:${pctColor};">${pctStr}</b></div>`,
              `<div>板块成交额：<b>${formatAmountYuan(d.amount)}</b></div>`,
              `<div>已观测成员：<b>${d.observedMembers ?? 0}</b>（ADR-02 仅已观测统计）</div>`,
              `<div>主力净流入：<b>${flowStr}</b></div>`,
              `<div style="margin-top:4px;opacity:.72;font-size:11px;">点击热力块即时联动右侧成员明细</div>`,
            ].join('');
          },
        },
        series: [
          {
            type: 'treemap',
            roam: false,
            nodeClick: false,
            breadcrumb: { show: false },
            left: 2,
            right: 2,
            top: 2,
            bottom: 2,
            gapWidth: 2,
            upperLabel: { show: false },
            levels: [
              {
                itemStyle: {
                  gapWidth: 2,
                },
              },
            ],
            data,
          },
        ],
      },
      { notMerge: true },
    );
  }, [topRows, selectedBoardCode, isLight]);

  return (
    <div className="space-y-2.5" aria-label="东财板块面积热力图">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs" style={{ color: 'var(--fg-muted)' }}>
          <strong style={{ color: 'var(--fg-primary)' }}>东财板块面积热力图</strong>（展示活跃 Top {topRows.length} / 筛选集 {rows.length}）· 点击热力块联动右侧成分股
        </div>
        <FluidTabs<SizeMetric>
          options={[
            { id: 'amount', label: '面积 = 成交额' },
            { id: 'members', label: '面积 = 观测成员数' },
          ]}
          value={sizeMetric}
          onChange={setSizeMetric}
          ariaLabel="热力图面积口径"
          layoutId="sector-treemap-metric"
        />
      </div>

      <div
        className="rounded-xl overflow-hidden border"
        style={{
          borderColor: 'var(--border-subtle)',
          background: 'var(--surface-2)',
          height: 310,
        }}
      >
        <div ref={containerRef} className="w-full h-full" />
      </div>
    </div>
  );
}
