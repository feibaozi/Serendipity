import { useMemo } from 'react';
import { BookOpen, Clock, ShieldAlert } from 'lucide-react';
import type { DailyResearchBrief } from '../api/client';
import { SharedImpactList } from './StandardImpactList';
import { NavigationImpactList } from './NavigationImpactList';
import { textObservationDate } from './TextObservationDate';
import { MagicCard } from './ui';

interface CitedItem {
  index: number;
  newsId: string;
  title: string;
  objectNames: string[];
  publishedAt: string;
  availableDate: string | null;
  intradayUsable: boolean;
  timeScopeNotice: string | null;
  excerpt: string;
  directions: string[];
  primaryPath: string;
}

const directionLabels: Record<string, string> = {
  positive: '正向',
  negative: '负向',
  neutral: '中性',
  uncertain: '方向未明',
};

export function DailyBriefTextEvidence({ brief }: { brief: DailyResearchBrief }) {
  const summary = brief.domain.text_impact;
  const observedDate = textObservationDate(summary.as_of);

  const citations = useMemo<CitedItem[]>(() => {
    const map = new Map<string, CitedItem>();
    for (const obj of summary.objects ?? []) {
      const objLabel = obj.object_name || obj.object_id;
      for (const item of obj.items ?? []) {
        const existing = map.get(item.news_id);
        if (existing) {
          if (!existing.objectNames.includes(objLabel)) {
            existing.objectNames.push(objLabel);
          }
          continue;
        }
        const dirs = Array.from(new Set((item.groups ?? []).map((g) => g.direction)));
        const excerptRaw = (item.source?.text || '').trim();
        const excerpt =
          excerptRaw.length > 160 ? `${excerptRaw.slice(0, 160)}…` : excerptRaw || '暂无原文摘要';
        map.set(item.news_id, {
          index: map.size + 1,
          newsId: item.news_id,
          title: item.title || item.news_id,
          objectNames: [objLabel],
          publishedAt: item.published_at || '-',
          availableDate: item.available_date ?? null,
          intradayUsable: item.intraday_usable !== false,
          timeScopeNotice: item.time_scope_notice ?? null,
          excerpt,
          directions: dirs,
          primaryPath: item.groups?.[0]?.path || '',
        });
      }
    }
    return Array.from(map.values());
  }, [summary.objects]);

  const hasEodOnly =
    Boolean(summary.has_eod_only_items) || citations.some((item) => !item.intradayUsable);

  return (
    <MagicCard as="section" className="daily-brief-text-evidence overflow-visible p-4 space-y-3" aria-label="每日文本影响">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <BookOpen size={15} style={{ color: 'var(--accent)' }} />
          <strong className="text-sm" style={{ color: 'var(--fg-primary)' }}>
            文本影响与溯源引用（Citations）
          </strong>
          <small className="text-xs tabular" style={{ color: 'var(--fg-muted)' }}>
            截至 {observedDate} · 不计入当前量化评分
          </small>
        </div>

        <span
          className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-full"
          style={{
            background: hasEodOnly ? 'var(--gold-bg)' : 'var(--accent-soft)',
            color: hasEodOnly ? 'var(--gold)' : 'var(--accent)',
          }}
        >
          <ShieldAlert size={13} />
          {summary.time_scope_notice || '仅日级/盘后研究口径，不用于盘中时序'}
        </span>
      </div>

      {/* beUI Citations Hover Popover Strip */}
      {citations.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2">
          {citations.slice(0, 8).map((cite) => {
            const firstDir = cite.directions[0];
            const dirColor =
              firstDir === 'positive'
                ? 'var(--up)'
                : firstDir === 'negative'
                  ? 'var(--down)'
                  : 'var(--accent)';
            return (
              <span className="citation-wrap" key={cite.newsId}>
                <button
                  type="button"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-semibold transition hover:border-accent"
                  style={{
                    background: 'var(--surface-2)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-primary)',
                  }}
                >
                  <span
                    className="font-mono font-bold px-1.5 py-0.5 rounded text-[11px]"
                    style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                  >
                    [{cite.index}]
                  </span>
                  <span className="max-w-[200px] truncate">{cite.title}</span>
                  {cite.availableDate && (
                    <span className="font-mono text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
                      {cite.availableDate}
                    </span>
                  )}
                </button>

                <div
                  role="tooltip"
                  className="citation-popover magic-card rounded-xl p-3.5 text-left space-y-2"
                  style={{ background: 'var(--surface-1-solid)' }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-xs font-bold leading-snug" style={{ color: 'var(--fg-primary)' }}>
                      {cite.title}
                    </div>
                    {cite.directions.length > 0 && (
                      <span
                        className="text-[11px] font-bold px-1.5 py-0.5 rounded shrink-0"
                        style={{ background: 'var(--surface-2)', color: dirColor }}
                      >
                        {cite.directions.map((d) => directionLabels[d] || d).join('/')}
                      </span>
                    )}
                  </div>

                  <p className="text-xs leading-relaxed m-0" style={{ color: 'var(--fg-secondary)' }}>
                    {cite.excerpt}
                  </p>

                  {cite.primaryPath && (
                    <div
                      className="text-[11px] px-2 py-1 rounded-md"
                      style={{ background: 'var(--surface-2)', color: 'var(--fg-muted)' }}
                    >
                      传导路径：{cite.primaryPath}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px] font-mono tabular" style={{ color: 'var(--fg-muted)' }}>
                    <span className="inline-flex items-center gap-1">
                      <Clock size={11} />
                      available_date: {cite.availableDate || cite.publishedAt}
                    </span>
                    <span>关联 {cite.objectNames.slice(0, 2).join('、')}{cite.objectNames.length > 2 ? ` 等${cite.objectNames.length}项` : ''}</span>
                  </div>

                  <div
                    className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-md"
                    style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
                  >
                    {cite.timeScopeNotice || '仅日级/盘后研究口径，不用于盘中时序'}
                  </div>
                </div>
              </span>
            );
          })}
          {citations.length > 8 && (
            <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>
              +{citations.length - 8} 条引用（展开下方对象影响查看完整明细）
            </span>
          )}
        </div>
      ) : (
        <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
          截至 {observedDate} 当前领域暂无已匹配的标准对象文本引用；仍遵循仅日级/盘后研究口径，不用于盘中时序。
        </p>
      )}

      {summary.unresolved.length > 0 && (
        <details>
          <summary className="text-xs font-semibold cursor-pointer">
            部分绑定未就绪 · {summary.unresolved.length}
          </summary>
          {summary.unresolved.map((item, index) => (
            <p className="text-xs my-1" key={index}>
              {item.domain_id} / {item.node_id || '-'} · {item.status}
            </p>
          ))}
        </details>
      )}

      <details>
        <summary className="text-xs font-semibold cursor-pointer">
          对象影响与原文抽屉 · {summary.object_count} 个标准对象（{citations.length} 篇引用新闻）
        </summary>
        <div className="standard-object-impacts mt-2">
          <NavigationImpactList objects={summary.objects} asOf={summary.as_of} />
        </div>
      </details>

      <SharedImpactList data={summary.shared} />
    </MagicCard>
  );
}
