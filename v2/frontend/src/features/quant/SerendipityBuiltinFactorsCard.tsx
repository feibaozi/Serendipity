import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronUp, Sparkles } from 'lucide-react';
import {
  fetchSerendipityBuiltinFactors,
  registerSerendipityBuiltinFactors,
  type SerendipityBuiltinFactorsCatalogResponse,
} from '../../api/quant';
import { toast } from '../../components/ui';

interface SerendipityBuiltinFactorsCardProps {
  onRegistered?: () => void;
  compact?: boolean;
}

export function SerendipityBuiltinFactorsCard({ onRegistered, compact = false }: SerendipityBuiltinFactorsCardProps) {
  const [catalog, setCatalog] = useState<SerendipityBuiltinFactorsCatalogResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [registering, setRegistering] = useState(false);
  const [expanded, setExpanded] = useState(true);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  const loadCatalog = useCallback(() => {
    setLoading(true);
    fetchSerendipityBuiltinFactors()
      .then((res) => {
        setCatalog(res);
        setSelectedIds((prev) => {
          if (prev.length > 0) return prev;
          return res.items.filter((item) => item.data_ready && !item.registered).map((item) => item.factor_id);
        });
      })
      .catch(() => {
        // fail gracefully
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    loadCatalog();
  }, [loadCatalog]);

  function toggleId(fid: string) {
    setSelectedIds((prev) => (prev.includes(fid) ? prev.filter((x) => x !== fid) : [...prev, fid]));
  }

  function handleRegister() {
    if (registering || selectedIds.length === 0) return;
    setRegistering(true);
    registerSerendipityBuiltinFactors({ factor_ids: selectedIds, auto_promote_if_passed: true })
      .then((res) => {
        toast.success(`已注册 ${res.registered_count}/${res.requested_count} 个 Serendipity 独门因子`, {
          description: '已通过 ADR-18 未来函数截断安检门 · 0 LLM · 0 写 qdc_market.sqlite',
        });
        loadCatalog();
        onRegistered?.();
      })
      .catch((err: Error) => toast.error(err.message))
      .finally(() => setRegistering(false));
  }

  return (
    <div
      className="quant-card"
      style={{ marginBottom: compact ? 0 : 14, borderColor: 'var(--border-strong)' }}
      data-testid="serendipity-builtin-factors-card"
    >
      <div className="quant-card-header" style={{ marginBottom: expanded ? 10 : 0 }}>
        <div className="quant-card-title" style={{ fontSize: 13.5, flexWrap: 'wrap' }}>
          <Sparkles size={15} style={{ color: 'var(--accent)' }} />
          <span>Serendipity 独门因子库（{catalog?.count ?? 6} 因子 · 0 LLM）</span>
          <span className="quant-badge quant-badge-ok">
            已注册 {catalog?.registered_count ?? 0}/{catalog?.count ?? 6}
          </span>
          <span className="quant-badge">
            就绪 {catalog?.ready_count ?? 0}/{catalog?.count ?? 6}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            disabled={registering || selectedIds.length === 0}
            onClick={handleRegister}
            data-testid="serendipity-builtin-register-btn"
          >
            <span>{registering ? '安检注册中…' : `注册所选 (${selectedIds.length})`}</span>
          </button>
          <button
            type="button"
            className="quant-btn"
            onClick={() => setExpanded((prev) => !prev)}
            aria-label={expanded ? '收起独门因子库' : '展开独门因子库'}
          >
            {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </div>
      </div>

      {expanded && (
        <div className={compact ? 'grid grid-cols-1 gap-2' : 'grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5'}>
          {loading && !catalog && (
            <div className="text-xs" style={{ color: 'var(--fg-muted)' }}>
              正在探测 5 个独门开箱因子数据就绪状态…
            </div>
          )}
          {(catalog?.items ?? []).map((item) => {
            const checked = selectedIds.includes(item.factor_id);
            return (
              <label
                key={item.factor_id}
                data-builtin-factor={item.factor_id}
                className="rounded-xl border p-2.5 flex flex-col justify-between gap-1.5 cursor-pointer"
                style={{
                  background: 'var(--surface-2)',
                  borderColor: checked ? 'var(--accent)' : 'var(--border-subtle)',
                }}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-start gap-2 min-w-0">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleId(item.factor_id)}
                      className="mt-0.5"
                    />
                    <div className="min-w-0">
                      <div className="text-xs font-bold truncate" style={{ color: 'var(--fg-primary)' }}>
                        {item.name}
                      </div>
                      <div className="text-[11px] font-mono truncate" style={{ color: 'var(--fg-muted)' }}>
                        {item.factor_id}
                      </div>
                    </div>
                  </div>
                  {item.registered ? (
                    <span className="quant-badge quant-badge-ok shrink-0">
                      <CheckCircle2 size={10} /> {item.active_version || '已入库'}
                    </span>
                  ) : (
                    <span className={`quant-badge shrink-0 ${item.data_ready ? 'quant-badge-ok' : 'quant-badge-warn'}`}>
                      {item.data_ready ? '就绪' : '缺数降级'}
                    </span>
                  )}
                </div>
                <p className="text-[11px] m-0 leading-snug" style={{ color: 'var(--fg-secondary)' }}>
                  {item.hypothesis}
                </p>
                <div className="text-[10px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                  {item.readiness_detail}
                </div>
              </label>
            );
          })}
        </div>
      )}
    </div>
  );
}
