/**
 * ProIntradayCanvas — Single-Day & Multi-Day Continuous Intraday Engine (SOP M2 · ECharts SVG).
 *
 * - ECharts 6.1 SVGRenderer (`renderer: 'svg'`) + ResizeObserver zero-width guard.
 * - Single-day: locked 09:30–11:30 / 13:00–15:00 standard 241-minute timeline (48 slots for 5m)
 *   with midday dashed divider and symmetric Left Price / Right Pct% dual axes.
 * - Multi-day (`days_count > 1`): seamlessly stitches trading days (zero overnight gaps) with
 *   vertical dashed day separators + `MM-DD` anchors, Left Real Price / Right `base_pre_close`
 *   Cumulative Pct% locked dual axes, horizontal `0%` dashed anchor, and `dataZoom` (inside + slider).
 * - Dual VWAP mode (`daily` reset vs `continuous` multi-day VWAP), MA/BOLL/None overlays,
 *   unlimited multi-symbol overlay comparison curves bound to right Pct% axis, and zero-occlusion
 *   dual-pct dynamic HUD.
 */
import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import type { ECharts, EChartsOption } from 'echarts';
import type {
  CockpitIntradayData,
  CockpitIntradayOverlayPoint,
  CockpitIntradayPoint,
} from '../../../api/workspace';
import {
  fmtAmountCompact,
  fmtPrice,
  fmtSignedFlow,
  fmtSignedPct,
} from './chartFormatters';
import { createProEChartsOption, getProChartPalette, PRO_MONO_FONT } from './chartTheme';
import { calcBoll, calcKdj, calcMacd, calcMaSet, calcRsi } from './indicators';

export type IntradayOverlayMode = 'avg' | 'ma' | 'boll' | 'none';
export type IntradaySubMode = 'volume' | 'intraday_flow' | 'macd' | 'kdj' | 'rsi';
export type IntradayVwapMode = 'daily' | 'continuous';

export const INTRADAY_OVERLAY_PALETTE: readonly string[] = [
  '#f59e0b', // amber
  '#a855f7', // purple
  '#10b981', // emerald
  '#ec4899', // pink
  '#f97316', // orange
  '#06b6d4', // cyan
  '#84cc16', // lime
  '#6366f1', // indigo
  '#eab308', // yellow
  '#14b8a6', // teal
];

export interface ProIntradayCanvasHandle {
  getEChartsInstance: () => ECharts | null;
  resetView: () => void;
}

export interface ProIntradayCanvasProps {
  data: CockpitIntradayData | null;
  precision: 2 | 3;
  isDark: boolean;
  height: number;
  overlayMode?: IntradayOverlayMode;
  vwapMode?: IntradayVwapMode;
  /** Legacy single sub-pane prop (backward compatible) */
  subMode?: IntradaySubMode;
  /** Multi-select sub-panes (unlimited, 0..5 simultaneous) */
  subModes?: IntradaySubMode[];
  onAutoFallbackSubMode?: (next: IntradaySubMode, reason: string) => void;
  onAutoRemoveFlowSubMode?: (nextModes: IntradaySubMode[], reason: string) => void;
}

function buildStandardSlots(freq: '1m' | '5m'): string[] {
  const step = freq === '5m' ? 5 : 1;
  const slots: string[] = [];
  const pushRange = (startMin: number, endMin: number) => {
    for (let m = startMin; m <= endMin; m += step) {
      const hh = String(Math.floor(m / 60)).padStart(2, '0');
      const mm = String(m % 60).padStart(2, '0');
      slots.push(`${hh}:${mm}`);
    }
  };
  if (freq === '5m') {
    pushRange(9 * 60 + 35, 11 * 60 + 30);
    pushRange(13 * 60 + 5, 15 * 60);
  } else {
    pushRange(9 * 60 + 30, 11 * 60 + 30); // 121 slots
    pushRange(13 * 60 + 1, 15 * 60); // 120 slots -> total 241
  }
  return slots;
}

function normalizeHhMm(raw: string): string {
  const s = String(raw ?? '').trim();
  if (/^\d{2}:\d{2}/.test(s)) return s.slice(0, 5);
  const idx = s.indexOf(' ');
  if (idx >= 0) return s.slice(idx + 1, idx + 6);
  const tIdx = s.indexOf('T');
  if (tIdx >= 0) return s.slice(tIdx + 1, tIdx + 6);
  return s.slice(-5);
}

interface AlignedOverlayLine {
  symbol: string;
  name: string;
  assetType: 'index' | 'etf' | 'stock';
  color: string;
  pctValues: Array<number | null>;
}

const INTRADAY_SUB_GRID_HEIGHT = 88;
const INTRADAY_SUB_GRID_GAP = 22;

const ProIntradayCanvas = forwardRef<ProIntradayCanvasHandle, ProIntradayCanvasProps>(
  function ProIntradayCanvas(
    {
      data,
      precision,
      isDark,
      height,
      overlayMode = 'avg',
      vwapMode = 'daily',
      subMode = 'volume',
      subModes,
      onAutoFallbackSubMode,
      onAutoRemoveFlowSubMode,
    },
    ref,
  ) {
    const pal = useMemo(() => getProChartPalette(isDark), [isDark]);
    const hostRef = useRef<HTMLDivElement | null>(null);
    const chartRef = useRef<ECharts | null>(null);
    const [hoverIdx, setHoverIdx] = useState<number>(-1);

    const requestedSubModes = useMemo<IntradaySubMode[]>(() => {
      if (subModes !== undefined) {
        return Array.from(new Set(subModes));
      }
      return subMode ? [subMode] : [];
    }, [subModes, subMode]);

    // Auto-remove intraday_flow when > 5 days guardrail triggers, preserving all other selected sub-panes
    const flowDisabledReason = data?.intraday_flow?.disabled_reason ?? null;
    const flowDisabledNote = data?.intraday_flow?.methodology_note ?? '';
    useEffect(() => {
      if (
        requestedSubModes.includes('intraday_flow') &&
        flowDisabledReason === 'flow_days_limit_exceeded'
      ) {
        const msg =
          flowDisabledNote ||
          '逐笔主动资金流仅支持 ≤5 个交易日，超过 5 日已自动移出主力流副图并保留其余副图。';
        if (subModes !== undefined) {
          const nextModes = requestedSubModes.filter((m) => m !== 'intraday_flow');
          onAutoRemoveFlowSubMode?.(nextModes, msg);
        } else {
          onAutoFallbackSubMode?.('volume', msg);
        }
      }
    }, [
      requestedSubModes,
      subModes,
      flowDisabledReason,
      flowDisabledNote,
      onAutoFallbackSubMode,
      onAutoRemoveFlowSubMode,
    ]);

    const effectiveSubModes = useMemo<IntradaySubMode[]>(() => {
      if (flowDisabledReason !== 'flow_days_limit_exceeded') return requestedSubModes;
      const filtered = requestedSubModes.filter((m) => m !== 'intraday_flow');
      if (subModes === undefined && filtered.length === 0) return ['volume'];
      return filtered;
    }, [requestedSubModes, subModes, flowDisabledReason]);

    useImperativeHandle(
      ref,
      () => ({
        getEChartsInstance: () => chartRef.current,
        resetView: () => {
          const inst = chartRef.current;
          if (inst && !inst.isDisposed()) {
            inst.dispatchAction({ type: 'dataZoom', start: 0, end: 100 });
          }
        },
      }),
      [],
    );

    const aligned = useMemo(() => {
      const effectiveFreq: '1m' | '5m' =
        (data?.effective_freq ?? data?.freq) === '5m' ? '5m' : '1m';
      const rawPoints = data?.points ?? [];
      const tradeDates =
        data?.trade_dates && data.trade_dates.length > 0
          ? data.trade_dates
          : data?.trade_date
            ? [data.trade_date]
            : [];
      const isMultiDay = (data?.days_count ?? tradeDates.length) > 1;
      const singleDaySlots = buildStandardSlots(effectiveFreq);

      const slots: string[] = [];
      const slotKeys: string[] = [];
      const slotDates: string[] = [];
      const dayStartIndices: Array<{ index: number; date: string; label: string }> = [];

      if (isMultiDay && tradeDates.length > 1) {
        for (let dIdx = 0; dIdx < tradeDates.length; dIdx++) {
          const td = tradeDates[dIdx];
          dayStartIndices.push({ index: slots.length, date: td, label: td.slice(5) });
          for (const hhmm of singleDaySlots) {
            slots.push(`${td.slice(5)} ${hhmm}`);
            slotKeys.push(`${td} ${hhmm}`);
            slotDates.push(td);
          }
        }
      } else {
        const singleDate = tradeDates[0] ?? data?.trade_date ?? '';
        for (const hhmm of singleDaySlots) {
          slots.push(hhmm);
          slotKeys.push(hhmm);
          slotDates.push(singleDate);
        }
      }

      const ptMap = new Map<string, CockpitIntradayPoint>();
      for (const p of rawPoints) {
        const hhmm = normalizeHhMm(p.time);
        const key = isMultiDay ? `${p.date ?? data?.trade_date ?? ''} ${hhmm}` : hhmm;
        ptMap.set(key, p);
      }

      const flowMap = new Map<
        string,
        { barMain: number | null; cumMain: number | null; cumBroadEtf: number | null }
      >();
      for (const fp of data?.intraday_flow?.points ?? []) {
        const hhmm = normalizeHhMm(fp.time);
        const key = isMultiDay ? `${fp.date ?? data?.trade_date ?? ''} ${hhmm}` : hhmm;
        flowMap.set(key, {
          barMain: fp.bar_main_net,
          cumMain: fp.cum_main_net,
          cumBroadEtf: fp.cum_broad_etf_net,
        });
      }

      const points: Array<CockpitIntradayPoint | null> = slotKeys.map((k) => ptMap.get(k) ?? null);
      const closes: Array<number | null> = points.map((p) => p?.close ?? null);
      const dailyAvgs: Array<number | null> = points.map((p) => p?.avg_price ?? null);
      const contAvgs: Array<number | null> = points.map(
        (p) => p?.cum_avg_price ?? p?.avg_price ?? null,
      );

      const cumAmounts: Array<number | null> = [];
      let runningAmt = 0;
      let lastValidIdx = -1;
      for (let i = 0; i < points.length; i++) {
        const p = points[i];
        if (p && p.close != null) {
          runningAmt += Math.max(0, Number(p.amount ?? 0));
          cumAmounts.push(runningAmt);
          lastValidIdx = i;
        } else {
          cumAmounts.push(null);
        }
      }

      const validCloses = closes.filter((v): v is number => v != null && Number.isFinite(v));
      const rawBase = data?.base_pre_close ?? data?.pre_close;
      const basePreClose =
        rawBase != null && Number.isFinite(rawBase) && rawBase > 0
          ? rawBase
          : validCloses[0] ?? 1;

      const primaryPcts: Array<number | null> = closes.map((c) =>
        c != null && basePreClose > 0 ? ((c - basePreClose) / basePreClose) * 100 : null,
      );

      // Align multi-symbol overlay curves onto the exact same slots
      const overlayLines: AlignedOverlayLine[] = (data?.overlay_series ?? []).map((ov, idx) => {
        const oMap = new Map<string, CockpitIntradayOverlayPoint>();
        for (const op of ov.points ?? []) {
          const hhmm = normalizeHhMm(op.time);
          const key = isMultiDay ? `${op.date} ${hhmm}` : hhmm;
          oMap.set(key, op);
        }
        return {
          symbol: ov.symbol,
          name: ov.name || ov.symbol,
          assetType: ov.asset_type,
          color: INTRADAY_OVERLAY_PALETTE[idx % INTRADAY_OVERLAY_PALETTE.length],
          pctValues: slotKeys.map((k) => {
            const hit = oMap.get(k);
            return hit && hit.pct_chg != null && Number.isFinite(hit.pct_chg) ? hit.pct_chg : null;
          }),
        };
      });

      // Compute linearly-locked Left Price / Right Pct% bounds covering primary + all overlays
      let minPct = 0;
      let maxPct = 0;
      for (const v of primaryPcts) {
        if (v != null && Number.isFinite(v)) {
          if (v < minPct) minPct = v;
          if (v > maxPct) maxPct = v;
        }
      }
      for (const ov of overlayLines) {
        for (const v of ov.pctValues) {
          if (v != null && Number.isFinite(v)) {
            if (v < minPct) minPct = v;
            if (v > maxPct) maxPct = v;
          }
        }
      }

      let pctMinBound: number;
      let pctMaxBound: number;
      if (!isMultiDay) {
        const symMax = Math.max(0.6, Math.abs(minPct), Math.abs(maxPct)) * 1.08;
        pctMinBound = -symMax;
        pctMaxBound = symMax;
      } else {
        const span = Math.max(1.2, maxPct - minPct);
        const pad = span * 0.1;
        pctMinBound = minPct - pad;
        pctMaxBound = maxPct + pad;
      }

      const yMin = basePreClose * (1 + pctMinBound / 100);
      const yMax = basePreClose * (1 + pctMaxBound / 100);

      // Dense indicator arrays on valid prefix
      const denseCloses = validCloses;
      const denseHighs = points
        .filter((p): p is CockpitIntradayPoint => p != null && p.close != null)
        .map((p) => p.high ?? p.close ?? basePreClose);
      const denseLows = points
        .filter((p): p is CockpitIntradayPoint => p != null && p.close != null)
        .map((p) => p.low ?? p.close ?? basePreClose);

      const maSet = calcMaSet(denseCloses, [5, 10, 20]);
      const boll = calcBoll(denseCloses, 20, 2);
      const macd = calcMacd(denseCloses, 12, 26, 9);
      const kdj = calcKdj(denseHighs, denseLows, denseCloses, 9, 3, 3);
      const rsi = calcRsi(denseCloses, [6, 12, 24]);

      const remap = (denseArr: Array<number | null>): Array<number | null> => {
        const out: Array<number | null> = new Array(slots.length).fill(null);
        let k = 0;
        for (let i = 0; i < points.length; i++) {
          if (points[i]?.close != null) {
            out[i] = denseArr[k] ?? null;
            k += 1;
          }
        }
        return out;
      };

      const dayStartSet = new Set<number>(dayStartIndices.map((d) => d.index));

      return {
        isMultiDay,
        effectiveFreq,
        slots,
        slotKeys,
        slotDates,
        dayStartIndices,
        dayStartSet,
        points,
        closes,
        primaryPcts,
        dailyAvgs,
        contAvgs,
        overlayLines,
        cumAmounts,
        flowMap,
        basePreClose,
        yMin,
        yMax,
        pctMinBound,
        pctMaxBound,
        lastValidIdx,
        ma5: remap(maSet[5] ?? []),
        ma10: remap(maSet[10] ?? []),
        ma20: remap(maSet[20] ?? []),
        bollMid: remap(boll.mid),
        bollUp: remap(boll.up),
        bollDn: remap(boll.dn),
        macdDif: remap(macd.dif),
        macdDea: remap(macd.dea),
        macdHist: remap(macd.hist),
        kdjK: remap(kdj.k),
        kdjD: remap(kdj.d),
        kdjJ: remap(kdj.j),
        rsi6: remap(rsi[6] ?? []),
        rsi12: remap(rsi[12] ?? []),
        rsi24: remap(rsi[24] ?? []),
      };
    }, [data]);

    // Reset hover when dataset size changes
    useEffect(() => {
      setHoverIdx(-1);
    }, [data?.symbol, data?.start_date, data?.end_date, data?.days_count]);

    const activeIdx =
      hoverIdx >= 0 && hoverIdx < aligned.slots.length && aligned.points[hoverIdx]
        ? hoverIdx
        : aligned.lastValidIdx;
    const activePt = activeIdx >= 0 ? aligned.points[activeIdx] : null;
    const activeSlotLabel = activeIdx >= 0 ? aligned.slots[activeIdx] : '--:--';
    const activeSlotKey = activeIdx >= 0 ? aligned.slotKeys[activeIdx] : '';
    const activeSlotDate = activeIdx >= 0 ? aligned.slotDates[activeIdx] : data?.trade_date ?? '';
    const activeCumPct =
      activePt?.close != null && aligned.basePreClose > 0
        ? ((activePt.close - aligned.basePreClose) / aligned.basePreClose) * 100
        : null;
    const activeIntradayPct =
      activePt?.intraday_pct_chg != null
        ? activePt.intraday_pct_chg
        : activeCumPct;
    const activeVwap =
      vwapMode === 'continuous'
        ? activePt?.cum_avg_price ?? activePt?.avg_price ?? null
        : activePt?.avg_price ?? null;
    const activeFlow = activeSlotKey ? aligned.flowMap.get(activeSlotKey) ?? null : null;

    const gridLayout = useMemo(() => {
      const hasOverlays = aligned.overlayLines.length > 0;
      const topPad = hasOverlays ? 48 : 30;
      const showSlider = aligned.isMultiDay;
      const bottomPad = showSlider ? 42 : 24;
      const subCount = effectiveSubModes.length;
      const availableH = Math.max(220, height - topPad - bottomPad);

      if (subCount === 0) {
        return {
          topPad,
          bottomPad,
          showSlider,
          mainGridH: availableH,
          eachSubH: 0,
          subTops: [] as number[],
        };
      }

      const idealSubTotal = subCount * (INTRADAY_SUB_GRID_HEIGHT + INTRADAY_SUB_GRID_GAP);
      let mainGridH: number;
      let eachSubH: number;
      if (availableH - idealSubTotal >= 240) {
        mainGridH = availableH - idealSubTotal;
        eachSubH = INTRADAY_SUB_GRID_HEIGHT;
      } else {
        mainGridH = Math.max(180, Math.round(availableH * 0.46));
        eachSubH = Math.max(
          56,
          Math.floor((availableH - mainGridH - subCount * INTRADAY_SUB_GRID_GAP) / subCount),
        );
      }

      const subTops: number[] = [];
      for (let i = 0; i < subCount; i++) {
        subTops.push(topPad + mainGridH + INTRADAY_SUB_GRID_GAP + i * (eachSubH + INTRADAY_SUB_GRID_GAP));
      }
      return { topPad, bottomPad, showSlider, mainGridH, eachSubH, subTops };
    }, [aligned.overlayLines.length, aligned.isMultiDay, effectiveSubModes.length, height]);

    useEffect(() => {
      const host = hostRef.current;
      if (!host || !data || !aligned.slots.length) return undefined;

      const chart = echarts.init(host, undefined, { renderer: 'svg' });
      chartRef.current = chart;

      const hasOverlays = aligned.overlayLines.length > 0;
      const useLttb = aligned.slots.length > 1500 ? 'lttb' : undefined;

      // Build vertical divider markLines (midday for 1d, day boundaries for multi-day)
      const markLineData: Array<Record<string, unknown>> = [
        {
          yAxis: aligned.basePreClose,
          lineStyle: { color: pal.zeroLine, type: 'dashed', width: 1 },
          label: {
            show: true,
            position: 'insideStartTop',
            formatter: aligned.isMultiDay
              ? `基期昨收 ${fmtPrice(aligned.basePreClose, precision)} (0.00%)`
              : `昨收 ${fmtPrice(aligned.basePreClose, precision)}`,
            color: pal.textMuted,
            fontSize: 10,
            fontFamily: PRO_MONO_FONT,
          },
        },
      ];

      if (!aligned.isMultiDay) {
        markLineData.push({
          xAxis: '11:30',
          lineStyle: { color: pal.border, type: 'dashed', width: 1 },
          label: { show: false },
        });
      } else {
        const totalDays = aligned.dayStartIndices.length;
        const labelStep = totalDays > 24 ? 4 : totalDays > 12 ? 2 : 1;
        for (let i = 1; i < aligned.dayStartIndices.length; i++) {
          const dInfo = aligned.dayStartIndices[i];
          markLineData.push({
            xAxis: dInfo.index,
            lineStyle: {
              color: isDark ? 'rgba(148,163,184,0.22)' : 'rgba(100,116,139,0.24)',
              type: 'dashed',
              width: 1,
            },
            label: {
              show: i % labelStep === 0,
              position: 'insideEndTop',
              formatter: dInfo.label,
              color: pal.textMuted,
              fontSize: 9.5,
              fontFamily: PRO_MONO_FONT,
            },
          });
        }
      }

      const mainSeries: NonNullable<EChartsOption['series']> = [
        {
          name: data.name || data.symbol,
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 0,
          data: aligned.closes,
          showSymbol: false,
          connectNulls: false,
          lineStyle: { color: pal.accent, width: 1.8 },
          areaStyle: hasOverlays
            ? undefined
            : {
                color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                  { offset: 0, color: isDark ? 'rgba(56,189,248,0.20)' : 'rgba(2,132,199,0.16)' },
                  { offset: 1, color: 'rgba(56,189,248,0.01)' },
                ]),
              },
          markLine: {
            silent: true,
            symbol: ['none', 'none'],
            data: markLineData as never,
          },
        },
        // Invisible series bound to right pct axis so ECharts always renders right axis cleanly
        {
          name: '区间涨跌%',
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 1,
          data: aligned.primaryPcts,
          showSymbol: false,
          lineStyle: { opacity: 0 },
          tooltip: { show: false },
        },
      ];

      if (overlayMode === 'avg') {
        mainSeries.push({
          name: aligned.isMultiDay
            ? vwapMode === 'continuous'
              ? '连续均价'
              : '当日均价'
            : '均价',
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 0,
          data: vwapMode === 'continuous' ? aligned.contAvgs : aligned.dailyAvgs,
          showSymbol: false,
          sampling: useLttb,
          lineStyle: {
            color: pal.warning,
            width: 1.3,
            type: vwapMode === 'continuous' && aligned.isMultiDay ? 'solid' : 'solid',
          },
        });
      } else if (overlayMode === 'ma') {
        mainSeries.push(
          { name: 'MA5', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.ma5, showSymbol: false, sampling: useLttb, lineStyle: { color: pal.maColors[0], width: 1 } },
          { name: 'MA10', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.ma10, showSymbol: false, sampling: useLttb, lineStyle: { color: pal.maColors[1], width: 1 } },
          { name: 'MA20', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.ma20, showSymbol: false, sampling: useLttb, lineStyle: { color: pal.maColors[2], width: 1 } },
        );
      } else if (overlayMode === 'boll') {
        mainSeries.push(
          { name: 'MID', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.bollMid, showSymbol: false, sampling: useLttb, lineStyle: { color: pal.maColors[0], width: 1 } },
          { name: 'UP', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.bollUp, showSymbol: false, sampling: useLttb, lineStyle: { color: pal.maColors[1], width: 1, type: 'dashed' } },
          { name: 'DN', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.bollDn, showSymbol: false, sampling: useLttb, lineStyle: { color: pal.maColors[2], width: 1, type: 'dashed' } },
        );
      }

      // Multi-symbol overlay comparison curves bound to right cumulative % axis
      for (const ov of aligned.overlayLines) {
        mainSeries.push({
          name: ov.name,
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 1,
          data: ov.pctValues,
          showSymbol: false,
          connectNulls: false,
          sampling: useLttb,
          lineStyle: { color: ov.color, width: 1.45 },
        });
      }

      // Sub-chart series (gridIndex 1..N, unlimited linked sub-panes)
      effectiveSubModes.forEach((mode, sIdx) => {
        const xIdx = sIdx + 1;
        const yIdx = sIdx + 2;
        if (mode === 'volume') {
          mainSeries.push({
            name: '成交额',
            type: 'bar',
            xAxisIndex: xIdx,
            yAxisIndex: yIdx,
            large: aligned.slots.length > 1000,
            data: aligned.points.map((p, i) => {
              if (!p) return null;
              const prev =
                i > 0 ? aligned.points[i - 1]?.close ?? aligned.basePreClose : aligned.basePreClose;
              const up = (p.close ?? prev) >= prev;
              return {
                value: p.amount ?? p.volume ?? 0,
                itemStyle: { color: up ? pal.upSoft : pal.downSoft },
              };
            }),
          });
        } else if (mode === 'intraday_flow') {
          mainSeries.push(
            {
              name: '累计主力净流',
              type: 'line',
              xAxisIndex: xIdx,
              yAxisIndex: yIdx,
              showSymbol: false,
              data: aligned.slotKeys.map((k) => aligned.flowMap.get(k)?.cumMain ?? null),
              lineStyle: { color: pal.up, width: 1.5 },
            },
            {
              name: '宽基ETF护盘流',
              type: 'line',
              xAxisIndex: xIdx,
              yAxisIndex: yIdx,
              showSymbol: false,
              data: aligned.slotKeys.map((k) => aligned.flowMap.get(k)?.cumBroadEtf ?? null),
              lineStyle: { color: pal.warning, width: 1.3, type: 'dashed' },
            },
          );
        } else if (mode === 'macd') {
          mainSeries.push(
            {
              name: 'MACD',
              type: 'bar',
              xAxisIndex: xIdx,
              yAxisIndex: yIdx,
              data: aligned.macdHist.map((v) =>
                v == null
                  ? null
                  : { value: v, itemStyle: { color: v >= 0 ? pal.upSoft : pal.downSoft } },
              ),
            },
            { name: 'DIF', type: 'line', xAxisIndex: xIdx, yAxisIndex: yIdx, showSymbol: false, sampling: useLttb, data: aligned.macdDif, lineStyle: { color: pal.warning, width: 1 } },
            { name: 'DEA', type: 'line', xAxisIndex: xIdx, yAxisIndex: yIdx, showSymbol: false, sampling: useLttb, data: aligned.macdDea, lineStyle: { color: pal.accent, width: 1 } },
          );
        } else if (mode === 'kdj') {
          mainSeries.push(
            { name: 'K', type: 'line', xAxisIndex: xIdx, yAxisIndex: yIdx, showSymbol: false, sampling: useLttb, data: aligned.kdjK, lineStyle: { color: pal.warning, width: 1 } },
            { name: 'D', type: 'line', xAxisIndex: xIdx, yAxisIndex: yIdx, showSymbol: false, sampling: useLttb, data: aligned.kdjD, lineStyle: { color: pal.accent, width: 1 } },
            { name: 'J', type: 'line', xAxisIndex: xIdx, yAxisIndex: yIdx, showSymbol: false, sampling: useLttb, data: aligned.kdjJ, lineStyle: { color: pal.purple, width: 1 } },
          );
        } else if (mode === 'rsi') {
          mainSeries.push(
            { name: 'RSI6', type: 'line', xAxisIndex: xIdx, yAxisIndex: yIdx, showSymbol: false, sampling: useLttb, data: aligned.rsi6, lineStyle: { color: pal.maColors[0], width: 1 } },
            { name: 'RSI12', type: 'line', xAxisIndex: xIdx, yAxisIndex: yIdx, showSymbol: false, sampling: useLttb, data: aligned.rsi12, lineStyle: { color: pal.maColors[1], width: 1 } },
            { name: 'RSI24', type: 'line', xAxisIndex: xIdx, yAxisIndex: yIdx, showSymbol: false, sampling: useLttb, data: aligned.rsi24, lineStyle: { color: pal.maColors[2], width: 1 } },
          );
        }
      });

      const xAxisLabelInterval = aligned.isMultiDay
        ? (idx: number) => {
            if (!aligned.dayStartSet.has(idx)) return false;
            const totalDays = aligned.dayStartIndices.length;
            if (totalDays <= 10) return true;
            const dayOrder = aligned.dayStartIndices.findIndex((d) => d.index === idx);
            const step = totalDays > 30 ? 5 : totalDays > 16 ? 3 : 2;
            return dayOrder === 0 || dayOrder === totalDays - 1 || dayOrder % step === 0;
          }
        : (_idx: number, val: string) =>
            val === '09:30' || val === '10:30' || val === '11:30' || val === '14:00' || val === '15:00';

      const subCount = effectiveSubModes.length;
      const grids: NonNullable<EChartsOption['grid']> = [
        { left: 64, right: 60, top: gridLayout.topPad, height: gridLayout.mainGridH },
        ...gridLayout.subTops.map((subTop) => ({
          left: 64,
          right: 60,
          top: subTop,
          height: gridLayout.eachSubH,
        })),
      ];

      const xAxes: NonNullable<EChartsOption['xAxis']> = [
        {
          type: 'category',
          data: aligned.slots,
          gridIndex: 0,
          boundaryGap: false,
          axisLine: { lineStyle: { color: pal.border } },
          axisLabel:
            subCount === 0
              ? {
                  color: pal.textMuted,
                  fontSize: 10,
                  fontFamily: PRO_MONO_FONT,
                  interval: xAxisLabelInterval,
                  formatter: (val: string) => (aligned.isMultiDay ? val.slice(0, 5) : val),
                }
              : { show: false },
          axisTick: { show: subCount === 0 },
        },
        ...effectiveSubModes.map((_mode, sIdx) => {
          const isBottom = sIdx === subCount - 1;
          return {
            type: 'category' as const,
            data: aligned.slots,
            gridIndex: sIdx + 1,
            boundaryGap: false,
            axisLine: { lineStyle: { color: pal.border } },
            axisLabel: isBottom
              ? {
                  color: pal.textMuted,
                  fontSize: 10,
                  fontFamily: PRO_MONO_FONT,
                  interval: xAxisLabelInterval,
                  formatter: (val: string) => (aligned.isMultiDay ? val.slice(0, 5) : val),
                }
              : { show: false },
            axisTick: { show: isBottom },
          };
        }),
      ];

      const yAxes: NonNullable<EChartsOption['yAxis']> = [
        {
          type: 'value',
          gridIndex: 0,
          min: aligned.yMin,
          max: aligned.yMax,
          splitNumber: 4,
          splitLine: { lineStyle: { color: pal.gridLine } },
          axisLabel: {
            fontSize: 10,
            fontFamily: PRO_MONO_FONT,
            color: (val?: string | number) => {
              const n = Number(val);
              if (!Number.isFinite(n) || Math.abs(n - aligned.basePreClose) < 1e-6) {
                return pal.textMuted;
              }
              return n > aligned.basePreClose ? pal.up : pal.down;
            },
            formatter: (v: number) => fmtPrice(v, precision),
          },
        },
        {
          type: 'value',
          gridIndex: 0,
          position: 'right',
          min: aligned.pctMinBound,
          max: aligned.pctMaxBound,
          splitNumber: 4,
          splitLine: { show: false },
          axisLabel: {
            fontSize: 10,
            fontFamily: PRO_MONO_FONT,
            color: (val?: string | number) => {
              const n = Number(val);
              if (!Number.isFinite(n) || Math.abs(n) < 1e-4) return pal.textMuted;
              return n > 0 ? pal.up : pal.down;
            },
            formatter: (v: number) => fmtSignedPct(v, 2),
          },
        },
        ...effectiveSubModes.map((mode, sIdx) => ({
          type: 'value' as const,
          gridIndex: sIdx + 1,
          splitNumber: 2,
          splitLine: { lineStyle: { color: pal.gridLine } },
          axisLabel: {
            color: pal.textMuted,
            fontSize: 9.5,
            fontFamily: PRO_MONO_FONT,
            formatter: (v: number) =>
              mode === 'volume' || mode === 'intraday_flow'
                ? fmtAmountCompact(v)
                : v.toFixed(1),
          },
        })),
      ];

      const allXAxisIndices = Array.from({ length: 1 + subCount }, (_, i) => i);

      const option = createProEChartsOption(
        {
          animation: aligned.slots.length <= 500,
          tooltip: {
            trigger: 'axis',
            formatter: () => '', // Zero-occlusion: HUD displays live values
            backgroundColor: 'transparent',
            borderWidth: 0,
            padding: 0,
            extraCssText: 'box-shadow:none;pointer-events:none;',
          },
          axisPointer: { link: [{ xAxisIndex: 'all' }] },
          grid: grids,
          dataZoom: aligned.isMultiDay
            ? [
                {
                  type: 'inside',
                  xAxisIndex: allXAxisIndices,
                  start: 0,
                  end: 100,
                },
                {
                  type: 'slider',
                  xAxisIndex: allXAxisIndices,
                  bottom: 4,
                  height: 16,
                  borderColor: pal.border,
                  backgroundColor: isDark ? 'rgba(15,23,42,0.55)' : 'rgba(241,245,249,0.75)',
                  fillerColor: isDark ? 'rgba(56,189,248,0.18)' : 'rgba(2,132,199,0.16)',
                  handleStyle: { color: pal.accent, borderColor: pal.accent },
                  textStyle: { color: pal.textMuted, fontSize: 9.5, fontFamily: PRO_MONO_FONT },
                },
              ]
            : undefined,
          xAxis: xAxes,
          yAxis: yAxes,
          series: mainSeries,
        },
        { isDark, showCrosshair: true },
      );

      chart.setOption(option, true);

      chart.on('updateAxisPointer', (evt: unknown) => {
        const e = evt as { axesInfo?: Array<{ value?: number }> };
        const val = e.axesInfo?.[0]?.value;
        if (typeof val === 'number' && Number.isFinite(val)) {
          setHoverIdx(val);
        }
      });

      const ro =
        typeof ResizeObserver === 'undefined'
          ? null
          : new ResizeObserver((entries) => {
              const rect = entries[0]?.contentRect;
              if (rect && rect.width > 0 && !chart.isDisposed()) {
                chart.resize();
              }
            });
      ro?.observe(host);

      return () => {
        ro?.disconnect();
        chart.dispose();
        chartRef.current = null;
      };
    }, [data, aligned, precision, isDark, pal, overlayMode, vwapMode, effectiveSubModes, gridLayout, height]);

    if (!data || !data.points?.length) {
      return (
        <div
          className="w-full flex items-center justify-center text-xs"
          style={{ height, color: pal.textMuted }}
          data-testid="pro-intraday-empty"
        >
          分时数据暂不可用
        </div>
      );
    }

    const isCumUp = (activeCumPct ?? 0) >= 0;
    const isDayUp = (activeIntradayPct ?? 0) >= 0;

    return (
      <div className="w-full relative select-none" style={{ height }}>
        {/* Zero-occlusion top-left intraday HUD */}
        <div
          className="absolute top-1 left-2 right-2 pointer-events-none z-20 flex flex-col gap-0.5 text-[11px]"
          style={{ fontFamily: PRO_MONO_FONT, fontVariantNumeric: 'tabular-nums' }}
          data-testid="pro-intraday-hud"
        >
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5">
            <span style={{ color: pal.textMuted }}>
              {aligned.isMultiDay ? activeSlotLabel : `${activeSlotDate} ${activeSlotLabel}`}
            </span>
            <span>
              <span style={{ color: pal.textMuted }}>价</span>{' '}
              <strong style={{ color: isCumUp ? pal.up : pal.down }}>
                {fmtPrice(activePt?.close, precision)}
              </strong>
            </span>
            {aligned.isMultiDay ? (
              <>
                <span data-testid="pro-intraday-hud-cum-pct">
                  <span style={{ color: pal.textMuted }}>区间</span>{' '}
                  <strong style={{ color: isCumUp ? pal.up : pal.down }}>
                    {fmtSignedPct(activeCumPct)}
                  </strong>
                </span>
                <span data-testid="pro-intraday-hud-day-pct">
                  <span style={{ color: pal.textMuted }}>当日</span>{' '}
                  <strong style={{ color: isDayUp ? pal.up : pal.down }}>
                    {fmtSignedPct(activeIntradayPct)}
                  </strong>
                </span>
              </>
            ) : (
              <strong style={{ color: isCumUp ? pal.up : pal.down }}>
                {fmtSignedPct(activeCumPct)}
              </strong>
            )}
            <span style={{ color: pal.warning }} data-testid="pro-intraday-hud-vwap">
              {aligned.isMultiDay ? (vwapMode === 'continuous' ? '连均' : '日均') : '均'}{' '}
              {fmtPrice(activeVwap, precision)}
            </span>
            <span style={{ color: pal.textMuted }}>
              分额 {fmtAmountCompact(activePt?.amount)}
            </span>
            <span style={{ color: pal.textMuted }}>
              累额 {fmtAmountCompact(activeIdx >= 0 ? aligned.cumAmounts[activeIdx] : null)}
            </span>
            {effectiveSubModes.includes('intraday_flow') && activeFlow && (
              <>
                <span style={{ color: (activeFlow.cumMain ?? 0) >= 0 ? pal.up : pal.down }}>
                  累主力 {fmtSignedFlow(activeFlow.cumMain)}
                </span>
                {activeFlow.cumBroadEtf != null && (
                  <span style={{ color: pal.warning }}>
                    宽基ETF {fmtSignedFlow(activeFlow.cumBroadEtf)}
                  </span>
                )}
              </>
            )}
          </div>

          {aligned.overlayLines.length > 0 && (
            <div
              className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[10.5px]"
              data-testid="pro-intraday-hud-overlays"
            >
              {aligned.overlayLines.map((ov) => {
                const ovPct = activeIdx >= 0 ? ov.pctValues[activeIdx] : null;
                return (
                  <span key={ov.symbol} className="inline-flex items-center gap-1">
                    <span
                      className="inline-block w-2 h-2 rounded-full shrink-0"
                      style={{ background: ov.color }}
                    />
                    <span style={{ color: pal.textPrimary }}>{ov.name}</span>
                    <strong
                      style={{
                        color:
                          ovPct == null
                            ? pal.textMuted
                            : ovPct >= 0
                              ? pal.up
                              : pal.down,
                      }}
                    >
                      {ovPct == null ? '--' : fmtSignedPct(ovPct)}
                    </strong>
                  </span>
                );
              })}
            </div>
          )}
        </div>

        {/* Per sub-pane mini HUD labels */}
        {effectiveSubModes.map((mode, sIdx) => {
          const topPx = Math.max(0, (gridLayout.subTops[sIdx] ?? 0) - 16);
          return (
            <div
              key={`${mode}-${sIdx}`}
              className="absolute left-[66px] right-16 pointer-events-none z-20 flex items-center gap-2 text-[10px]"
              style={{
                top: topPx,
                fontFamily: PRO_MONO_FONT,
                fontVariantNumeric: 'tabular-nums',
              }}
              data-testid={`pro-intraday-hud-${mode}`}
            >
              {mode === 'volume' && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>成交额</span>
                  <span style={{ color: pal.textPrimary }}>{fmtAmountCompact(activePt?.amount)}</span>
                </>
              )}
              {mode === 'intraday_flow' && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>主力/ETF流</span>
                  <span style={{ color: (activeFlow?.cumMain ?? 0) >= 0 ? pal.up : pal.down }}>
                    主力 {fmtSignedFlow(activeFlow?.cumMain)}
                  </span>
                  {activeFlow?.cumBroadEtf != null && (
                    <span style={{ color: pal.warning }}>
                      宽基ETF {fmtSignedFlow(activeFlow.cumBroadEtf)}
                    </span>
                  )}
                </>
              )}
              {mode === 'macd' && activeIdx >= 0 && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>MACD</span>
                  <span style={{ color: pal.warning }}>DIF {fmtPrice(aligned.macdDif[activeIdx], 3)}</span>
                  <span style={{ color: pal.accent }}>DEA {fmtPrice(aligned.macdDea[activeIdx], 3)}</span>
                  <span style={{ color: (aligned.macdHist[activeIdx] ?? 0) >= 0 ? pal.up : pal.down }}>
                    HIST {fmtPrice(aligned.macdHist[activeIdx], 3)}
                  </span>
                </>
              )}
              {mode === 'kdj' && activeIdx >= 0 && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>KDJ</span>
                  <span style={{ color: pal.warning }}>K {fmtPrice(aligned.kdjK[activeIdx], 1)}</span>
                  <span style={{ color: pal.accent }}>D {fmtPrice(aligned.kdjD[activeIdx], 1)}</span>
                  <span style={{ color: pal.purple }}>J {fmtPrice(aligned.kdjJ[activeIdx], 1)}</span>
                </>
              )}
              {mode === 'rsi' && activeIdx >= 0 && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>RSI</span>
                  <span style={{ color: pal.maColors[0] }}>6: {fmtPrice(aligned.rsi6[activeIdx], 1)}</span>
                  <span style={{ color: pal.maColors[1] }}>12: {fmtPrice(aligned.rsi12[activeIdx], 1)}</span>
                  <span style={{ color: pal.maColors[2] }}>24: {fmtPrice(aligned.rsi24[activeIdx], 1)}</span>
                </>
              )}
            </div>
          );
        })}

        <div ref={hostRef} className="w-full h-full" data-testid="pro-intraday-canvas" />
      </div>
    );
  },
);

export default ProIntradayCanvas;
