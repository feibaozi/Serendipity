import { useEffect, useState } from 'react';
import { ArrowDownRight, ArrowUpRight, ExternalLink, Layers, Network, Sparkles } from 'lucide-react';
import {
  fetchStockGraphExposure,
  type StockGraphExposureData,
  type StockRelationNeighborItem,
} from '../../api/client';

const TIER_META: Record<string, { label: string; bg: string; color: string; border: string }> = {
  core: {
    label: '核心 Core',
    bg: 'rgba(16, 185, 129, 0.14)',
    color: 'var(--up)',
    border: 'rgba(16, 185, 129, 0.35)',
  },
  partial: {
    label: '兼营 Partial',
    bg: 'rgba(245, 158, 11, 0.14)',
    color: 'var(--gold)',
    border: 'rgba(245, 158, 11, 0.35)',
  },
  concept: {
    label: '概念 Concept',
    bg: 'rgba(148, 163, 184, 0.14)',
    color: 'var(--fg-secondary)',
    border: 'rgba(148, 163, 184, 0.35)',
  },
};

const ROLE_META: Record<string, { label: string; bg: string; color: string }> = {
  demand_pull: { label: '需求拉动', bg: 'rgba(59, 130, 246, 0.15)', color: 'var(--accent)' },
  cost_input: { label: '成本输入', bg: 'rgba(239, 68, 68, 0.14)', color: 'var(--down)' },
  bottleneck: { label: '瓶颈约束', bg: 'rgba(245, 158, 11, 0.16)', color: 'var(--gold)' },
  substitute: { label: '替代竞争', bg: 'rgba(168, 85, 247, 0.15)', color: '#a855f7' },
  company_exposure: { label: '公司敞口', bg: 'rgba(16, 185, 129, 0.15)', color: 'var(--up)' },
  other: { label: '关联传导', bg: 'rgba(148, 163, 184, 0.15)', color: 'var(--fg-secondary)' },
};

function lagLabel(lag: string | null | undefined): string {
  if (!lag) return '-';
  if (lag === 'short_1_5d') return '短周期 1–5日';
  if (lag === 'fundamental_quarter') return '基本面季度';
  return lag;
}

function polarityLabel(polarity: number | null | undefined): string {
  if (polarity === 1) return '正向 +1';
  if (polarity === -1) return '负向 -1';
  if (polarity === 0) return '中性 0';
  return '-';
}

export interface StockGraphExposureCardProps {
  symbol: string;
  compact?: boolean;
  onPrimaryDomainResolved?: (domainId: string | null) => void;
}

export function StockGraphExposureCard({
  symbol,
  compact = false,
  onPrimaryDomainResolved,
}: StockGraphExposureCardProps) {
  const [data, setData] = useState<StockGraphExposureData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const clean = symbol.trim();
    if (!clean) {
      setData(null);
      setError(null);
      onPrimaryDomainResolved?.(null);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    fetchStockGraphExposure(clean)
      .then((resp) => {
        if (!active) return;
        if (!resp.ok || !resp.data) {
          throw new Error(resp.error || '读取 M2 产业链纯度与传导暴露失败');
        }
        setData(resp.data);
        onPrimaryDomainResolved?.(resp.data.domain_exposures[0]?.domain_id ?? null);
      })
      .catch((err: Error) => {
        if (!active) return;
        setError(err.message);
        setData(null);
        onPrimaryDomainResolved?.(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [symbol, onPrimaryDomainResolved]);

  if (!symbol.trim()) return null;

  const upstreamNeighbors: StockRelationNeighborItem[] = (data?.relation_neighbors ?? []).filter(
    (item) => item.direction === 'upstream',
  );
  const downstreamNeighbors: StockRelationNeighborItem[] = (data?.relation_neighbors ?? []).filter(
    (item) => item.direction === 'downstream',
  );

  return (
    <article
      className="panel"
      data-panel="stock-graph-exposure-card"
      aria-label="M2 产业链纯度与一跳传导暴露"
    >
      <div className="panel-title split">
        <span className="inline-flex items-center gap-2">
          <Network size={18} />
          <h2>M2 产业链纯度与 rev={data?.network_revision ?? 4} 一跳传导暴露</h2>
        </span>
        <span className="panel-title-note">
          只读图谱投影 · 0 LLM · 不改量化分
        </span>
      </div>

      {loading && (
        <p className="text-xs my-2" style={{ color: 'var(--fg-muted)' }}>
          正在读取 M2 领域节点纯度与最新图谱一跳传导关系…
        </p>
      )}
      {error && <p className="quality-error text-xs my-2">{error}</p>}

      {!loading && !error && data && (
        <div className="space-y-4 mt-2">
          {/* 1. Domain & Chain Node Purity Exposures */}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2 text-xs">
              <strong className="inline-flex items-center gap-1.5" style={{ color: 'var(--fg-primary)' }}>
                <Layers size={14} />
                所属领域与产业链节点纯度（{data.domain_exposure_count}）
              </strong>
              {data.standard_object && (
                <a
                  href={`/?view=domain&section=objects&object_id=${encodeURIComponent(data.standard_object.object_id)}`}
                  className="inline-flex items-center gap-1 text-xs underline"
                  style={{ color: 'var(--accent)' }}
                >
                  <Sparkles size={12} />
                  <span>标准对象：{data.standard_object.name}</span>
                  <ExternalLink size={11} />
                </a>
              )}
            </div>

            {data.domain_exposures.length > 0 ? (
              <div className={compact ? 'grid grid-cols-1 gap-2' : 'grid grid-cols-1 md:grid-cols-2 gap-2.5'}>
                {data.domain_exposures.map((exp) => {
                  const tierStyle = TIER_META[exp.exposure_tier] ?? TIER_META.concept;
                  return (
                    <div
                      key={`${exp.domain_id}:${exp.node_id}`}
                      className="rounded-xl border p-3 flex flex-col gap-1.5"
                      style={{
                        background: 'var(--surface-2)',
                        borderColor: 'var(--border-subtle)',
                      }}
                    >
                      <div className="flex items-center justify-between gap-2 flex-wrap">
                        <div className="min-w-0">
                          <span className="text-[11px] font-medium" style={{ color: 'var(--fg-muted)' }}>
                            {exp.domain_name} {exp.layer_name ? `· ${exp.layer_name}` : ''}
                          </span>
                          <div className="text-sm font-semibold" style={{ color: 'var(--fg-primary)' }}>
                            {exp.node_name}
                          </div>
                        </div>
                        <span
                          className="text-[11px] font-semibold px-2 py-0.5 rounded-full border tabular"
                          data-exposure-tier={exp.exposure_tier}
                          style={{
                            background: tierStyle.bg,
                            color: tierStyle.color,
                            borderColor: tierStyle.border,
                          }}
                        >
                          {tierStyle.label} · {(exp.exposure_weight * 100).toFixed(0)}%
                        </span>
                      </div>
                      {exp.basis && (
                        <p className="text-xs m-0" style={{ color: 'var(--fg-secondary)' }}>
                          纯度依据：{exp.basis}
                        </p>
                      )}
                      <div className="flex items-center gap-3 pt-1 text-[11px]">
                        <a
                          href={`/?view=domain&domain_id=${encodeURIComponent(exp.domain_id)}`}
                          className="inline-flex items-center gap-1 underline"
                          style={{ color: 'var(--accent)' }}
                        >
                          进入领域作战图
                          <ExternalLink size={11} />
                        </a>
                        <a
                          href={`/?view=backtest&source_type=domain_theme&domain_id=${encodeURIComponent(exp.domain_id)}&symbols=${encodeURIComponent(data.stock_code)}`}
                          className="inline-flex items-center gap-1 underline"
                          style={{ color: 'var(--fg-secondary)' }}
                        >
                          拉起产业链快检
                          <ExternalLink size={11} />
                        </a>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                该股票暂未在已配置的 M2 领域产业链节点中映射。
              </p>
            )}
          </div>

          {/* 2. Standard Object Card Summary */}
          {data.standard_object?.card_summary?.summary && (
            <div
              className="rounded-xl border p-3 text-xs space-y-1"
              style={{
                background: 'var(--surface-2)',
                borderColor: 'var(--border-subtle)',
              }}
            >
              <div className="flex items-center justify-between gap-2">
                <strong style={{ color: 'var(--fg-primary)' }}>
                  全局标准对象简卡 · {data.standard_object.name}
                </strong>
                <span style={{ color: 'var(--fg-muted)' }}>{data.standard_object.kind}</span>
              </div>
              <p className="m-0 leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                {data.standard_object.card_summary.summary}
              </p>
            </div>
          )}

          {/* 3. rev=4 1-Hop Directed Transmission Neighbors */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs">
              <strong style={{ color: 'var(--fg-primary)' }}>
                一跳上下游传导邻居（共 {data.relation_neighbor_count} 条，网络 rev={data.network_revision ?? '-'}）
              </strong>
              <span style={{ color: 'var(--fg-muted)' }}>
                上游 {upstreamNeighbors.length} · 下游 {downstreamNeighbors.length}
              </span>
            </div>

            {data.relation_neighbors.length > 0 ? (
              <div className={compact ? 'grid grid-cols-1 gap-2' : 'grid grid-cols-1 md:grid-cols-2 gap-2.5'}>
                {data.relation_neighbors.slice(0, 12).map((nb) => {
                  const roleStyle = ROLE_META[nb.role_type ?? 'other'] ?? ROLE_META.other;
                  const peerDomain = nb.peer_domains[0]?.domain_id;
                  return (
                    <div
                      key={`${nb.edge_id}:${nb.direction}`}
                      className="rounded-xl border p-2.5 text-xs space-y-1.5"
                      style={{
                        background: 'var(--surface-2)',
                        borderColor: 'var(--border-subtle)',
                      }}
                    >
                      <div className="flex items-center justify-between gap-2 flex-wrap">
                        <span className="inline-flex items-center gap-1 font-semibold" style={{ color: 'var(--fg-primary)' }}>
                          {nb.direction === 'upstream' ? (
                            <ArrowUpRight size={13} style={{ color: 'var(--gold)' }} />
                          ) : (
                            <ArrowDownRight size={13} style={{ color: 'var(--accent)' }} />
                          )}
                          <span>{nb.direction === 'upstream' ? '上游' : '下游'} · {nb.name}</span>
                        </span>
                        <span
                          className="px-2 py-0.5 rounded-full text-[11px] font-medium"
                          data-edge-role-badge={nb.role_type ?? 'other'}
                          style={{ background: roleStyle.bg, color: roleStyle.color }}
                        >
                          {roleStyle.label}
                        </span>
                      </div>
                      <div className="flex flex-wrap gap-2 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                        <span>极性：{polarityLabel(nb.polarity)}</span>
                        <span>时滞：{lagLabel(nb.lag)}</span>
                        <span>来源：{nb.hop_source === 'company_object' ? '公司直连' : `节点(${nb.via_node_id})`}</span>
                      </div>
                      {nb.mechanism && (
                        <p className="m-0 leading-snug" style={{ color: 'var(--fg-secondary)' }}>
                          {nb.mechanism}
                        </p>
                      )}
                      {nb.condition && nb.condition !== '无' && (
                        <p className="m-0 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                          触发条件：{nb.condition}
                        </p>
                      )}
                      <div className="flex items-center gap-3 pt-0.5 text-[11px]">
                        <a
                          href={`/?view=domain&section=objects&object_id=${encodeURIComponent(nb.object_id)}`}
                          className="underline"
                          style={{ color: 'var(--accent)' }}
                        >
                          图谱百科
                        </a>
                        {peerDomain && (
                          <a
                            href={`/?view=domain&domain_id=${encodeURIComponent(peerDomain)}`}
                            className="underline"
                            style={{ color: 'var(--fg-secondary)' }}
                          >
                            领域 {peerDomain}
                          </a>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                最新已发布图谱中暂无该股票或所属节点的一跳传导边。
              </p>
            )}
          </div>
        </div>
      )}
    </article>
  );
}
