import type { ProjectionEdgeRole } from '../../api/client';

const ROLE_META: Record<
  NonNullable<ProjectionEdgeRole['role_type']>,
  { label: string; cls: string }
> = {
  demand_pull: {
    label: '需求拉动',
    cls: 'border-emerald-500/40 bg-emerald-500/12 text-emerald-700 dark:text-emerald-300',
  },
  cost_input: {
    label: '成本传导',
    cls: 'border-amber-500/40 bg-amber-500/12 text-amber-700 dark:text-amber-300',
  },
  substitute: {
    label: '替代竞争',
    cls: 'border-purple-500/40 bg-purple-500/12 text-purple-700 dark:text-purple-300',
  },
  bottleneck: {
    label: '瓶颈约束',
    cls: 'border-blue-500/40 bg-blue-500/12 text-blue-700 dark:text-blue-300',
  },
  company_exposure: {
    label: '公司暴露',
    cls: 'border-sky-500/40 bg-sky-500/12 text-sky-700 dark:text-sky-300',
  },
  other: {
    label: '其他传导',
    cls: 'border-[var(--border-subtle)] bg-[var(--surface-2)] text-[var(--fg-muted)]',
  },
};

const LAG_LABEL: Record<NonNullable<ProjectionEdgeRole['lag']>, string> = {
  intraday_theme: '日内题材',
  short_1_5d: '短线1-5D',
  fundamental_quarter: '季度基本面',
};

export function EdgeRoleBadges({
  edgeRoles,
  maxItems = 4,
  compact = false,
}: {
  edgeRoles?: ProjectionEdgeRole[] | null;
  maxItems?: number;
  compact?: boolean;
}) {
  if (!edgeRoles || edgeRoles.length === 0) return null;
  const typed = edgeRoles.filter((e) => e.role_type || e.lag || e.polarity !== null);
  if (typed.length === 0) return null;

  const shown = typed.slice(0, maxItems);
  const rest = typed.length - shown.length;

  return (
    <span className="inline-flex flex-wrap items-center gap-1" data-edge-role-group="true">
      {shown.map((edge, idx) => {
        const meta = edge.role_type ? ROLE_META[edge.role_type] : ROLE_META.other;
        const polarityText =
          edge.polarity === 1 ? '+' : edge.polarity === -1 ? '-' : edge.polarity === 0 ? '0' : '';
        const lagText = edge.lag ? LAG_LABEL[edge.lag] : '';
        const title = `${edge.source_name} → ${edge.target_name} · ${meta.label}${polarityText ? ` (${polarityText})` : ''}${lagText ? ` · ${lagText}` : ''}`;
        return (
          <span
            key={edge.edge_id || `${edge.source}-${edge.target}-${idx}`}
            data-edge-role-badge={edge.role_type || 'other'}
            title={title}
            className={`inline-flex items-center gap-1 rounded-full border font-medium ${meta.cls} ${
              compact ? 'px-1.5 py-0 text-[10px]' : 'px-2 py-0.5 text-[11px]'
            }`}
          >
            <span>{meta.label}</span>
            {polarityText && <span className="font-mono font-bold">{polarityText}</span>}
            {lagText && <span className="opacity-80">· {lagText}</span>}
          </span>
        );
      })}
      {rest > 0 && (
        <span
          className="text-[10px] px-1.5 py-0.5 rounded-full border"
          style={{
            borderColor: 'var(--border-subtle)',
            color: 'var(--fg-muted)',
            background: 'var(--surface-2)',
          }}
        >
          +{rest}
        </span>
      )}
    </span>
  );
}
