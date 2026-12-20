import type { GraphEdge } from '../../api/workbench';

export type CanvasMode = '3d' | '2d' | 'subgraph';
export type LeftTab = 'objects' | 'news';
export type KindFilter = 'all' | 'industry' | 'company' | 'structure';
export type EdgeColorMode = 'kind' | 'role_polarity';
export type RoleFilter =
  | 'all'
  | 'demand_pull'
  | 'cost_input'
  | 'substitute'
  | 'bottleneck'
  | 'company_exposure';
export type PolarityFilter = 'all' | 'positive' | 'negative';

export interface RoleVisualMeta {
  label: string;
  color: string;
  bg: string;
  short: string;
}

export const ROLE_VISUAL_MAP: Record<string, RoleVisualMeta> = {
  demand_pull: {
    label: '需求拉动',
    short: '需求',
    color: '#10b981',
    bg: 'rgba(16, 185, 129, 0.16)',
  },
  cost_input: {
    label: '成本挤压',
    short: '成本',
    color: '#f97316',
    bg: 'rgba(249, 115, 22, 0.16)',
  },
  substitute: {
    label: '技术替代',
    short: '替代',
    color: '#a855f7',
    bg: 'rgba(168, 85, 247, 0.16)',
  },
  bottleneck: {
    label: '供应瓶颈',
    short: '瓶颈',
    color: '#3b82f6',
    bg: 'rgba(59, 130, 246, 0.16)',
  },
  company_exposure: {
    label: '公司暴露',
    short: '暴露',
    color: '#eab308',
    bg: 'rgba(234, 179, 8, 0.16)',
  },
};

export const ROLE_FILTER_OPTIONS: ReadonlyArray<readonly [RoleFilter, string]> = [
  ['all', '全部角色'],
  ['demand_pull', '需求拉动'],
  ['cost_input', '成本挤压'],
  ['substitute', '技术替代'],
  ['bottleneck', '供应瓶颈'],
  ['company_exposure', '公司暴露'],
];

export function edgeRoleMeta(roleType?: string | null): RoleVisualMeta | null {
  if (!roleType) return null;
  return ROLE_VISUAL_MAP[roleType] ?? {
    label: roleType,
    short: roleType,
    color: '#64748b',
    bg: 'rgba(100, 116, 139, 0.16)',
  };
}

export function edgeColor(
  edge: Pick<GraphEdge, 'kind' | 'role_type' | 'polarity'>,
  colorMode: EdgeColorMode,
  isDark: boolean,
): string {
  if (colorMode === 'role_polarity') {
    if (edge.role_type && ROLE_VISUAL_MAP[edge.role_type]) {
      return ROLE_VISUAL_MAP[edge.role_type].color;
    }
    if (typeof edge.polarity === 'number') {
      if (edge.polarity > 0) return '#10b981';
      if (edge.polarity < 0) return '#f97316';
    }
    return isDark ? '#64748b88' : '#94a3b888';
  }
  if (edge.kind === 'hierarchy') return isDark ? '#38bdf899' : '#0284c788';
  return isDark ? '#64748b99' : '#8394a888';
}

export function lagLabel(lag?: string | null): string | null {
  if (!lag) return null;
  if (lag === 'immediate') return '即时';
  if (lag === 'short') return '短期';
  if (lag === 'medium') return '中期';
  if (lag === 'long') return '长期';
  return lag;
}

export function polarityBadgeText(polarity?: number | null): string | null {
  if (typeof polarity !== 'number') return null;
  if (polarity > 0) return '+1 正向';
  if (polarity < 0) return '-1 负向';
  return '0 中性';
}

export function purityBadgeMeta(
  tier?: string | null,
  weight?: number | null,
): { label: string; color: string; bg: string } | null {
  if (weight === null || weight === undefined) return null;
  const pct = `${Math.round(weight * 100)}%`;
  if (tier === 'core' || weight >= 0.8) {
    return {
      label: `核心 Core · ${pct}`,
      color: '#10b981',
      bg: 'rgba(16, 185, 129, 0.16)',
    };
  }
  if (tier === 'partial' || weight >= 0.5) {
    return {
      label: `兼营 Partial · ${pct}`,
      color: '#f59e0b',
      bg: 'rgba(245, 158, 11, 0.16)',
    };
  }
  return {
    label: `概念 Concept · ${pct}`,
    color: '#94a3b8',
    bg: 'rgba(148, 163, 184, 0.16)',
  };
}
