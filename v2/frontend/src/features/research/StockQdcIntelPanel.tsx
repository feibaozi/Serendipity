import { useEffect, useMemo, useState } from 'react';
import {
  BarChart3,
  BookOpen,
  ExternalLink,
  FileText,
  Flame,
  PieChart,
  TrendingUp,
} from 'lucide-react';
import {
  fetchStockQdcIntel,
  type StockBrokerResearchItem,
  type StockEarningsForecastItem,
  type StockNewsHeatDayItem,
  type StockQdcIntelData,
  type StockRevenueSegmentItem,
} from '../../api/client';

type IntelTabKey = 'revenue' | 'announcements' | 'forecasts' | 'research' | 'news_heat';

function formatYuan(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '-';
  const abs = Math.abs(value);
  if (abs >= 1e8) return `${(value / 1e8).toFixed(2)} 亿元`;
  if (abs >= 1e4) return `${(value / 1e4).toFixed(2)} 万元`;
  return `${value.toFixed(0)} 元`;
}

function formatPct(ratio: number | null | undefined, alreadyPercent = false): string {
  if (ratio == null || !Number.isFinite(ratio)) return '-';
  const val = alreadyPercent ? ratio : ratio * 100;
  return `${val.toFixed(1)}%`;
}

function fulfillmentBadge(item: StockEarningsForecastItem): { label: string; bg: string; color: string } {
  const st = (item.status || '').toLowerCase();
  if (st === 'above' || (item.within_range === false && (item.gap_pct ?? 0) > 0)) {
    return { label: '超预期', bg: 'rgba(16, 185, 129, 0.16)', color: 'var(--up)' };
  }
  if (st === 'within' || item.within_range === true) {
    return { label: '区间内兑现', bg: 'rgba(59, 130, 246, 0.16)', color: 'var(--accent)' };
  }
  if (st === 'below' || (item.within_range === false && (item.gap_pct ?? 0) < 0)) {
    return { label: '低于下限', bg: 'rgba(239, 68, 68, 0.16)', color: 'var(--down)' };
  }
  return { label: '待财报验证', bg: 'rgba(148, 163, 184, 0.15)', color: 'var(--fg-secondary)' };
}

function ratingChangeText(raw: string | null | undefined): string {
  if (!raw) return '-';
  const map: Record<string, string> = {
    '1': '首次',
    '2': '调高',
    '3': '维持',
    '4': '调低',
  };
  return map[raw] ?? raw;
}

function RevenueSegmentsSvgSection({
  segments,
  reportDate,
}: {
  segments: StockRevenueSegmentItem[];
  reportDate: string | null;
}) {
  const grouped = useMemo(() => {
    const map = new Map<string, StockRevenueSegmentItem[]>();
    for (const seg of segments) {
      const cat = seg.category_type || '主营构成';
      const arr = map.get(cat) ?? [];
      arr.push(seg);
      map.set(cat, arr);
    }
    return Array.from(map.entries());
  }, [segments]);

  if (!segments.length) {
    return <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>暂无 QDC 分产品/分行业主营构成数据。</p>;
  }

  return (
    <div className="space-y-3" data-qdc-intel-section="revenue_segments">
      <div className="flex items-center justify-between text-xs" style={{ color: 'var(--fg-muted)' }}>
        <span>最新报告期：<strong style={{ color: 'var(--fg-primary)' }}>{reportDate ?? '-'}</strong></span>
        <span>纯 SVG 水平占比条 · 局部缺失保持空白不填 0</span>
      </div>
      {grouped.map(([categoryType, rows]) => (
        <div key={categoryType} className="space-y-2">
          <div className="text-xs font-semibold" style={{ color: 'var(--fg-secondary)' }}>
            {categoryType}
          </div>
          <div className="space-y-2">
            {rows.slice(0, 12).map((row, idx) => {
              const ratioPct = row.revenue_ratio != null && Number.isFinite(row.revenue_ratio)
                ? Math.max(0, Math.min(100, row.revenue_ratio * 100))
                : 0;
              const barColors = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#06b6d4', '#ec4899'];
              const barFill = barColors[idx % barColors.length];
              return (
                <div
                  key={`${categoryType}:${row.main_business_composition}:${idx}`}
                  className="rounded-lg border p-2.5 text-xs space-y-1.5"
                  style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                >
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <strong style={{ color: 'var(--fg-primary)' }}>{row.main_business_composition}</strong>
                    <div className="flex items-center gap-3 tabular" style={{ color: 'var(--fg-secondary)' }}>
                      <span>营收 {formatYuan(row.operating_revenue)}</span>
                      <span>占比 <strong>{formatPct(row.revenue_ratio)}</strong></span>
                      <span>毛利率 <strong style={{ color: (row.gross_margin ?? 0) >= 0.35 ? 'var(--up)' : 'var(--fg-primary)' }}>{formatPct(row.gross_margin)}</strong></span>
                      <span>利润占比 {formatPct(row.profit_ratio)}</span>
                    </div>
                  </div>
                  <svg
                    viewBox="0 0 100 6"
                    preserveAspectRatio="none"
                    className="w-full h-2 rounded-full overflow-hidden block"
                    role="img"
                    aria-label={`${row.main_business_composition} 营收占比 ${formatPct(row.revenue_ratio)}`}
                  >
                    <rect x="0" y="0" width="100" height="6" rx="3" fill="var(--border-subtle)" opacity="0.5" />
                    <rect x="0" y="0" width={ratioPct} height="6" rx="3" fill={barFill} />
                  </svg>
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}

function NewsHeatSvgChart({ series }: { series: StockNewsHeatDayItem[] }) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (!series.length) {
    return <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>近 30 个交易日暂无个股新闻声量观测记录。</p>;
  }

  const maxNews = Math.max(1, ...series.map((d) => Number(d.news_cnt ?? 0)));
  const totalNews = series.reduce((acc, d) => acc + Number(d.news_cnt ?? 0), 0);
  const totalRisk = series.reduce((acc, d) => acc + Number(d.risk_cnt ?? 0), 0);
  const totalPolicy = series.reduce((acc, d) => acc + Number(d.policy_cnt ?? 0), 0);
  const activePoint = hoverIdx != null ? series[hoverIdx] : series[series.length - 1];

  const width = 620;
  const height = 160;
  const padLeft = 28;
  const padRight = 10;
  const padTop = 14;
  const padBottom = 26;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;
  const step = plotW / Math.max(1, series.length);
  const barW = Math.max(4, Math.min(14, step * 0.65));

  return (
    <div className="space-y-2.5" data-qdc-intel-section="news_heat_30d">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-3 tabular" style={{ color: 'var(--fg-secondary)' }}>
          <span>近 {series.length} 日累计声量 <strong style={{ color: 'var(--fg-primary)' }}>{totalNews}</strong></span>
          <span>风险脉冲 <strong style={{ color: totalRisk > 0 ? 'var(--down)' : 'var(--fg-primary)' }}>{totalRisk}</strong></span>
          <span>政策提及 <strong style={{ color: 'var(--accent)' }}>{totalPolicy}</strong></span>
        </div>
        {activePoint && (
          <span className="tabular text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            {activePoint.trade_date} · 声量 {activePoint.news_cnt ?? '-'} / 新颖 {activePoint.novel_cnt ?? '-'} / 标题命中 {activePoint.title_hit_cnt ?? '-'} / 风险 {activePoint.risk_cnt ?? '-'} / 政策 {activePoint.policy_cnt ?? '-'}
          </span>
        )}
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-44 rounded-xl border block"
        style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
        role="img"
        aria-label="近30个交易日个股新闻声量与风险脉冲柱状图"
      >
        {[0, 0.5, 1].map((frac) => {
          const y = padTop + plotH * (1 - frac);
          const tickVal = Math.round(maxNews * frac);
          return (
            <g key={frac}>
              <line
                x1={padLeft}
                x2={width - padRight}
                y1={y}
                y2={y}
                stroke="var(--border-subtle)"
                strokeDasharray="3 3"
                strokeWidth="0.8"
              />
              <text
                x={padLeft - 4}
                y={y + 3}
                textAnchor="end"
                fontSize="9"
                fill="var(--fg-muted)"
              >
                {tickVal}
              </text>
            </g>
          );
        })}

        {series.map((d, idx) => {
          const newsCnt = Number(d.news_cnt ?? 0);
          const riskCnt = Number(d.risk_cnt ?? 0);
          const policyCnt = Number(d.policy_cnt ?? 0);
          const h = (newsCnt / maxNews) * plotH;
          const x = padLeft + idx * step + (step - barW) / 2;
          const y = padTop + plotH - h;
          const riskH = riskCnt > 0 ? Math.max(3, (riskCnt / maxNews) * plotH) : 0;
          const isHovered = hoverIdx === idx;
          return (
            <g
              key={d.trade_date}
              onMouseEnter={() => setHoverIdx(idx)}
              onMouseLeave={() => setHoverIdx(null)}
              className="cursor-pointer"
            >
              <rect
                x={x}
                y={y}
                width={barW}
                height={Math.max(1, h)}
                rx="2"
                fill={policyCnt > 0 ? 'var(--accent)' : 'var(--up)'}
                opacity={isHovered ? 1 : 0.72}
              />
              {riskH > 0 && (
                <rect
                  x={x}
                  y={padTop + plotH - riskH}
                  width={barW}
                  height={riskH}
                  rx="2"
                  fill="var(--down)"
                />
              )}
              {(idx === 0 || idx === series.length - 1 || (idx % 7 === 0 && series.length - 1 - idx >= 4)) && (
                <text
                  x={x + barW / 2}
                  y={height - 8}
                  textAnchor="middle"
                  fontSize="9"
                  fill="var(--fg-muted)"
                >
                  {d.trade_date.slice(5)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export interface StockQdcIntelPanelProps {
  symbol: string;
}

export default function StockQdcIntelPanel({ symbol }: StockQdcIntelPanelProps) {
  const [data, setData] = useState<StockQdcIntelData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<IntelTabKey>('revenue');

  useEffect(() => {
    const clean = symbol.trim();
    if (!clean) {
      setData(null);
      setError(null);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    fetchStockQdcIntel(clean)
      .then((resp) => {
        if (!active) return;
        if (!resp.ok || !resp.data) {
          throw new Error(resp.error || '读取 QDC 4 维个股深度情报失败');
        }
        setData(resp.data);
      })
      .catch((err: Error) => {
        if (!active) return;
        setError(err.message);
        setData(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [symbol]);

  const consensusEps = useMemo(() => {
    const items: StockBrokerResearchItem[] = data?.broker_research ?? [];
    const avg = (picker: (r: StockBrokerResearchItem) => number | null): string => {
      const vals = items.map(picker).filter((v): v is number => v != null && Number.isFinite(v));
      if (!vals.length) return '-';
      const sum = vals.reduce((a, b) => a + b, 0);
      return (sum / vals.length).toFixed(2);
    };
    return {
      y1: avg((r) => r.eps_y1),
      y2: avg((r) => r.eps_y2),
      y3: avg((r) => r.eps_y3),
    };
  }, [data]);

  if (!symbol.trim()) return null;

  const tabs: Array<{ key: IntelTabKey; label: string; count: number; icon: typeof PieChart }> = [
    { key: 'revenue', label: '主营构成', count: data?.counts.revenue_segments ?? 0, icon: PieChart },
    { key: 'announcements', label: '实时公告', count: data?.counts.announcements ?? 0, icon: FileText },
    { key: 'forecasts', label: '业绩预告与兑现', count: data?.counts.earnings_forecasts ?? 0, icon: TrendingUp },
    { key: 'research', label: '卖方研报', count: data?.counts.broker_research ?? 0, icon: BookOpen },
    { key: 'news_heat', label: '30日新闻声量', count: data?.counts.news_heat_30d ?? 0, icon: Flame },
  ];

  return (
    <article
      className="panel"
      data-panel="stock-qdc-intel-panel"
      aria-label="QDC 4 维免费深度情报"
    >
      <div className="panel-title split">
        <span className="inline-flex items-center gap-2">
          <BarChart3 size={18} />
          <h2>QDC 个股深度情报（4 维免费富矿）</h2>
        </span>
        <span className="panel-title-note">
          ADR-05 零量化加减分 · 0 LLM · 只读 Parquet
        </span>
      </div>

      <div className="flex flex-wrap gap-1.5 mt-2 mb-3" role="tablist" aria-label="QDC 个股深度情报子页签">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={active}
              data-intel-tab={tab.key}
              onClick={() => setActiveTab(tab.key)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition cursor-pointer"
              style={{
                background: active ? 'var(--accent)' : 'var(--surface-2)',
                color: active ? '#ffffff' : 'var(--fg-secondary)',
                borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
              }}
            >
              <Icon size={13} />
              <span>{tab.label}</span>
              <span className="tabular opacity-85">({tab.count})</span>
            </button>
          );
        })}
      </div>

      {loading && (
        <p className="text-xs my-3" style={{ color: 'var(--fg-muted)' }}>
          正在通过 PyArrow 谓词下推按需聚合 QDC 本地 Parquet 富矿…
        </p>
      )}
      {error && <p className="quality-error text-xs my-2">{error}</p>}

      {!loading && !error && data && (
        <div className="space-y-3">
          {!data.qdc_root_available && (
            <p className="text-xs m-0" style={{ color: 'var(--gold)' }}>
              未检测到本地 QDCData 根目录，当前已优雅降级返回空列表。
            </p>
          )}

          {activeTab === 'revenue' && (
            <RevenueSegmentsSvgSection
              segments={data.revenue_segments}
              reportDate={data.latest_revenue_report_date}
            />
          )}

          {activeTab === 'announcements' && (
            <div className="space-y-2" data-qdc-intel-section="announcements">
              {data.announcements.length > 0 ? (
                data.announcements.map((ann) => (
                  <div
                    key={ann.ann_id}
                    className="rounded-lg border px-3 py-2 text-xs flex items-start justify-between gap-3"
                    style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="font-medium leading-snug" style={{ color: 'var(--fg-primary)' }}>
                        {ann.title}
                      </div>
                      <div className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
                        {ann.disclosure_time ?? '-'} {ann.category ? `· 分类 ${ann.category}` : ''}
                      </div>
                    </div>
                    {ann.pdf_url && (
                      <a
                        href={ann.pdf_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 shrink-0 px-2 py-1 rounded border text-[11px]"
                        style={{
                          borderColor: 'var(--border-subtle)',
                          color: 'var(--accent)',
                          background: 'var(--surface-1)',
                        }}
                      >
                        <span>PDF</span>
                        <ExternalLink size={11} />
                      </a>
                    )}
                  </div>
                ))
              ) : (
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>暂无 CNInfo 实时公告记录。</p>
              )}
            </div>
          )}

          {activeTab === 'forecasts' && (
            <div className="space-y-2" data-qdc-intel-section="earnings_forecasts">
              {data.earnings_forecasts.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs border-collapse tabular">
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--fg-muted)' }}>
                        <th className="text-left py-1.5 pr-2">报告期</th>
                        <th className="text-left py-1.5 pr-2">预告类型</th>
                        <th className="text-right py-1.5 pr-2">预告净利区间</th>
                        <th className="text-right py-1.5 pr-2">同比区间</th>
                        <th className="text-right py-1.5 pr-2">实际净利</th>
                        <th className="text-right py-1.5 pr-2">兑现偏差</th>
                        <th className="text-left py-1.5">兑现判定</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.earnings_forecasts.map((ef, idx) => {
                        const badge = fulfillmentBadge(ef);
                        return (
                          <tr
                            key={`${ef.event_id ?? ef.report_period ?? idx}`}
                            style={{ borderBottom: '1px solid var(--border-subtle)' }}
                          >
                            <td className="py-2 pr-2 font-medium" style={{ color: 'var(--fg-primary)' }}>
                              {ef.report_period ?? '-'}
                            </td>
                            <td className="py-2 pr-2" style={{ color: 'var(--fg-secondary)' }}>
                              {ef.forecast_type ?? '-'}
                            </td>
                            <td className="py-2 pr-2 text-right" style={{ color: 'var(--fg-secondary)' }}>
                              {formatYuan(ef.np_low)} ~ {formatYuan(ef.np_high)}
                            </td>
                            <td className="py-2 pr-2 text-right" style={{ color: 'var(--fg-secondary)' }}>
                              {ef.yoy_low != null || ef.yoy_high != null
                                ? `${formatPct(ef.yoy_low, true)} ~ ${formatPct(ef.yoy_high, true)}`
                                : '-'}
                            </td>
                            <td className="py-2 pr-2 text-right font-medium" style={{ color: 'var(--fg-primary)' }}>
                              {formatYuan(ef.actual_np)}
                            </td>
                            <td className="py-2 pr-2 text-right" style={{ color: (ef.gap_pct ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}>
                              {ef.gap_pct != null ? `${ef.gap_pct >= 0 ? '+' : ''}${(ef.gap_pct * 100).toFixed(1)}%` : '-'}
                            </td>
                            <td className="py-2">
                              <span
                                className="px-2 py-0.5 rounded-full text-[11px] font-medium"
                                style={{ background: badge.bg, color: badge.color }}
                              >
                                {badge.label}
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>暂无历史业绩预告与兑现记录。</p>
              )}
            </div>
          )}

          {activeTab === 'research' && (
            <div className="space-y-2.5" data-qdc-intel-section="broker_research">
              {data.broker_research.length > 0 ? (
                <>
                  <div
                    className="rounded-lg border px-3 py-2 text-xs flex flex-wrap gap-4 tabular"
                    style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-secondary)' }}
                  >
                    <span>近 {data.broker_research.length} 篇卖方均值预期：</span>
                    <span>EPS Y1 <strong style={{ color: 'var(--fg-primary)' }}>{consensusEps.y1}</strong></span>
                    <span>EPS Y2 <strong style={{ color: 'var(--fg-primary)' }}>{consensusEps.y2}</strong></span>
                    <span>EPS Y3 <strong style={{ color: 'var(--fg-primary)' }}>{consensusEps.y3}</strong></span>
                  </div>
                  <div className="space-y-1.5">
                    {data.broker_research.map((br, idx) => (
                      <div
                        key={`${br.info_code ?? idx}`}
                        className="rounded-lg border px-3 py-2 text-xs space-y-1"
                        style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <strong className="leading-snug" style={{ color: 'var(--fg-primary)' }}>
                            {br.title}
                          </strong>
                          <span
                            className="shrink-0 px-2 py-0.5 rounded-full text-[11px] font-medium"
                            style={{ background: 'rgba(59, 130, 246, 0.14)', color: 'var(--accent)' }}
                          >
                            {br.rating ?? '-'} · {ratingChangeText(br.rating_change)}
                          </span>
                        </div>
                        <div className="flex flex-wrap gap-3 text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
                          <span>{br.publish_date ?? '-'}</span>
                          <span>{br.org ?? '-'}</span>
                          {br.researcher && <span>{br.researcher}</span>}
                          <span>
                            EPS: {br.eps_y1 ?? '-'} / {br.eps_y2 ?? '-'} / {br.eps_y3 ?? '-'}
                          </span>
                          {(br.aim_price_low != null || br.aim_price_high != null) && (
                            <span>
                              目标价: {br.aim_price_low ?? '-'} ~ {br.aim_price_high ?? '-'}
                            </span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>暂无卖方研报记录。</p>
              )}
            </div>
          )}

          {activeTab === 'news_heat' && <NewsHeatSvgChart series={data.news_heat_30d} />}

          <p className="text-[11px] m-0 pt-1" style={{ color: 'var(--fg-muted)' }}>
            {data.adr_notice}
          </p>
        </div>
      )}
    </article>
  );
}
