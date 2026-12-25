/**
 * ProIntradayCanvas — Standard 241-Minute A-Share Intraday Engine (SOP Wave 2 · Package V4).
 *
 * - ECharts 6.1 SVGRenderer (`renderer: 'svg'`) + ResizeObserver zero-width guard.
 * - Locked 09:30–11:30 / 13:00–15:00 standard 241-minute timeline (48 slots for 5m) with
 *   midday vertical dashed divider and natural blank space for unelapsed minutes.
 * - Strictly symmetric Left Price / Right Red-Green Pct% dual axes anchored at `pre_close`.
 * - Asset-aware precision (ETF/CB 3 decimals, Stock/Index 2 decimals).
 * - Zero-occlusion dynamic top-left HUD strip + linked sub-chart (volume / intraday_flow /
 *   macd / kdj / rsi).
 */
import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import type { ECharts, EChartsOption } from 'echarts';
import type { CockpitIntradayData, CockpitIntradayPoint } from '../../../api/workspace';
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
  subMode?: IntradaySubMode;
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

const ProIntradayCanvas = forwardRef<ProIntradayCanvasHandle, ProIntradayCanvasProps>(
  function ProIntradayCanvas(
    { data, precision, isDark, height, overlayMode = 'avg', subMode = 'volume' },
    ref,
  ) {
    const pal = useMemo(() => getProChartPalette(isDark), [isDark]);
    const hostRef = useRef<HTMLDivElement | null>(null);
    const chartRef = useRef<ECharts | null>(null);
    const [hoverIdx, setHoverIdx] = useState<number>(-1);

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
      const freq = data?.freq === '5m' ? '5m' : '1m';
      const slots = buildStandardSlots(freq);
      const ptMap = new Map<string, CockpitIntradayPoint>();
      for (const p of data?.points ?? []) {
        ptMap.set(normalizeHhMm(p.time), p);
      }

      const flowMap = new Map<string, { barMain: number | null; cumMain: number | null; cumBroadEtf: number | null }>();
      for (const fp of data?.intraday_flow?.points ?? []) {
        flowMap.set(normalizeHhMm(fp.time), {
          barMain: fp.bar_main_net,
          cumMain: fp.cum_main_net,
          cumBroadEtf: fp.cum_broad_etf_net,
        });
      }

      const points: Array<CockpitIntradayPoint | null> = slots.map((t) => ptMap.get(t) ?? null);
      const closes: Array<number | null> = points.map((p) => p?.close ?? null);
      const avgs: Array<number | null> = points.map((p) => p?.avg_price ?? null);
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
      const preClose =
        data?.pre_close != null && Number.isFinite(data.pre_close) && data.pre_close > 0
          ? data.pre_close
          : validCloses[0] ?? 1;

      let maxDev = preClose * 0.006;
      for (const c of validCloses) {
        const dev = Math.abs(c - preClose);
        if (dev > maxDev) maxDev = dev;
      }
      maxDev *= 1.08;
      const yMin = preClose - maxDev;
      const yMax = preClose + maxDev;
      const maxPct = (maxDev / preClose) * 100;

      // Dense indicator arrays on valid prefix
      const denseCloses = validCloses;
      const denseHighs = points
        .filter((p): p is CockpitIntradayPoint => p != null && p.close != null)
        .map((p) => p.high ?? p.close ?? preClose);
      const denseLows = points
        .filter((p): p is CockpitIntradayPoint => p != null && p.close != null)
        .map((p) => p.low ?? p.close ?? preClose);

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

      return {
        slots,
        points,
        closes,
        avgs,
        cumAmounts,
        flowMap,
        preClose,
        yMin,
        yMax,
        maxPct,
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

    const activeIdx =
      hoverIdx >= 0 && hoverIdx < aligned.slots.length && aligned.points[hoverIdx]
        ? hoverIdx
        : aligned.lastValidIdx;
    const activePt = activeIdx >= 0 ? aligned.points[activeIdx] : null;
    const activeTime = activeIdx >= 0 ? aligned.slots[activeIdx] : '--:--';
    const activePct =
      activePt?.close != null && aligned.preClose > 0
        ? ((activePt.close - aligned.preClose) / aligned.preClose) * 100
        : null;
    const activeFlow = activeIdx >= 0 ? aligned.flowMap.get(activeTime) ?? null : null;

    useEffect(() => {
      const host = hostRef.current;
      if (!host || !data || !aligned.slots.length) return undefined;

      const chart = echarts.init(host, undefined, { renderer: 'svg' });
      chartRef.current = chart;

      const middaySlot = '11:30';
      const mainSeries: NonNullable<EChartsOption['series']> = [
        {
          name: '分时价',
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 0,
          data: aligned.closes,
          showSymbol: false,
          connectNulls: false,
          lineStyle: { color: pal.accent, width: 1.8 },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: isDark ? 'rgba(56,189,248,0.22)' : 'rgba(2,132,199,0.18)' },
              { offset: 1, color: 'rgba(56,189,248,0.01)' },
            ]),
          },
          markLine: {
            silent: true,
            symbol: ['none', 'none'],
            data: [
              {
                yAxis: aligned.preClose,
                lineStyle: { color: pal.zeroLine, type: 'dashed', width: 1 },
                label: {
                  show: true,
                  position: 'insideStartTop',
                  formatter: `昨收 ${fmtPrice(aligned.preClose, precision)}`,
                  color: pal.textMuted,
                  fontSize: 10,
                  fontFamily: PRO_MONO_FONT,
                },
              },
              {
                xAxis: middaySlot,
                lineStyle: { color: pal.border, type: 'dashed', width: 1 },
                label: { show: false },
              },
            ],
          },
        },
        // Invisible series bound to right symmetric pct axis so ECharts renders both axes cleanly
        {
          name: '涨跌幅%',
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 1,
          data: aligned.closes.map((c) =>
            c != null && aligned.preClose > 0 ? ((c - aligned.preClose) / aligned.preClose) * 100 : null,
          ),
          showSymbol: false,
          lineStyle: { opacity: 0 },
          tooltip: { show: false },
        },
      ];

      if (overlayMode === 'avg') {
        mainSeries.push({
          name: '均价',
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 0,
          data: aligned.avgs,
          showSymbol: false,
          lineStyle: { color: pal.warning, width: 1.3 },
        });
      } else if (overlayMode === 'ma') {
        mainSeries.push(
          { name: 'MA5', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.ma5, showSymbol: false, lineStyle: { color: pal.maColors[0], width: 1 } },
          { name: 'MA10', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.ma10, showSymbol: false, lineStyle: { color: pal.maColors[1], width: 1 } },
          { name: 'MA20', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.ma20, showSymbol: false, lineStyle: { color: pal.maColors[2], width: 1 } },
        );
      } else if (overlayMode === 'boll') {
        mainSeries.push(
          { name: 'MID', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.bollMid, showSymbol: false, lineStyle: { color: pal.maColors[0], width: 1 } },
          { name: 'UP', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.bollUp, showSymbol: false, lineStyle: { color: pal.maColors[1], width: 1, type: 'dashed' } },
          { name: 'DN', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: aligned.bollDn, showSymbol: false, lineStyle: { color: pal.maColors[2], width: 1, type: 'dashed' } },
        );
      }

      // Sub-chart series (gridIndex 1)
      if (subMode === 'volume') {
        mainSeries.push({
          name: '成交额',
          type: 'bar',
          xAxisIndex: 1,
          yAxisIndex: 2,
          data: aligned.points.map((p, i) => {
            if (!p) return null;
            const prev = i > 0 ? aligned.points[i - 1]?.close ?? aligned.preClose : aligned.preClose;
            const up = (p.close ?? prev) >= prev;
            return {
              value: p.amount ?? p.volume ?? 0,
              itemStyle: { color: up ? pal.upSoft : pal.downSoft },
            };
          }),
        });
      } else if (subMode === 'intraday_flow') {
        mainSeries.push(
          {
            name: '累计主力净流',
            type: 'line',
            xAxisIndex: 1,
            yAxisIndex: 2,
            showSymbol: false,
            data: aligned.slots.map((t) => aligned.flowMap.get(t)?.cumMain ?? null),
            lineStyle: { color: pal.up, width: 1.5 },
          },
          {
            name: '宽基ETF护盘流',
            type: 'line',
            xAxisIndex: 1,
            yAxisIndex: 2,
            showSymbol: false,
            data: aligned.slots.map((t) => aligned.flowMap.get(t)?.cumBroadEtf ?? null),
            lineStyle: { color: pal.warning, width: 1.3, type: 'dashed' },
          },
        );
      } else if (subMode === 'macd') {
        mainSeries.push(
          {
            name: 'MACD',
            type: 'bar',
            xAxisIndex: 1,
            yAxisIndex: 2,
            data: aligned.macdHist.map((v) =>
              v == null ? null : { value: v, itemStyle: { color: v >= 0 ? pal.upSoft : pal.downSoft } },
            ),
          },
          { name: 'DIF', type: 'line', xAxisIndex: 1, yAxisIndex: 2, showSymbol: false, data: aligned.macdDif, lineStyle: { color: pal.warning, width: 1 } },
          { name: 'DEA', type: 'line', xAxisIndex: 1, yAxisIndex: 2, showSymbol: false, data: aligned.macdDea, lineStyle: { color: pal.accent, width: 1 } },
        );
      } else if (subMode === 'kdj') {
        mainSeries.push(
          { name: 'K', type: 'line', xAxisIndex: 1, yAxisIndex: 2, showSymbol: false, data: aligned.kdjK, lineStyle: { color: pal.warning, width: 1 } },
          { name: 'D', type: 'line', xAxisIndex: 1, yAxisIndex: 2, showSymbol: false, data: aligned.kdjD, lineStyle: { color: pal.accent, width: 1 } },
          { name: 'J', type: 'line', xAxisIndex: 1, yAxisIndex: 2, showSymbol: false, data: aligned.kdjJ, lineStyle: { color: pal.purple, width: 1 } },
        );
      } else if (subMode === 'rsi') {
        mainSeries.push(
          { name: 'RSI6', type: 'line', xAxisIndex: 1, yAxisIndex: 2, showSymbol: false, data: aligned.rsi6, lineStyle: { color: pal.maColors[0], width: 1 } },
          { name: 'RSI12', type: 'line', xAxisIndex: 1, yAxisIndex: 2, showSymbol: false, data: aligned.rsi12, lineStyle: { color: pal.maColors[1], width: 1 } },
          { name: 'RSI24', type: 'line', xAxisIndex: 1, yAxisIndex: 2, showSymbol: false, data: aligned.rsi24, lineStyle: { color: pal.maColors[2], width: 1 } },
        );
      }

      const option = createProEChartsOption(
        {
          tooltip: {
            trigger: 'axis',
            formatter: () => '', // Zero-occlusion: HUD displays live values
            backgroundColor: 'transparent',
            borderWidth: 0,
            padding: 0,
            extraCssText: 'box-shadow:none;pointer-events:none;',
          },
          axisPointer: { link: [{ xAxisIndex: 'all' }] },
          grid: [
            { left: 62, right: 56, top: 30, height: '60%' },
            { left: 62, right: 56, top: '74%', height: '19%' },
          ],
          xAxis: [
            {
              type: 'category',
              data: aligned.slots,
              gridIndex: 0,
              boundaryGap: false,
              axisLine: { lineStyle: { color: pal.border } },
              axisLabel: { show: false },
              axisTick: { show: false },
            },
            {
              type: 'category',
              data: aligned.slots,
              gridIndex: 1,
              boundaryGap: false,
              axisLine: { lineStyle: { color: pal.border } },
              axisLabel: {
                color: pal.textMuted,
                fontSize: 10,
                fontFamily: PRO_MONO_FONT,
                interval: (_idx: number, val: string) =>
                  val === '09:30' || val === '10:30' || val === '11:30' || val === '14:00' || val === '15:00',
              },
            },
          ],
          yAxis: [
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
                  if (!Number.isFinite(n) || Math.abs(n - aligned.preClose) < 1e-6) return pal.textMuted;
                  return n > aligned.preClose ? pal.up : pal.down;
                },
                formatter: (v: number) => fmtPrice(v, precision),
              },
            },
            {
              type: 'value',
              gridIndex: 0,
              position: 'right',
              min: -aligned.maxPct,
              max: aligned.maxPct,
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
            {
              type: 'value',
              gridIndex: 1,
              splitNumber: 2,
              splitLine: { lineStyle: { color: pal.gridLine } },
              axisLabel: {
                color: pal.textMuted,
                fontSize: 9.5,
                fontFamily: PRO_MONO_FONT,
                formatter: (v: number) =>
                  subMode === 'volume' || subMode === 'intraday_flow'
                    ? fmtAmountCompact(v)
                    : v.toFixed(1),
              },
            },
          ],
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
    }, [data, aligned, precision, isDark, pal, overlayMode, subMode]);

    if (!data || !data.points?.length) {
      return (
        <div
          className="w-full flex items-center justify-center text-xs"
          style={{ height, color: pal.textMuted }}
          data-testid="pro-intraday-empty"
        >
          当日分时数据暂不可用
        </div>
      );
    }

    const isUp = (activePct ?? 0) >= 0;

    return (
      <div className="w-full relative select-none" style={{ height }}>
        {/* Zero-occlusion top-left intraday HUD */}
        <div
          className="absolute top-1.5 left-2 right-2 pointer-events-none z-20 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[11px]"
          style={{ fontFamily: PRO_MONO_FONT, fontVariantNumeric: 'tabular-nums' }}
          data-testid="pro-intraday-hud"
        >
          <span style={{ color: pal.textMuted }}>{data.trade_date} {activeTime}</span>
          <span>
            <span style={{ color: pal.textMuted }}>价</span>{' '}
            <strong style={{ color: isUp ? pal.up : pal.down }}>
              {fmtPrice(activePt?.close, precision)}
            </strong>
          </span>
          <strong style={{ color: isUp ? pal.up : pal.down }}>{fmtSignedPct(activePct)}</strong>
          <span style={{ color: pal.warning }}>
            均 {fmtPrice(activePt?.avg_price, precision)}
          </span>
          <span style={{ color: pal.textMuted }}>
            分额 {fmtAmountCompact(activePt?.amount)}
          </span>
          <span style={{ color: pal.textMuted }}>
            累额 {fmtAmountCompact(activeIdx >= 0 ? aligned.cumAmounts[activeIdx] : null)}
          </span>
          {subMode === 'intraday_flow' && activeFlow && (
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

        <div ref={hostRef} className="w-full h-full" data-testid="pro-intraday-canvas" />
      </div>
    );
  },
);

export default ProIntradayCanvas;
