import React, { useEffect, useState } from 'react';
import { BarChart3 } from 'lucide-react';
import { fetchQuantStockReference, type QuantStockReferenceResponse } from '../../api/quant';

interface StockQuantReferenceCardProps {
  symbol: string;
}

/**
 * Read-only collapsible Quant Studio reference card mounted on Stock Research view (ADR-05).
 * Strictly read-only: displays 8 Lite-Barra style percentiles & active paper holdings
 * without altering or overriding subjective stock_fact_rule_v3 total scores.
 */
export function StockQuantReferenceCard({ symbol }: StockQuantReferenceCardProps) {
  const [data, setData] = useState<QuantStockReferenceResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const clean = symbol.trim();
    if (!clean) {
      setData(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    fetchQuantStockReference(clean)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch(() => {
        if (!cancelled) setData(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [symbol]);

  if (!symbol.trim()) return null;

  return (
    <details className="quant-section-card" data-testid="stock-quant-reference-card" style={{ marginTop: 12 }}>
      <summary style={{ cursor: 'pointer', fontWeight: 600, fontSize: 13, display: 'flex', alignItems: 'center', gap: 6 }}>
        <BarChart3 size={14} />
        <span>量化因子分位与 Lite-Barra 风格参考（ADR-05 只读 · 不修改主观总分）</span>
        {data?.as_of_day && (
          <span style={{ fontSize: 11.5, fontWeight: 400, color: 'var(--fg-muted)', marginLeft: 'auto' }}>
            截面日 {data.as_of_day} · 模拟盘持仓 {data.paper_holdings.length} 个
          </span>
        )}
      </summary>

      <div style={{ marginTop: 10 }}>
        {loading ? (
          <div style={{ fontSize: 12, color: 'var(--fg-muted)' }}>加载只读量化风格分位中…</div>
        ) : !data || data.style_exposures.length === 0 ? (
          <div style={{ fontSize: 12, color: 'var(--fg-muted)' }}>
            暂无该标的的 Lite-Barra 风格因子缓存（可在「量化工作坊」刷新 8 风格缓存）。
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 8 }}>
            {data.style_exposures.map((s) => (
              <div
                key={s.factor_id}
                style={{
                  padding: '7px 10px',
                  borderRadius: 8,
                  border: '1px solid var(--border-subtle, rgba(148,163,184,0.22))',
                  fontSize: 12,
                }}
              >
                <div style={{ color: 'var(--fg-muted)', fontSize: 11 }}>{s.name}</div>
                <div style={{ fontWeight: 600, marginTop: 2 }}>
                  分位 {s.percentile.toFixed(1)}% · z={s.z_score >= 0 ? `+${s.z_score.toFixed(2)}` : s.z_score.toFixed(2)}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </details>
  );
}
