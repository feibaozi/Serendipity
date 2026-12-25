import React, { useEffect, useRef, useState } from 'react';
import * as echarts from 'echarts';
import {
  AlertTriangle,
  Newspaper,
  Scale,
  Sparkles,
  Tag,
} from 'lucide-react';
import {
  generateGlobalRefAiBrief,
  type GlobalRefAiBriefPayload,
  type GlobalRefDetailPayload,
} from '../../api/globalRef';
import { GlassBoxExplainCard, toast } from '../../components/ui';
import { ProChartFrame, createProEChartsOption } from '../../components/charts/pro';
import { useTheme } from '../theme/ThemeProvider';

export interface GlobalRefDetailViewProps {
  detail: GlobalRefDetailPayload;
  defaultGlassBoxExpanded?: boolean;
  userRationale?: string;
  compact?: boolean;
}

const SEVERITY_COLORS: Record<string, { bg: string; fg: string }> = {
  high: { bg: 'var(--up-bg)', fg: 'var(--up)' },
  warn: { bg: 'var(--gold-bg)', fg: 'var(--gold)' },
  medium: { bg: 'var(--accent-soft)', fg: 'var(--accent)' },
  info: { bg: 'var(--surface-2)', fg: 'var(--fg-secondary)' },
  muted: { bg: 'var(--surface-2)', fg: 'var(--fg-muted)' },
};

export function GlobalRefDetailView({
  detail,
  defaultGlassBoxExpanded = true,
  userRationale,
  compact = false,
}: GlobalRefDetailViewProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const chartRef = useRef<HTMLDivElement | null>(null);
  const chartInstRef = useRef<echarts.ECharts | null>(null);

  const [aiConfirmOpen, setAiConfirmOpen] = useState(false);
  const [aiQuestion, setAiQuestion] = useState('');
  const [aiLoading, setAiLoading] = useState(false);
  const [aiResult, setAiResult] = useState<GlobalRefAiBriefPayload | null>(null);

  useEffect(() => {
    setAiResult(null);
    setAiConfirmOpen(false);
    setAiQuestion('');
  }, [detail.category, detail.key]);

  useEffect(() => {
    const el = chartRef.current;
    if (!el || detail.status !== 'available' || !detail.series || detail.series.length === 0) {
      if (chartInstRef.current) {
        chartInstRef.current.dispose();
        chartInstRef.current = null;
      }
      return;
    }

    if (chartInstRef.current && chartInstRef.current.getDom() !== el) {
      chartInstRef.current.dispose();
      chartInstRef.current = null;
    }
    if (!chartInstRef.current) {
      chartInstRef.current = echarts.init(el, undefined, { renderer: 'svg' });
    }
    const chart = chartInstRef.current;

    const textColor = isDark ? '#94a3b8' : '#475569';
    const splitColor = isDark ? 'rgba(148,163,184,0.14)' : 'rgba(15,23,42,0.08)';
    const primaryColor = isDark ? '#2dd4bf' : '#0f766e';
    const secondaryColor = isDark ? '#fbbf24' : '#d97706';

    const dates = detail.series.map((p) => p.date);
    const hasSecond = Boolean(detail.series2 && detail.series2.length > 0);
    const s2Map = new Map<string, number | null>((detail.series2 ?? []).map((p) => [p.date, p.value]));

    const yAxis: echarts.YAXisComponentOption[] = [
      {
        type: 'value',
        name: detail.series_label || '',
        nameTextStyle: { color: textColor, fontSize: 10 },
        axisLabel: { color: textColor, fontSize: 10 },
        splitLine: { lineStyle: { color: splitColor } },
        scale: true,
      },
    ];
    const series: echarts.SeriesOption[] = [
      {
        name: detail.series_label || detail.label,
        type: 'line',
        yAxisIndex: 0,
        data: detail.series.map((p) => p.value),
        showSymbol: false,
        lineStyle: { width: 2, color: primaryColor },
        itemStyle: { color: primaryColor },
        areaStyle: { color: isDark ? 'rgba(45,212,191,0.08)' : 'rgba(15,118,110,0.07)' },
      },
    ];
    if (hasSecond) {
      yAxis.push({
        type: 'value',
        name: detail.series2_label || '',
        nameTextStyle: { color: secondaryColor, fontSize: 10 },
        axisLabel: { color: secondaryColor, fontSize: 10 },
        splitLine: { show: false },
        scale: true,
      });
      series.push({
        name: detail.series2_label || '辅助指标',
        type: 'line',
        yAxisIndex: 1,
        data: dates.map((d) => s2Map.get(d) ?? null),
        showSymbol: false,
        lineStyle: { width: 1.8, color: secondaryColor, type: 'dashed' },
        itemStyle: { color: secondaryColor },
      });
    }

    chart.setOption(
      createProEChartsOption(
        {
          legend: {
            top: 0,
            right: 6,
            textStyle: { color: textColor, fontSize: 11 },
          },
          grid: { left: 52, right: hasSecond ? 52 : 18, top: 28, bottom: 42 },
          xAxis: {
            type: 'category',
            data: dates,
            axisLabel: { color: textColor, fontSize: 10 },
            axisLine: { lineStyle: { color: splitColor } },
          },
          yAxis,
          series,
        },
        { isDark, enableZoom: true, showCrosshair: true },
      ),
      { notMerge: true },
    );

    const onResize = () => {
      if (!chart.isDisposed() && el.clientWidth > 0 && el.clientHeight > 0) {
        chart.resize();
      }
    };
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(onResize) : null;
    ro?.observe(el);
    window.addEventListener('resize', onResize, { passive: true });
    return () => {
      ro?.disconnect();
      window.removeEventListener('resize', onResize);
    };
  }, [detail, isDark]);

  useEffect(() => {
    return () => {
      chartInstRef.current?.dispose();
      chartInstRef.current = null;
    };
  }, []);

  async function handleRunAiBrief() {
    if (aiLoading) return;
    setAiLoading(true);
    try {
      const res = await generateGlobalRefAiBrief({
        category: detail.category,
        key: detail.key,
        user_question: aiQuestion.trim() || undefined,
        confirm_paid_llm: true,
      });
      if (res.ok && res.data) {
        setAiResult(res.data);
        setAiConfirmOpen(false);
        toast.success('已生成按需 AI 专题研判（通过 DPAPI 统一凭证池）');
      } else {
        toast.error(res.error || 'AI 专题研判生成失败');
      }
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : 'AI 专题研判调用失败');
    } finally {
      setAiLoading(false);
    }
  }

  const metricEntries = Object.entries(detail.metrics || {}).filter(
    ([, v]) => v !== null && v !== undefined && String(v) !== '',
  );

  const aiBlocks = (
    <>
      {/* Explicit Paid-LLM Confirmation Gate */}
      {aiConfirmOpen ? (
        <div
          className="rounded-xl p-3 space-y-2 border"
          style={{ background: 'var(--gold-bg)', borderColor: 'var(--border-strong)' }}
        >
          <div className="flex items-start gap-2 text-xs" style={{ color: 'var(--fg-primary)' }}>
            <AlertTriangle size={15} className="shrink-0 mt-0.5" style={{ color: 'var(--gold)' }} />
            <div>
              <strong>付费 LLM 调用确认门禁（`confirm_paid_llm=true`）</strong>
              <p className="m-0 text-[11px] mt-0.5" style={{ color: 'var(--fg-secondary)' }}>
                默认 0 LLM。仅在您明确点击确认后，才会经由系统管理页 DPAPI 凭证池发起 1 次外部模型专题研判。
              </p>
            </div>
          </div>
          <input
            type="text"
            value={aiQuestion}
            onChange={(e) => setAiQuestion(e.target.value)}
            placeholder="可选：补充您的关注问题（例如：对光模块或铜矿盈利弹性的传导边界）"
            className="w-full rounded-lg px-2.5 py-1.5 text-xs border"
            style={{
              background: 'var(--surface-1)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
            }}
          />
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setAiConfirmOpen(false)}
              className="rounded-md px-2.5 py-1 text-xs border"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-secondary)',
              }}
            >
              取消
            </button>
            <button
              type="button"
              disabled={aiLoading}
              onClick={() => void handleRunAiBrief()}
              className="rounded-md px-3 py-1 text-xs font-semibold border"
              style={{
                background: 'var(--accent)',
                borderColor: 'var(--accent)',
                color: '#070b12',
              }}
            >
              {aiLoading ? '生成中…' : '确认发起 1 次 LLM 研判'}
            </button>
          </div>
        </div>
      ) : null}

      {aiResult?.content ? (
        <div
          className="rounded-xl p-3 space-y-1.5 border text-xs leading-relaxed whitespace-pre-wrap"
          style={{
            background: 'var(--surface-2)',
            borderColor: 'var(--border-strong)',
            color: 'var(--fg-primary)',
          }}
        >
          <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--accent)' }}>
            <strong>按需 AI 专题研判（{aiResult.model || 'DPAPI 路由'}）</strong>
            <span style={{ color: 'var(--fg-muted)' }}>仅供参考 · 0 自动写盘</span>
          </div>
          <div>{aiResult.content}</div>
        </div>
      ) : null}
    </>
  );

  const chartBlock =
    detail.series && detail.series.length > 0 ? (
      <ProChartFrame
        title={`${detail.label} 历史走势`}
        exportFilename={`global_ref_${detail.key}`}
        getEChartsInstance={() => chartInstRef.current}
        testId="global-ref-pro-frame"
      >
        {({ isFullscreen }) => (
          <div
            ref={chartRef}
            className="w-full"
            style={{
              height: isFullscreen
                ? Math.max(500, window.innerHeight - 150)
                : compact
                  ? 215
                  : 285,
            }}
          />
        )}
      </ProChartFrame>
    ) : null;

  const ruleReadingBlock = (
    <div
      className="rounded-xl p-3 space-y-2.5 border min-w-0"
      style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
    >
      <div className="flex items-center gap-1.5 text-xs font-semibold" style={{ color: 'var(--fg-primary)' }}>
        <Scale size={14} style={{ color: 'var(--accent)' }} />
        <span>0-LLM 规则玻璃箱解读与潜在受影响 A 股板块/产业链</span>
      </div>

      <div className="space-y-1.5">
        {(detail.rule_reading?.rules ?? []).map((r) => {
          const palette = SEVERITY_COLORS[r.severity] ?? SEVERITY_COLORS.info;
          return (
            <div
              key={r.rule_id}
              className="rounded-lg px-2.5 py-2 text-xs space-y-0.5"
              style={{ background: palette.bg, color: 'var(--fg-primary)' }}
            >
              <div className="font-mono text-[11px]" style={{ color: palette.fg }}>
                触发条件：{r.triggered_condition}
              </div>
              <div className="text-xs">{r.objective_reading}</div>
            </div>
          );
        })}
      </div>

      {detail.rule_reading?.affected_sectors?.length ? (
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <span className="inline-flex items-center gap-1 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            <Tag size={12} />
            <span>透明字典映射板块：</span>
          </span>
          {detail.rule_reading.affected_sectors.map((sec) => (
            <span
              key={sec}
              className="rounded-full px-2 py-0.5 text-[11px] border"
              style={{
                background: 'var(--surface-2)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-secondary)',
              }}
            >
              {sec}
            </span>
          ))}
        </div>
      ) : null}
    </div>
  );

  const glassBoxBlock = detail.glassbox ? (
    <GlassBoxExplainCard
      title={`${detail.label} · 计算算式、明细表与 QDC 数据血缘`}
      defaultExpanded={defaultGlassBoxExpanded}
      formula={detail.glassbox.formula}
      substitution={detail.glassbox.substitution}
      lineage={{
        datasets: detail.glassbox.lineage.datasets,
        asOfDate: detail.glassbox.lineage.as_of_date,
        availabilityNote: detail.glassbox.lineage.availability_note,
        limitations: detail.glassbox.lineage.limitations,
      }}
      breakdown={
        detail.tables.length > 0 ? (
          <div className="space-y-3">
            {detail.tables.map((tbl, tIdx) => (
              <div
                key={tIdx}
                className="rounded-lg p-2.5 space-y-1.5"
                style={{
                  background: 'var(--surface-1)',
                  border: '1px solid var(--glassbox-border)',
                }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--fg-primary)' }}>
                  {tbl.title}
                </div>
                <div className="overflow-x-auto max-h-56">
                  <table className="w-full text-[11px] border-collapse">
                    <thead>
                      <tr style={{ color: 'var(--glassbox-fg-muted)', borderBottom: '1px solid var(--glassbox-border)' }}>
                        {tbl.columns.map((c, cIdx) => (
                          <th key={cIdx} className="text-left py-1 pr-2 font-normal whitespace-nowrap">
                            {c}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {tbl.rows.map((row, rIdx) => (
                        <tr key={rIdx} style={{ borderBottom: '1px dashed var(--glassbox-border)' }}>
                          {row.map((cell, cIdx) => (
                            <td key={cIdx} className="py-1 pr-2 align-top break-words max-w-[260px]">
                              {cell === null || cell === undefined || cell === '' ? '--' : String(cell)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ))}
          </div>
        ) : undefined
      }
    />
  ) : null;

  const relatedNewsBlock = (
    <div
      className="rounded-xl p-3 space-y-2 border min-w-0"
      style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
    >
      <div className="flex items-center gap-1.5 text-xs font-semibold" style={{ color: 'var(--fg-primary)' }}>
        <Newspaper size={14} style={{ color: 'var(--accent)' }} />
        <span>关联本地新闻佐证（0-LLM 关键词检索 · 近 5 条）</span>
      </div>
      {detail.related_news.length === 0 ? (
        <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          本地库暂未检索到近端直接命中标题。
        </div>
      ) : (
        <ul className="m-0 pl-4 space-y-1 text-xs">
          {detail.related_news.map((n) => (
            <li key={n.news_id} style={{ color: 'var(--fg-secondary)' }}>
              <span className="font-mono text-[10px] mr-1.5" style={{ color: 'var(--fg-muted)' }}>
                [{n.available_date || '--'} · {n.source}]
              </span>
              <span>{n.title}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );

  return (
    <div
      className="space-y-3 min-w-0"
      data-testid="global-ref-detail-view"
      data-layout-mode={compact ? 'compact' : 'bento'}
    >
      {/* Header Summary */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className="rounded px-2 py-0.5 text-[10px] font-medium border"
              style={{
                background: 'var(--accent-soft)',
                borderColor: 'var(--border-strong)',
                color: 'var(--accent)',
              }}
            >
              {detail.category_label}
            </span>
            <h3 className="text-base font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
              {detail.label}
            </h3>
            <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              {detail.key}
            </span>
          </div>
          <p className="text-[11px] m-0 mt-0.5" style={{ color: 'var(--fg-muted)' }}>
            最新观测：{detail.as_of || '--'} · 0-LLM 规则玻璃箱解读（零自动黑箱挂股）
          </p>
        </div>

        {detail.status === 'available' ? (
          <button
            type="button"
            onClick={() => setAiConfirmOpen((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium border transition-colors motion-reduce:transition-none"
            style={{
              background: 'var(--surface-2)',
              borderColor: 'var(--border-strong)',
              color: 'var(--accent)',
            }}
          >
            <Sparkles size={13} />
            <span>按需 AI 专题点评（403 门禁）</span>
          </button>
        ) : null}
      </div>

      {detail.status !== 'available' ? (
        <div
          className="rounded-xl px-3.5 py-3 text-xs border space-y-1"
          style={{
            background: 'var(--surface-2)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--fg-secondary)',
          }}
        >
          <div className="font-semibold" style={{ color: 'var(--fg-primary)' }}>
            该外部参考标的当前暂不可用（状态：{detail.status}）
          </div>
          <p className="m-0 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            {detail.reason === 'macro_erp_table_not_synced'
              ? '沪深300 股债 ERP 面板尚未执行盘后同步，请前往「01 盘面总控 / 07 系统管理」执行一次盘后同步后查看（遵循 ADR-02 不补零、不伪造）。'
              : `原因：${detail.reason || 'QDC 原始分区缺失或未匹配到有效观测记录（遵循 ADR-02 不补零）。'}`}
          </p>
        </div>
      ) : null}

      {/* Optional User Rationale Banner (when opened from a bubble in E6) */}
      {userRationale && userRationale.trim() ? (
        <div
          className="rounded-lg px-3 py-2 text-xs border"
          style={{
            background: 'var(--accent-soft)',
            borderColor: 'var(--border-strong)',
            color: 'var(--fg-primary)',
          }}
        >
          <strong style={{ color: 'var(--accent)' }}>个人传导理由：</strong>
          <span>{userRationale}</span>
        </div>
      ) : null}

      {/* Key Metrics Strip */}
      {metricEntries.length > 0 ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2">
          {metricEntries.slice(0, 8).map(([k, v]) => (
            <div
              key={k}
              className="rounded-lg px-2.5 py-2 border"
              style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="text-[10px] truncate" style={{ color: 'var(--fg-muted)' }}>
                {k}
              </div>
              <div className="text-xs font-semibold tabular-nums truncate" style={{ color: 'var(--fg-primary)' }}>
                {String(v)}
              </div>
            </div>
          ))}
        </div>
      ) : null}

      {/* Strictly guard compact={true} (bubble drawer) to single column; non-compact uses 7:5 Bento */}
      {compact ? (
        <div className="space-y-3" data-testid="global-ref-compact-stack">
          {aiBlocks}
          {chartBlock}
          {ruleReadingBlock}
          {glassBoxBlock}
          {relatedNewsBlock}
        </div>
      ) : (
        <div className="sp-bento-12" data-testid="global-ref-bento">
          <div className="sp-col-7 space-y-3 min-w-0" data-testid="global-ref-main-col">
            {chartBlock}
            {glassBoxBlock}
          </div>
          <div className="sp-col-5 space-y-3 min-w-0" data-testid="global-ref-reading-col">
            {aiBlocks}
            {ruleReadingBlock}
            {relatedNewsBlock}
          </div>
        </div>
      )}
    </div>
  );
}
