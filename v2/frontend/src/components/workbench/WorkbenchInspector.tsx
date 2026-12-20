import {
  ArrowDownRight,
  ArrowUpRight,
  FlaskConical,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import type { GraphEdge, GraphNode, WorkbenchGraph } from '../../api/workbench';
import type { Trace } from './WorkflowView';
import { MagicCard, ResearchActionBar } from '../ui';
import { directionNames, type ImpactMark } from './semantics';
import {
  edgeRoleMeta,
  lagLabel,
  polarityBadgeText,
  purityBadgeMeta,
} from './edgeSemantics';

interface WorkbenchInspectorProps {
  data: WorkbenchGraph | null;
  view: string;
  domain: string;
  node: GraphNode | undefined;
  scopeNodes: GraphNode[];
  upstreamEdges: GraphEdge[];
  downstreamEdges: GraphEdge[];
  selected: string;
  taskKey: string;
  trace: Trace | null;
  marks: Map<string, ImpactMark>;
  showArticleExcerpt: boolean;
  onToggleArticleExcerpt: () => void;
  onChooseNode: (id: string) => void;
  onClearSelection: () => void;
  onSelectDomain: (domainId: string) => void;
}

function EdgeRoleBadgesRow({ edge }: { edge: GraphEdge }) {
  const roleMeta = edgeRoleMeta(edge.role_type);
  const pol = polarityBadgeText(edge.polarity);
  const lag = lagLabel(edge.lag);
  if (!roleMeta && !pol && !lag) return null;
  return (
    <div className="flex flex-wrap items-center gap-1 mt-1">
      {roleMeta && (
        <span
          className="text-[10.5px] font-semibold px-1.5 py-0.5 rounded-full"
          data-edge-role-badge={edge.role_type ?? ''}
          style={{ background: roleMeta.bg, color: roleMeta.color }}
        >
          {roleMeta.label}
        </span>
      )}
      {pol && (
        <span
          className="text-[10.5px] font-semibold px-1.5 py-0.5 rounded-full tabular"
          style={{
            background:
              (edge.polarity ?? 0) > 0
                ? 'rgba(16, 185, 129, 0.14)'
                : (edge.polarity ?? 0) < 0
                  ? 'rgba(249, 115, 22, 0.14)'
                  : 'var(--surface-2)',
            color:
              (edge.polarity ?? 0) > 0
                ? '#10b981'
                : (edge.polarity ?? 0) < 0
                  ? '#f97316'
                  : 'var(--fg-muted)',
          }}
        >
          {pol}
        </span>
      )}
      {lag && (
        <span
          className="text-[10.5px] px-1.5 py-0.5 rounded-full"
          style={{ background: 'var(--surface-2)', color: 'var(--fg-secondary)' }}
        >
          时滞：{lag}
        </span>
      )}
    </div>
  );
}

export function WorkbenchInspector({
  data,
  view,
  domain,
  node,
  scopeNodes,
  upstreamEdges,
  downstreamEdges,
  selected,
  taskKey,
  trace,
  marks,
  showArticleExcerpt,
  onToggleArticleExcerpt,
  onChooseNode,
  onClearSelection,
  onSelectDomain,
}: WorkbenchInspectorProps) {
  const task = trace?.tasks.items.find((t) => t.task_key === taskKey);
  const impact = data?.article?.objects.find((o) => o.object_id === selected);
  const purity = node ? purityBadgeMeta(node.exposure_tier, node.exposure_weight) : null;

  const prefillResearchUrl = node
    ? `/?${new URLSearchParams({
        tool: 'research-lab',
        prefill_title: `${node.name} 产业链传导与量化核查`,
        prefill_prompt: `请基于 QDC 发布数据与标准对象图谱上下文，核查「${node.name}」（${node.object_id || node.id}，领域：${domain || '全局'}）的上下游传导特征与历史走势表现，先核查数据覆盖边界再提交 submit_plan。`,
        prefill_source: 'visual-workbench',
      })}`
    : '/?tool=research-lab';

  return (
    <aside className="wb-panel-scroll" aria-label="对象详情面板" data-panel="workbench-details">
      <div className="wb-panel-body space-y-3">
        {!node ? (
          <MagicCard className="rounded-2xl p-4 space-y-2">
            <div className="flex items-center gap-2">
              <Sparkles size={16} style={{ color: 'var(--accent)' }} />
              <strong className="text-sm">选择标准对象以查看详情</strong>
            </div>
            <p className="text-xs leading-relaxed m-0" style={{ color: 'var(--fg-secondary)' }}>
              点击画布节点或左侧对象树条目，即可查看该对象的标准定义、M2 业务纯度暴露、rev=4 上下游传导角色与时滞，以及盘后新闻 Citations。
            </p>
          </MagicCard>
        ) : (
          <>
            <MagicCard className="rounded-2xl p-4 space-y-2.5" data-card="object-profile">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="wb-pill-badge">
                      {node.kind === 'company'
                        ? '公司终点'
                        : node.kind === 'structure'
                          ? '结构分组'
                          : '产业标准对象'}
                    </span>
                    {purity && (
                      <span
                        className="text-[11px] font-semibold px-2 py-0.5 rounded-full tabular"
                        data-exposure-tier={node.exposure_tier ?? ''}
                        style={{ background: purity.bg, color: purity.color }}
                      >
                        {purity.label}
                      </span>
                    )}
                  </div>
                  <h2 className="text-base font-bold mt-1.5 mb-0" style={{ color: 'var(--fg-primary)' }}>
                    {node.name}
                  </h2>
                </div>
                <button
                  type="button"
                  className="wb-icon-btn"
                  aria-label="关闭对象详情"
                  onClick={onClearSelection}
                >
                  <X size={14} />
                </button>
              </div>

              <p className="text-xs leading-relaxed m-0" style={{ color: 'var(--fg-secondary)' }}>
                {node.definition || '暂无对象定义说明。'}
              </p>

              <div data-slot="workbench-action-bar" className="pt-1">
                <ResearchActionBar
                  compact
                  payload={{
                    kind: 'object',
                    title: node.name,
                    sourceSurface: '图谱工作台 · 对象详情',
                    domainId: domain || undefined,
                    objectId: node.object_id || node.id,
                    symbols: /^\d{6}/.test(node.id) ? [node.id] : [],
                    summary: node.definition || undefined,
                    facts: [
                      { label: '对象 ID', value: node.object_id || node.id },
                      { label: '对象类型', value: node.kind },
                      ...(purity ? [{ label: 'M2 纯度', value: purity.label }] : []),
                      ...(domain ? [{ label: '当前领域', value: domain }] : []),
                    ],
                  }}
                />
              </div>

              {view === 'chain' && (
                <p className="text-xs m-0 font-mono" style={{ color: 'var(--fg-muted)' }}>
                  {node.layer_name || `层级 ${node.layer ?? '未记录'}`} · {node.node_id}
                </p>
              )}

              {node.domain_exposures && node.domain_exposures.length > 0 && (
                <div className="pt-2 border-t space-y-1.5" style={{ borderColor: 'var(--border-subtle)' }}>
                  <span className="text-[11px] font-semibold uppercase" style={{ color: 'var(--fg-muted)' }}>
                    M2 领域与纯度暴露（只读）
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {node.domain_exposures.map((exp) => {
                      const expMeta = purityBadgeMeta(exp.exposure_tier, exp.exposure_weight);
                      return (
                        <button
                          key={`${exp.domain_id}/${exp.node_id}`}
                          type="button"
                          className="wb-filter-pill text-[11px]"
                          onClick={() => onSelectDomain(exp.domain_id)}
                          title={exp.basis || '筛选至该领域'}
                        >
                          {exp.domain_name || exp.domain_id} / {exp.node_name || exp.node_id}
                          {expMeta ? ` · ${Math.round((exp.exposure_weight ?? 0) * 100)}%` : ''}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {taskKey && (
                <div
                  className="rounded-xl p-2.5 text-xs space-y-1"
                  style={{ background: 'var(--surface-2)', border: '1px solid var(--border-subtle)' }}
                >
                  <strong className="block">已存筛选判断</strong>
                  {task ? (
                    <>
                      <p className="m-0">
                        {trace?.events.find((e) => e.event_id === task.event_id)?.claim || '事件未记录'}
                      </p>
                      <p className="m-0">
                        {task.source_name || '入口'} → {task.target_name}：
                        {task.decision === 'include'
                          ? '筛选纳入'
                          : task.decision === 'exclude'
                            ? '筛选排除'
                            : '未完成'}
                      </p>
                    </>
                  ) : (
                    <p className="m-0" style={{ color: 'var(--fg-muted)' }}>
                      判断回执未加载或不在本页
                    </p>
                  )}
                </div>
              )}

              <div className="pt-2 border-t space-y-1.5" style={{ borderColor: 'var(--border-subtle)' }}>
                <span className="text-[11px] font-semibold uppercase" style={{ color: 'var(--fg-muted)' }}>
                  领域与节点映射
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {!data?.bindings_recorded ? (
                    <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>
                      历史映射未记录
                    </span>
                  ) : data.bindings.filter((b) => b.object_id === (node.object_id || node.id)).length ? (
                    data.bindings
                      .filter((b) => b.object_id === (node.object_id || node.id))
                      .map((b) => (
                        <button
                          key={`${b.domain_id}/${b.node_id}`}
                          type="button"
                          className="wb-filter-pill"
                          onClick={() => onSelectDomain(b.domain_id)}
                          title="筛选至该领域"
                        >
                          {b.domain_id} / {b.node_id}
                        </button>
                      ))
                  ) : (
                    <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>
                      {node.binding_status === 'structural'
                        ? '结构分组，无标准对象绑定'
                        : '未绑定领域节点'}
                    </span>
                  )}
                </div>
              </div>
            </MagicCard>

            <MagicCard className="rounded-2xl p-4 space-y-3" data-card="object-adjacency">
              <h3 className="text-xs font-bold m-0 uppercase tracking-wide" style={{ color: 'var(--fg-primary)' }}>
                上下游传导邻接（rev=4 角色与时滞）
              </h3>

              <div className="space-y-1.5">
                <span
                  className="text-[11px] font-semibold flex items-center gap-1"
                  style={{ color: 'var(--accent-2)' }}
                >
                  <ArrowDownRight size={13} />
                  上游输入（{upstreamEdges.length}）
                </span>
                {upstreamEdges.length ? (
                  <div className="space-y-1.5">
                    {upstreamEdges.map((e) => {
                      const srcNode = scopeNodes.find((n) => n.id === e.source);
                      return (
                        <button
                          key={e.id}
                          type="button"
                          className="wb-neighbor-btn"
                          onClick={() => onChooseNode(e.source)}
                        >
                          <strong className="text-xs">
                            {srcNode?.name || e.source} → {node.name}
                          </strong>
                          <EdgeRoleBadgesRow edge={e} />
                          {e.mechanism && (
                            <small style={{ color: 'var(--fg-secondary)' }}>{e.mechanism}</small>
                          )}
                          {e.condition && (
                            <small style={{ color: 'var(--fg-muted)' }}>条件：{e.condition}</small>
                          )}
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                    无上游输入边
                  </p>
                )}
              </div>

              <div className="space-y-1.5 pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                <span
                  className="text-[11px] font-semibold flex items-center gap-1"
                  style={{ color: 'var(--accent)' }}
                >
                  <ArrowUpRight size={13} />
                  下游传导（{downstreamEdges.length}）
                </span>
                {downstreamEdges.length ? (
                  <div className="space-y-1.5">
                    {downstreamEdges.map((e) => {
                      const tgtNode = scopeNodes.find((n) => n.id === e.target);
                      return (
                        <button
                          key={e.id}
                          type="button"
                          className="wb-neighbor-btn"
                          onClick={() => onChooseNode(e.target)}
                        >
                          <strong className="text-xs">
                            {node.name} → {tgtNode?.name || e.target}
                          </strong>
                          <EdgeRoleBadgesRow edge={e} />
                          {e.mechanism && (
                            <small style={{ color: 'var(--fg-secondary)' }}>{e.mechanism}</small>
                          )}
                          {e.condition && (
                            <small style={{ color: 'var(--fg-muted)' }}>条件：{e.condition}</small>
                          )}
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                    无下游传导边
                  </p>
                )}
              </div>
            </MagicCard>

            <MagicCard className="rounded-2xl p-4 space-y-2.5" data-card="object-citations">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
                  关联新闻 Citations
                </h3>
                <span
                  className="inline-flex items-center gap-1 text-[10.5px] font-semibold px-2 py-0.5 rounded-full"
                  style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
                >
                  <ShieldAlert size={11} />
                  仅日级/盘后研究口径
                </span>
              </div>

              {data?.article && node.object_id ? (
                <div className="space-y-2">
                  <div className="text-xs font-semibold" style={{ color: 'var(--accent)' }}>
                    {marks.get(selected)?.label || '不在本次最终候选中'}
                  </div>
                  <p className="text-xs font-medium m-0" style={{ color: 'var(--fg-primary)' }}>
                    {data.article.news?.title}
                  </p>
                  {impact?.groups.map((g, idx) => (
                    <div
                      key={idx}
                      className="rounded-xl p-2.5 text-xs space-y-1"
                      style={{ background: 'var(--surface-2)', border: '1px solid var(--border-subtle)' }}
                    >
                      <strong>
                        {impact.status === 'related'
                          ? directionNames[g.direction] || g.direction
                          : '待研究线索（非已确认影响）'}
                      </strong>
                      <p className="m-0" style={{ color: 'var(--fg-secondary)' }}>
                        {g.path}
                      </p>
                      {g.condition && (
                        <p className="m-0 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                          条件：{g.condition}
                        </p>
                      )}
                    </div>
                  ))}
                  <button type="button" className="wb-filter-pill" onClick={onToggleArticleExcerpt}>
                    {showArticleExcerpt ? '收起原文材料' : '展开原文材料'}
                  </button>
                  {showArticleExcerpt && (
                    <p
                      className="text-xs leading-relaxed whitespace-pre-wrap p-2.5 rounded-xl m-0"
                      style={{ background: 'var(--surface-2)', color: 'var(--fg-secondary)' }}
                    >
                      {data.article.news?.content || data.article.news?.summary || '未记录'}
                    </p>
                  )}
                </div>
              ) : (
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                  在左栏切换「新闻快照」选中一篇已保存新闻后，此处将展示该对象的盘后传导 Citations（不用于盘中时序）。
                </p>
              )}
            </MagicCard>

            <MagicCard className="rounded-2xl p-4 space-y-2.5" data-slot="workbench-action-bar">
              <h3 className="text-xs font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
                快捷研究动作
              </h3>
              <div className="flex flex-wrap gap-2">
                {node.object_id && data?.as_of && (
                  <a
                    href={`/?${new URLSearchParams({
                      view: 'research',
                      object_id: node.object_id,
                      as_of: data.as_of,
                    })}`}
                    className="wb-icon-btn"
                  >
                    <ArrowUpRight size={14} />
                    <span>进入对象研究</span>
                  </a>
                )}
                <a href={prefillResearchUrl} className="wb-icon-btn">
                  <FlaskConical size={14} />
                  <span>送入单 Agent（仅预填）</span>
                </a>
              </div>
            </MagicCard>
          </>
        )}
      </div>
    </aside>
  );
}
