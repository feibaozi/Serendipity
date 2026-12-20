import { Activity, BarChart3, Layers, RefreshCw, ShieldCheck } from 'lucide-react';
import type {
  ChainOpportunity,
  DomainListItem,
  ResearchComparisonData,
  ResearchComparisonMatrixData,
  ResearchDomainComparisonData,
  ResearchEventComparisonData,
  ResearchEventSummary,
  ResearchObservationPointsData,
  ResearchRecognitionComparisonData,
  ResearchSampleReadiness,
  ResearchSimilarCasesData,
  ResearchStabilitySummary,
} from '../../api/client';
import { Accordion, AccordionItem } from '../../components/ui';
import type { ResearchFilterState } from '../shell/navigation';
import { formatReturnPct, returnColor } from './researchFormatters';

export interface ResearchDeepDiagnosticsProps {
  readiness?: ResearchSampleReadiness | null;
  readinessLoading?: boolean;
  readinessError?: string | null;
  onRefreshReadiness?: () => void;
  events: ResearchEventSummary[];
  domains: DomainListItem[];
  comparison: ResearchComparisonData | null;
  domainComparison: ResearchDomainComparisonData | null;
  recognitionComparison: ResearchRecognitionComparisonData | null;
  matrix: ResearchComparisonMatrixData | null;
  eventComparison: ResearchEventComparisonData | null;
  stability: ResearchStabilitySummary | null;
  similarCases?: ResearchSimilarCasesData | null;
  observationPoints?: ResearchObservationPointsData | null;
  filters: ResearchFilterState;
  chainNodes?: ChainOpportunity[];
  onChangeFilters: (patch: Partial<ResearchFilterState>) => void;
  onSelectEvent: (eventId: string) => void;
  defaultOpenIds?: string[];
}

export default function ResearchDeepDiagnostics({
  readiness,
  readinessLoading,
  readinessError,
  onRefreshReadiness,
  events,
  domains,
  comparison,
  domainComparison,
  recognitionComparison,
  matrix,
  eventComparison,
  stability,
  similarCases,
  observationPoints,
  filters,
  onChangeFilters,
  onSelectEvent,
  defaultOpenIds = [],
}: ResearchDeepDiagnosticsProps) {
  const domainRows = domainComparison?.rows ?? [];
  const matrixRows = matrix?.rows ?? [];
  const recognitionRows = recognitionComparison?.modes ?? [];
  const eventGroups = eventComparison?.groups ?? [];
  const stabilityHorizonDays = stability?.horizons ?? [];
  const stabilityHorizonMap = stability?.horizon_summary ?? {};

  return (
    <section
      className="space-y-3"
      data-panel="research-deep-diagnostics"
      aria-label="学术深度诊断与横向比较矩阵"
    >
      <Accordion
        type="multiple"
        defaultValue={defaultOpenIds}
        persistKey="serendipity.research.diag.v1"
        ariaLabel="研究跟踪学术深度诊断手风琴"
      >
        <AccordionItem
          id="sample-readiness"
          title="样本就绪度与覆盖度诊断"
          subtitle="汇总研究样本跨度、已结算覆盖率与分领域样本进度（默认收纳）"
          icon={<ShieldCheck size={16} />}
          badge={
            readiness ? (
              <span className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
                事件 {readiness.event_count ?? events.length} · 就绪 {readiness.status}
              </span>
            ) : undefined
          }
          headerActions={
            onRefreshReadiness ? (
              <button
                type="button"
                className="quiet-button"
                disabled={readinessLoading}
                onClick={(e) => {
                  e.stopPropagation();
                  onRefreshReadiness();
                }}
              >
                <RefreshCw size={12} className={readinessLoading ? 'animate-spin' : ''} />
                <span>刷新</span>
              </button>
            ) : undefined
          }
        >
          <div className="space-y-2.5 text-xs">
            {readinessError && <p className="quality-error m-0">{readinessError}</p>}
            {readiness ? (
              <>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-2 tabular">
                  <div className="rounded-lg border p-2.5" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
                    <div style={{ color: 'var(--fg-muted)' }}>研究事件总数</div>
                    <strong className="text-sm">{readiness.event_count ?? events.length}</strong>
                  </div>
                  <div className="rounded-lg border p-2.5" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
                    <div style={{ color: 'var(--fg-muted)' }}>覆盖领域数</div>
                    <strong className="text-sm">{readiness.domain_count ?? 0}</strong>
                  </div>
                  <div className="rounded-lg border p-2.5" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
                    <div style={{ color: 'var(--fg-muted)' }}>样本时间跨度</div>
                    <strong className="text-sm">{readiness.span_days ?? 0} 天</strong>
                  </div>
                  <div className="rounded-lg border p-2.5" style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}>
                    <div style={{ color: 'var(--fg-muted)' }}>当前阶段判定</div>
                    <strong className="text-sm">{readiness.phase_d_label || readiness.status || 'partial'}</strong>
                  </div>
                </div>
                {(readiness.domain_readiness ?? []).length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs border-collapse tabular">
                      <thead>
                        <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--fg-muted)' }}>
                          <th className="text-left py-1.5">领域</th>
                          <th className="text-right py-1.5">事件数</th>
                          <th className="text-right py-1.5">T+5/10/20 已结算</th>
                          <th className="text-left py-1.5 pl-3">状态</th>
                        </tr>
                      </thead>
                      <tbody>
                        {readiness.domain_readiness.map((d) => {
                          const h5 = d.horizons.find((h) => h.horizon_days === 5)?.settled_event_count ?? 0;
                          const h10 = d.horizons.find((h) => h.horizon_days === 10)?.settled_event_count ?? 0;
                          const h20 = d.horizons.find((h) => h.horizon_days === 20)?.settled_event_count ?? 0;
                          return (
                            <tr key={d.domain_id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                              <td className="py-1.5">{d.domain_id}</td>
                              <td className="py-1.5 text-right">{d.event_count}</td>
                              <td className="py-1.5 text-right">{h5} / {h10} / {h20}</td>
                              <td className="py-1.5 pl-3" style={{ color: 'var(--fg-muted)' }}>{d.status}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            ) : (
              <p className="m-0" style={{ color: 'var(--fg-muted)' }}>
                暂无样本就绪度报告；累积 3 笔以上不同日期的已结算研究假设后将自动亮起统计进度。
              </p>
            )}
          </div>
        </AccordionItem>

        <AccordionItem
          id="cross-comparison-matrix"
          title="跨领域、识别时机与周期横向比较矩阵"
          subtitle="按领域、动作标签与 T+5/10/20 周期对比平均收益与胜率"
          icon={<BarChart3 size={16} />}
        >
          <div className="space-y-3 text-xs">
            <div className="flex flex-wrap items-end gap-2">
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>筛选领域</span>
                <select
                  value={filters.domainId}
                  onChange={(e) => onChangeFilters({ domainId: e.target.value })}
                  className="rounded border px-2 py-1"
                >
                  <option value="">全部领域</option>
                  {domains.map((d) => (
                    <option key={d.domain_id} value={d.domain_id}>
                      {d.name || d.domain_id}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>对比周期</span>
                <select
                  value={String(filters.horizonDays)}
                  onChange={(e) => onChangeFilters({ horizonDays: Number(e.target.value) || 5 })}
                  className="rounded border px-2 py-1"
                >
                  <option value="5">T+5</option>
                  <option value="10">T+10</option>
                  <option value="20">T+20</option>
                </select>
              </label>
            </div>

            {comparison?.overall?.research && (
              <div className="flex flex-wrap gap-4 tabular" style={{ color: 'var(--fg-secondary)' }}>
                <span>对比事件 <strong>{comparison.event_count ?? 0}</strong></span>
                <span>
                  平均收益{' '}
                  <strong style={{ color: returnColor(comparison.overall.research.average_basket_return_pct) }}>
                    {formatReturnPct(comparison.overall.research.average_basket_return_pct)}
                  </strong>
                </span>
                <span>
                  超额胜率{' '}
                  <strong>
                    {comparison.overall.research.benchmark_win_rate_pct != null
                      ? `${Number(comparison.overall.research.benchmark_win_rate_pct).toFixed(1)}%`
                      : '-'}
                  </strong>
                </span>
              </div>
            )}

            {domainRows.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-xs border-collapse tabular">
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--fg-muted)' }}>
                      <th className="text-left py-1.5">领域</th>
                      <th className="text-right py-1.5">已结算数</th>
                      <th className="text-right py-1.5">平均收益</th>
                      <th className="text-right py-1.5">超额胜率</th>
                    </tr>
                  </thead>
                  <tbody>
                    {domainRows.map((row) => (
                      <tr key={row.domain_id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                        <td className="py-1.5">{row.domain_name || row.domain_id}</td>
                        <td className="py-1.5 text-right">{row.metrics.settled_event_count ?? 0}</td>
                        <td className="py-1.5 text-right" style={{ color: returnColor(row.metrics.average_basket_return_pct) }}>
                          {formatReturnPct(row.metrics.average_basket_return_pct)}
                        </td>
                        <td className="py-1.5 text-right">
                          {row.metrics.benchmark_win_rate_pct != null
                            ? `${Number(row.metrics.benchmark_win_rate_pct).toFixed(1)}%`
                            : '-'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {matrixRows.length > 0 && (
              <div className="space-y-1">
                <strong style={{ color: 'var(--fg-secondary)' }}>多周期矩阵（{matrixRows.length} 组）</strong>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  {matrixRows.slice(0, 6).map((row) => (
                    <div
                      key={row.key}
                      className="rounded-lg border p-2 tabular"
                      style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                    >
                      <div className="font-medium">{row.theme_name || row.theme_id || row.key}</div>
                      <div style={{ color: 'var(--fg-muted)' }}>
                        T+5 {formatReturnPct(row.horizons['5']?.research?.average_basket_return_pct)} · T+20 {formatReturnPct(row.horizons['20']?.research?.average_basket_return_pct)}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {recognitionRows.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {recognitionRows.map((mode) => (
                  <span
                    key={mode.mode}
                    className="px-2.5 py-1 rounded-lg border tabular"
                    style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                  >
                    识别时机 {mode.label || mode.mode}：事件 {mode.event_count} · T+5 均收 {formatReturnPct(mode.horizons['5']?.average_basket_return_pct)}
                  </span>
                ))}
              </div>
            )}

            {eventGroups.length > 0 && (
              <div className="space-y-1">
                <strong style={{ color: 'var(--fg-secondary)' }}>事件分组（{eventGroups.length}）</strong>
                <div className="flex flex-wrap gap-1.5">
                  {eventGroups.slice(0, 8).map((g) => (
                    <span
                      key={g.key}
                      className="px-2 py-0.5 rounded border tabular"
                      style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                    >
                      {g.theme_name || g.theme_id || g.key}: {g.event_count} 笔
                    </span>
                  ))}
                </div>
              </div>
            )}

            {!domainRows.length && !matrixRows.length && !recognitionRows.length && (
              <p className="m-0" style={{ color: 'var(--fg-muted)' }}>
                当前筛选条件下暂无足够已结算对比样本。
              </p>
            )}
          </div>
        </AccordionItem>

        <AccordionItem
          id="stability-and-cost-sensitivity"
          title="稳健性、成本敏感度与统计推断"
          subtitle="跨档位交易成本（0/10/20/30 bps）与 Bootstrap/胜率稳健性检验"
          icon={<Activity size={16} />}
        >
          <div className="space-y-3 text-xs">
            {stabilityHorizonDays.length > 0 ? (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2 tabular">
                {stabilityHorizonDays.map((day) => {
                  const h = stabilityHorizonMap[String(day)];
                  return (
                    <div
                      key={day}
                      className="rounded-lg border p-2.5 space-y-1"
                      style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                    >
                      <div className="font-semibold">T+{day} 稳健性</div>
                      <div>已结算样本：{h?.settled_event_count ?? 0}</div>
                      <div>
                        平均超额：
                        <strong style={{ color: returnColor(h?.average_excess_return_pct) }}>
                          {formatReturnPct(h?.average_excess_return_pct)}
                        </strong>
                      </div>
                      <div style={{ color: 'var(--fg-muted)' }}>
                        状态：{h?.status || stability?.label || '样本积累中'}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="m-0" style={{ color: 'var(--fg-muted)' }}>
                稳健性与统计推断矩阵将在多笔假设完成 T+5/10/20 结算后自动激活。
              </p>
            )}
            {stability?.conclusion_readiness?.reason && (
              <p className="m-0" style={{ color: 'var(--fg-secondary)' }}>
                结论就绪度：{stability.conclusion_readiness.status} — {stability.conclusion_readiness.reason}
              </p>
            )}
          </div>
        </AccordionItem>

        <AccordionItem
          id="similar-cases-and-observations"
          title="相似历史案例与观察点参考"
          subtitle="同领域/同篮子历史案例对照及结构化复盘检查点"
          icon={<Layers size={16} />}
        >
          <div className="space-y-2.5 text-xs">
            {(similarCases?.cases ?? []).length > 0 ? (
              <div className="space-y-1.5">
                {similarCases?.cases.map((c) => (
                  <button
                    key={c.research_event_id}
                    type="button"
                    onClick={() => onSelectEvent(c.research_event_id)}
                    className="w-full text-left rounded-lg border px-3 py-2 cursor-pointer flex items-center justify-between gap-2"
                    style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
                  >
                    <span>{c.theme_name || c.theme_id || c.research_event_id} ({c.event_date})</span>
                    <span className="tabular" style={{ color: 'var(--fg-muted)' }}>相似度 {c.similarity_score}</span>
                  </button>
                ))}
              </div>
            ) : (
              <p className="m-0" style={{ color: 'var(--fg-muted)' }}>暂无匹配的历史相似案例。</p>
            )}
            {(observationPoints?.points ?? []).length > 0 && (
              <ul className="m-0 pl-4 space-y-1" style={{ color: 'var(--fg-secondary)' }}>
                {observationPoints?.points.map((pt) => (
                  <li key={pt.point_id}>
                    <strong>{pt.label}</strong>：{pt.reason}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </AccordionItem>
      </Accordion>
    </section>
  );
}
