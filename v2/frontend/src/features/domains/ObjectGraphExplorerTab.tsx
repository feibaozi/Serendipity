import { lazy, Suspense, useEffect, useState } from 'react';
import { ArrowLeft, ArrowRight, ExternalLink, Layers, Newspaper, Search } from 'lucide-react';
import {
  fetchObjectGraphCatalog,
  fetchObjectPanorama,
  type DomainListItem,
  type EdgeLagType,
  type EdgeRoleType,
  type ObjectCatalogData,
  type ObjectPanoramaData,
  type ObjectPanoramaNeighbor,
} from '../../api/client';
import { ResearchActionBar, SlideOverDrawer } from '../../components/ui';
import { numberValue, textValue } from '../../utils/display';

const ResearchNoteAndSignalsCard = lazy(() => import('../../components/research/ResearchNoteAndSignalsCard'));

const OBJECT_KIND_META: Array<{ key: string; label: string }> = [
  { key: '', label: '全部类型' },
  { key: 'product_technology', label: '产品技术' },
  { key: 'organization', label: '组织机构' },
  { key: 'industry_segment', label: '细分行业' },
  { key: 'commodity', label: '大宗商品' },
  { key: 'financial_asset', label: '金融资产' },
  { key: 'economic_variable', label: '宏观变量' },
];

const KIND_LABELS: Record<string, string> = Object.fromEntries(
  OBJECT_KIND_META.filter((k) => k.key).map((k) => [k.key, k.label]),
);

const EDGE_ROLE_META: Record<EdgeRoleType, { label: string; cls: string }> = {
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
    cls: 'border-[var(--border)] bg-[var(--surface-2)] text-[var(--muted)]',
  },
};

const EDGE_LAG_LABEL: Record<EdgeLagType, string> = {
  intraday_theme: '日内题材',
  short_1_5d: '短线1-5D',
  fundamental_quarter: '季度基本面',
};

function EdgeRoleBadges({ edge }: { edge: ObjectPanoramaNeighbor }) {
  if (!edge.role_type) {
    return (
      <div className="flex flex-wrap items-center gap-1 pt-0.5">
        <span
          data-edge-role-badge="pending"
          className="px-1.5 py-0.5 rounded text-[10px] border border-[var(--border)] bg-[var(--surface-2)] text-[var(--muted)]"
        >
          待补标
        </span>
      </div>
    );
  }
  const roleMeta = EDGE_ROLE_META[edge.role_type] ?? EDGE_ROLE_META.other;
  const polText =
    edge.polarity === 1 ? '正相关 +1' : edge.polarity === -1 ? '负相关 -1' : edge.polarity === 0 ? '中性 0' : null;
  const polCls =
    edge.polarity === 1
      ? 'border-rose-500/40 bg-rose-500/10 text-rose-600 dark:text-rose-300'
      : edge.polarity === -1
        ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
        : 'border-[var(--border)] bg-[var(--surface-2)] text-[var(--muted)]';
  return (
    <div className="flex flex-wrap items-center gap-1 pt-0.5">
      <span
        data-edge-role-badge={edge.role_type}
        className={`px-1.5 py-0.5 rounded text-[10px] font-medium border ${roleMeta.cls}`}
      >
        {roleMeta.label}
      </span>
      {polText && (
        <span className={`px-1.5 py-0.5 rounded text-[10px] border tabular-nums ${polCls}`}>
          {polText}
        </span>
      )}
      {edge.lag && (
        <span className="px-1.5 py-0.5 rounded text-[10px] border border-[var(--border)] bg-[var(--surface-2)] text-[var(--muted)]">
          {EDGE_LAG_LABEL[edge.lag] ?? edge.lag}
        </span>
      )}
    </div>
  );
}

export function ObjectGraphExplorerTab({
  domains,
  onSelectDomain,
  onPickStock,
}: {
  domains: DomainListItem[];
  selectedDomain: string;
  onSelectDomain: (domainId: string) => void;
  onPickStock: (symbol: string) => void;
}) {
  const [kind, setKind] = useState('');
  const [domainFilter, setDomainFilter] = useState('');
  const [query, setQuery] = useState('');
  const [onlyRecentNews, setOnlyRecentNews] = useState(false);

  const [catalog, setCatalog] = useState<ObjectCatalogData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [activeObjectId, setActiveObjectId] = useState<string | null>(null);
  const [trail, setTrail] = useState<string[]>([]);
  const [panorama, setPanorama] = useState<ObjectPanoramaData | null>(null);
  const [panoramaLoading, setPanoramaLoading] = useState(false);
  const [panoramaError, setPanoramaError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchObjectGraphCatalog({
      kind: kind || undefined,
      domainId: domainFilter || undefined,
      q: query.trim() || undefined,
      hasRecentNews: onlyRecentNews ? true : undefined,
      limit: 120,
      offset: 0,
    })
      .then((data) => {
        if (!cancelled) setCatalog(data);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : '读取全局标准对象百科失败');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [kind, domainFilter, query, onlyRecentNews]);

  useEffect(() => {
    if (!activeObjectId) {
      setPanorama(null);
      setPanoramaError(null);
      return;
    }
    let cancelled = false;
    setPanoramaLoading(true);
    setPanoramaError(null);
    fetchObjectPanorama(activeObjectId, 20)
      .then((data) => {
        if (!cancelled) setPanorama(data);
      })
      .catch((err: unknown) => {
        if (!cancelled) setPanoramaError(err instanceof Error ? err.message : '读取对象全景失败');
      })
      .finally(() => {
        if (!cancelled) setPanoramaLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeObjectId]);

  function openObject(objectId: string, pushTrail = false) {
    if (pushTrail && activeObjectId && activeObjectId !== objectId) {
      setTrail((prev) => [...prev.slice(-9), activeObjectId]);
    } else if (!pushTrail) {
      setTrail([]);
    }
    setActiveObjectId(objectId);
  }

  function stepBack() {
    if (!trail.length) return;
    const prev = trail[trail.length - 1];
    setTrail((cur) => cur.slice(0, -1));
    setActiveObjectId(prev);
  }

  return (
    <div className="space-y-4" data-testid="object-graph-explorer-tab">
      <div className="panel space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="panel-title !mb-0">
            <Layers size={18} />
            <h2>全局标准对象百科</h2>
            {catalog && (
              <span className="pill">
                共 {catalog.total} 个对象{catalog.network_revision ? ` · 图谱 rev ${catalog.network_revision}` : ''}
              </span>
            )}
          </div>
          <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text)] cursor-pointer select-none">
            <input
              type="checkbox"
              checked={onlyRecentNews}
              onChange={(e) => setOnlyRecentNews(e.target.checked)}
            />
            <span>仅看近 7 日有新闻命中</span>
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="标准对象类型筛选">
          {OBJECT_KIND_META.map((opt) => {
            const count = opt.key ? (catalog?.kind_counts?.[opt.key] ?? 0) : undefined;
            const active = kind === opt.key;
            return (
              <button
                key={opt.key || 'all'}
                type="button"
                role="tab"
                aria-selected={active}
                data-object-kind={opt.key || 'all'}
                onClick={() => setKind(opt.key)}
                className={`px-2.5 py-1 rounded-full text-xs font-medium transition-colors ${
                  active
                    ? 'bg-[var(--accent)] text-white'
                    : 'bg-[var(--surface-2)] text-[var(--muted)] hover:text-[var(--text)]'
                }`}
              >
                {opt.label}
                {count !== undefined ? ` (${count})` : ''}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[220px]">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--muted)]" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="按对象名称、别名、定义或简卡关键词检索…"
              className="w-full pl-8 pr-3 py-1.5 text-xs rounded-md border border-[var(--border)] bg-[var(--surface-2)] text-[var(--text)]"
            />
          </div>
          <select
            aria-label="按绑定领域筛选"
            value={domainFilter}
            onChange={(e) => setDomainFilter(e.target.value)}
            className="text-xs rounded-md border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1.5 text-[var(--text)]"
          >
            <option value="">全部领域</option>
            {domains.map((d) => (
              <option key={d.domain_id} value={d.domain_id}>
                {d.name} ({d.domain_id})
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading ? (
        <div className="panel data-state">加载全局标准对象百科中…</div>
      ) : error ? (
        <div className="panel data-state data-state-error">{error}</div>
      ) : !catalog || !catalog.items.length ? (
        <div className="panel muted">未找到符合条件的标准对象。</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3" data-testid="object-catalog-grid">
          {catalog.items.map((item) => (
            <button
              key={item.object_id}
              type="button"
              data-object-card={item.object_id}
              onClick={() => openObject(item.object_id, false)}
              className="panel text-left space-y-2 hover:border-[var(--accent)] transition-colors"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-semibold text-sm text-[var(--text)] truncate">{item.name}</div>
                  <div className="text-[11px] text-[var(--muted)] truncate">{item.object_id}</div>
                </div>
                <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-[var(--surface-2)] border border-[var(--border)] shrink-0">
                  {KIND_LABELS[item.kind] || item.kind}
                </span>
              </div>

              <p className="text-xs text-[var(--muted)] line-clamp-2 leading-relaxed">
                {item.card_summary || item.definition}
              </p>

              <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--muted)] pt-1 border-t border-[var(--border)]/60">
                <span>绑定 <strong>{item.binding_count}</strong> 域节点</span>
                <span>关系度 <strong>{item.relation_degree}</strong>（↑{item.in_degree}/↓{item.out_degree}）</span>
                {item.recent_news_7d_count > 0 && (
                  <span className="inline-flex items-center gap-0.5 text-[var(--accent)] font-medium">
                    <Newspaper size={11} />
                    近7日 {item.recent_news_7d_count}
                  </span>
                )}
              </div>
            </button>
          ))}
        </div>
      )}

      <SlideOverDrawer
        open={Boolean(activeObjectId)}
        onClose={() => setActiveObjectId(null)}
        title={panorama?.object?.name || activeObjectId || '对象全景'}
        subtitle={
          panorama?.object
            ? `${KIND_LABELS[panorama.object.kind] || panorama.object.kind} · ${panorama.object.object_id}`
            : undefined
        }
        widthClassName="w-full max-w-[740px]"
        headerExtra={
          trail.length > 0 ? (
            <button
              type="button"
              className="quiet-button inline-flex items-center gap-1 text-xs"
              onClick={stepBack}
            >
              <ArrowLeft size={13} />
              <span>返回上一对象</span>
            </button>
          ) : undefined
        }
      >
        {panoramaLoading ? (
          <div className="data-state">加载对象全景中…</div>
        ) : panoramaError ? (
          <div className="data-state data-state-error">{panoramaError}</div>
        ) : panorama ? (
          <div className="space-y-4" data-testid="object-panorama-content">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <ResearchActionBar
                compact
                payload={{
                  kind: 'object',
                  title: panorama.object.name,
                  sourceSurface: '领域研究 · 全局对象百科',
                  objectId: panorama.object.object_id,
                  domainId: panorama.bindings[0]?.domain_id,
                  symbols: panorama.associated_stocks.map((s) => s.code6),
                  summary: `标准对象 ${panorama.object.name}（${panorama.object.kind}）：${panorama.object.definition}`,
                  noteSubject: {
                    subjectType: 'standard_object',
                    subjectKey: panorama.object.object_id,
                  },
                }}
              />
              <a
                href={`/?tool=visual-workbench&object_id=${encodeURIComponent(panorama.object.object_id)}`}
                className="quiet-button inline-flex items-center gap-1 text-xs"
              >
                <ExternalLink size={13} />
                <span>在图谱工作台聚焦</span>
              </a>
            </div>

            <div className="p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/40 space-y-1.5">
              <div className="text-xs font-semibold text-[var(--text)]">标准定义与专属简卡</div>
              <p className="text-xs text-[var(--text)] leading-relaxed">{panorama.object.definition}</p>
              {panorama.card?.summary && (
                <p className="text-xs text-[var(--muted)] pt-1 border-t border-[var(--border)]/60">
                  简卡：{panorama.card.summary}
                </p>
              )}
            </div>

            <Suspense fallback={null}>
              <ResearchNoteAndSignalsCard
                subjectType="standard_object"
                subjectKey={panorama.object.object_id}
                subjectTitle={panorama.object.name}
                obsidianKind="object"
                objectId={panorama.object.object_id}
                domainId={panorama.bindings[0]?.domain_id}
                symbols={panorama.associated_stocks.map((s) => s.code6)}
                compact
              />
            </Suspense>

            {panorama.bindings.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-xs font-semibold text-[var(--text)]">
                  跨领域绑定（{panorama.bindings.length}）
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {panorama.bindings.map((b) => (
                    <button
                      key={b.binding_id}
                      type="button"
                      onClick={() => onSelectDomain(b.domain_id)}
                      className="px-2.5 py-1 rounded-md border border-[var(--border)] bg-[var(--surface-2)] text-xs hover:border-[var(--accent)]"
                    >
                      <strong>{b.domain_id}</strong> / {b.node_id}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div className="p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/30 space-y-2">
                <div className="text-xs font-semibold text-[var(--text)]">
                  上游一跳传导（{panorama.relations.in_degree}）
                </div>
                {panorama.relations.upstream.length === 0 ? (
                  <p className="text-xs text-[var(--muted)]">暂无上游直接传导边。</p>
                ) : (
                  <div className="space-y-1.5">
                    {panorama.relations.upstream.map((edge) => (
                      <button
                        key={edge.edge_id}
                        type="button"
                        data-panorama-neighbor={edge.object_id}
                        onClick={() => openObject(edge.object_id, true)}
                        className="w-full text-left p-2 rounded border border-[var(--border)] bg-[var(--surface)] hover:border-[var(--accent)] text-xs space-y-0.5"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <strong className="text-[var(--text)]">{edge.name}</strong>
                          <span className="text-[10px] text-[var(--accent)] inline-flex items-center gap-0.5">
                            {edge.relation_kind} <ArrowRight size={10} />
                          </span>
                        </div>
                        <EdgeRoleBadges edge={edge} />
                        <div className="text-[11px] text-[var(--muted)]">{edge.mechanism}</div>
                        {edge.condition && (
                          <div className="text-[10px] text-[var(--muted)]">条件：{edge.condition}</div>
                        )}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/30 space-y-2">
                <div className="text-xs font-semibold text-[var(--text)]">
                  下游一跳传导（{panorama.relations.out_degree}）
                </div>
                {panorama.relations.downstream.length === 0 ? (
                  <p className="text-xs text-[var(--muted)]">暂无下游直接传导边。</p>
                ) : (
                  <div className="space-y-1.5">
                    {panorama.relations.downstream.map((edge) => (
                      <button
                        key={edge.edge_id}
                        type="button"
                        data-panorama-neighbor={edge.object_id}
                        onClick={() => openObject(edge.object_id, true)}
                        className="w-full text-left p-2 rounded border border-[var(--border)] bg-[var(--surface)] hover:border-[var(--accent)] text-xs space-y-0.5"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <strong className="text-[var(--text)]">{edge.name}</strong>
                          <span className="text-[10px] text-[var(--accent)] inline-flex items-center gap-0.5">
                            {edge.relation_kind} <ArrowRight size={10} />
                          </span>
                        </div>
                        <EdgeRoleBadges edge={edge} />
                        <div className="text-[11px] text-[var(--muted)]">{edge.mechanism}</div>
                        {edge.condition && (
                          <div className="text-[10px] text-[var(--muted)]">条件：{edge.condition}</div>
                        )}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {panorama.profile && panorama.profile.claims.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-xs font-semibold text-[var(--text)]">
                  母画像核心声明（v{panorama.profile.version} · {panorama.profile.claims.length} 条）
                </div>
                <div className="space-y-1.5 max-h-52 overflow-y-auto pr-1">
                  {panorama.profile.claims.slice(0, 12).map((claim, idx) => (
                    <div
                      key={String(claim.claim_id ?? idx)}
                      className="p-2 rounded border border-[var(--border)] bg-[var(--surface-2)]/40 text-xs"
                    >
                      <span className="px-1.5 py-0.5 rounded bg-[var(--surface)] text-[10px] mr-1.5">
                        {textValue(claim.aspect, 'claim')}
                      </span>
                      <span>{textValue(claim.text ?? claim.statement ?? claim.summary, '')}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {panorama.associated_stocks.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-xs font-semibold text-[var(--text)]">
                  关联 A 股 QDC 行情与 v3 评分（{panorama.associated_stocks.length}）
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                  {panorama.associated_stocks.map((s) => (
                    <button
                      key={s.code6}
                      type="button"
                      onClick={() => onPickStock(s.code6)}
                      className="flex items-center justify-between px-2.5 py-2 rounded border border-[var(--border)] bg-[var(--surface-2)]/40 hover:border-[var(--accent)] text-xs text-left"
                    >
                      <span>
                        <strong>{s.stock_name || s.code6}</strong>{' '}
                        <span className="text-[var(--muted)]">{s.code6}</span>
                      </span>
                      <span className="tabular-nums text-right">
                        <span className={s.pct_1d !== null && s.pct_1d > 0 ? 'text-rose-500' : s.pct_1d !== null && s.pct_1d < 0 ? 'text-emerald-600' : 'text-[var(--muted)]'}>
                          {s.pct_1d !== null ? `${s.pct_1d > 0 ? '+' : ''}${s.pct_1d.toFixed(2)}%` : '—'}
                        </span>
                        {s.stock_fact_v3?.total_score !== null && s.stock_fact_v3?.total_score !== undefined && (
                          <span className="ml-1.5 text-[10px] text-[var(--muted)]">
                            v3 {numberValue(s.stock_fact_v3.total_score, 0)}
                          </span>
                        )}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="space-y-1.5">
              <div className="text-xs font-semibold text-[var(--text)]">
                近期冻结新闻时间线（{panorama.recent_news.length}）
              </div>
              {panorama.recent_news.length === 0 ? (
                <p className="text-xs text-[var(--muted)]">暂无近期冻结新闻命中。</p>
              ) : (
                <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
                  {panorama.recent_news.map((news) => (
                    <div
                      key={news.news_id}
                      className="p-2 rounded border border-[var(--border)] bg-[var(--surface-2)]/30 text-xs space-y-0.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <strong className="text-[var(--text)]">{news.title || news.news_id}</strong>
                        <span className="text-[10px] text-[var(--muted)] shrink-0">
                          {(news.published_at || news.event_date || '').slice(0, 10)}
                        </span>
                      </div>
                      {news.summary && <p className="text-[11px] text-[var(--muted)] line-clamp-2">{news.summary}</p>}
                    </div>
                  ))}
                </div>
              )}
              <p className="text-[11px] text-[var(--muted)]">{panorama.adr_05_notice}</p>
            </div>
          </div>
        ) : null}
      </SlideOverDrawer>
    </div>
  );
}
