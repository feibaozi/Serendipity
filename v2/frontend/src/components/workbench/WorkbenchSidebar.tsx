import { ChevronLeft, ChevronRight } from 'lucide-react';
import type { ArticleRecord, GraphNode, WorkbenchGraph } from '../../api/workbench';
import { FluidTabs } from '../ui';
import { nodeColor } from './layout';
import type { ImpactMark } from './semantics';
import {
  ROLE_FILTER_OPTIONS,
  purityBadgeMeta,
  type KindFilter,
  type LeftTab,
  type PolarityFilter,
  type RoleFilter,
} from './edgeSemantics';

interface WorkbenchSidebarProps {
  data: WorkbenchGraph | null;
  view: string;
  leftTab: LeftTab;
  kindFilter: KindFilter;
  roleFilter: RoleFilter;
  polarityFilter: PolarityFilter;
  filteredTreeNodes: GraphNode[];
  displaySelected: string;
  highlights: Map<string, ImpactMark>;
  articles: { records: ArticleRecord[]; total: number } | null;
  run: string;
  offset: number;
  onLeftTabChange: (next: LeftTab) => void;
  onKindFilterChange: (next: KindFilter) => void;
  onRoleFilterChange: (next: RoleFilter) => void;
  onPolarityFilterChange: (next: PolarityFilter) => void;
  onChooseNode: (id: string) => void;
  onChooseRun: (key: string) => void;
  onOffsetChange: (next: number) => void;
}

export function WorkbenchSidebar({
  data,
  view,
  leftTab,
  kindFilter,
  roleFilter,
  polarityFilter,
  filteredTreeNodes,
  displaySelected,
  highlights,
  articles,
  run,
  offset,
  onLeftTabChange,
  onKindFilterChange,
  onRoleFilterChange,
  onPolarityFilterChange,
  onChooseNode,
  onChooseRun,
  onOffsetChange,
}: WorkbenchSidebarProps) {
  return (
    <aside className="wb-panel-scroll" aria-label="对象树与已保存新闻">
      <div className="p-2.5 border-b space-y-2" style={{ borderColor: 'var(--border-subtle)' }}>
        <div className="flex items-center justify-between gap-2 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          <span>全局图谱版本</span>
          <span className="wb-pill-badge tabular">rev={data?.revision ?? '…'}</span>
        </div>
        <FluidTabs<LeftTab>
          layoutId="wb-left-tabs"
          ariaLabel="左栏视图"
          size="sm"
          value={leftTab}
          onChange={onLeftTabChange}
          options={[
            { id: 'objects', label: `对象树 (${filteredTreeNodes.length})` },
            { id: 'news', label: `新闻快照 (${articles?.total ?? '…'})` },
          ]}
        />
      </div>

      {leftTab === 'objects' ? (
        <>
          <div className="wb-filter-pills" role="group" aria-label="对象类型筛选">
            {(
              [
                ['all', '全部'],
                ['industry', '产业对象'],
                ['company', '公司终点'],
                ['structure', '结构分组'],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                className="wb-filter-pill"
                aria-pressed={kindFilter === k}
                onClick={() => onKindFilterChange(k)}
              >
                {label}
              </button>
            ))}
          </div>

          {view === 'global' && (
            <div
              className="px-2.5 pb-2 border-b space-y-1.5"
              style={{ borderColor: 'var(--border-subtle)' }}
              data-panel="wb-role-filters"
            >
              <div className="text-[10.5px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                rev=4 传导角色与极性筛选
              </div>
              <div className="flex flex-wrap gap-1" role="group" aria-label="传导角色筛选">
                {ROLE_FILTER_OPTIONS.map(([rf, label]) => (
                  <button
                    key={rf}
                    type="button"
                    className="wb-filter-pill text-[11px]"
                    data-role-filter={rf}
                    aria-pressed={roleFilter === rf}
                    onClick={() => onRoleFilterChange(rf)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap gap-1" role="group" aria-label="正负极性筛选">
                {(
                  [
                    ['all', '全部极性'],
                    ['positive', '正向 +1'],
                    ['negative', '负向 -1'],
                  ] as const
                ).map(([pf, label]) => (
                  <button
                    key={pf}
                    type="button"
                    className="wb-filter-pill text-[11px]"
                    data-polarity-filter={pf}
                    aria-pressed={polarityFilter === pf}
                    onClick={() => onPolarityFilterChange(pf)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="wb-panel-body">
            {filteredTreeNodes.length ? (
              filteredTreeNodes.map((n) => {
                const purity = purityBadgeMeta(n.exposure_tier, n.exposure_weight);
                return (
                  <button
                    key={n.id}
                    type="button"
                    className="wb-tree-btn"
                    aria-pressed={displaySelected === n.id}
                    onClick={() => onChooseNode(n.id)}
                  >
                    <span className="flex items-center justify-between gap-1.5 font-semibold w-full">
                      <span className="flex items-center gap-1.5 min-w-0">
                        <span
                          style={{
                            color: nodeColor(n, displaySelected, highlights, !!data?.article),
                          }}
                        >
                          ●
                        </span>
                        <span className="truncate">{n.name}</span>
                      </span>
                      {purity && (
                        <span
                          className="text-[10px] px-1.5 py-0.5 rounded-full shrink-0 tabular"
                          style={{ background: purity.bg, color: purity.color }}
                        >
                          {Math.round((n.exposure_weight ?? 0) * 100)}%
                        </span>
                      )}
                    </span>
                    {view === 'chain' && (
                      <small>
                        {n.layer_name || `层级 ${n.layer ?? '未记录'}`} ·{' '}
                        {n.binding_status === 'bound'
                          ? '已绑定'
                          : n.binding_status === 'structural'
                            ? '结构分组'
                            : '未绑定'}
                      </small>
                    )}
                    {data?.article && (
                      <small>{highlights.get(n.id)?.label || '无最终影响记录'}</small>
                    )}
                  </button>
                );
              })
            ) : (
              <p className="text-xs m-2" style={{ color: 'var(--fg-muted)' }}>
                无匹配标准对象
              </p>
            )}
          </div>
        </>
      ) : (
        <div className="wb-panel-body">
          <button
            type="button"
            className="wb-tree-btn"
            aria-pressed={!run}
            onClick={() => onChooseRun('')}
          >
            <span className="font-semibold">当前发布图（无新闻叠加）</span>
            <small>仅浏览标准对象拓扑关系</small>
          </button>
          {articles ? (
            articles.records.map((a) => (
              <button
                type="button"
                className="wb-tree-btn"
                key={a.run_key}
                aria-pressed={run === a.run_key}
                onClick={() => onChooseRun(a.run_key)}
              >
                <span className="font-medium leading-snug">{a.title}</span>
                <small className="tabular">
                  {a.published_at.slice(0, 10)} · 关联 {a.related_count} · 待研究 {a.unknown_count}
                </small>
              </button>
            ))
          ) : (
            <p className="text-xs m-2" style={{ color: 'var(--fg-muted)' }}>
              加载新闻快照…
            </p>
          )}
          <div className="wb-paging">
            <button
              type="button"
              className="wb-icon-btn"
              aria-label="上一页新闻"
              disabled={offset === 0}
              onClick={() => onOffsetChange(Math.max(0, offset - 20))}
            >
              <ChevronLeft size={15} />
            </button>
            <span className="tabular">
              {offset + 1} / {articles?.total ?? '…'}
            </span>
            <button
              type="button"
              className="wb-icon-btn"
              aria-label="下一页新闻"
              disabled={!articles || offset + 20 >= articles.total}
              onClick={() => onOffsetChange(offset + 20)}
            >
              <ChevronRight size={15} />
            </button>
          </div>
        </div>
      )}
    </aside>
  );
}
