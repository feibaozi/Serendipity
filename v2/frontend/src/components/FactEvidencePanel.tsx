import { AlertTriangle, CheckCircle2, RefreshCw } from 'lucide-react';
import { useEffect, useState } from 'react';

import { fetchFactEvidence, type FactEvidenceData, type FactEvidenceLayer } from '../api/client';

function statusLabel(status: string) {
  return {
    passed: '完整',
    partial: '部分',
    missing: '缺失',
    failed: '失败',
    not_applicable: '当日无事件',
    unknown: '未知',
  }[status] || status;
}

function statusClass(status: string) {
  return status === 'passed' || status === 'not_applicable' ? 'is-passed' : status === 'partial' ? 'is-partial' : 'is-blocked';
}

function valueText(value: unknown) {
  return value === null || value === undefined || value === '' ? '-' : String(value);
}

function layerSummary(layer: FactEvidenceLayer) {
  if (layer.status === 'not_applicable') return layer.note || '当日没有公司行动记录。';
  if (layer.missing_fields.length) return `缺失字段：${layer.missing_fields.join('、')}`;
  if (layer.truncated) return `展示前 ${layer.row_count} 行，实际结果超过当前样本上限。`;
  return `${layer.row_count} 行 · ${layer.source_ids.join('、') || '来源未标注'}`;
}

function previewRow(row: Record<string, unknown>) {
  const keys = [
    'stock_code', 'stock_name', 'series_id', 'series_name', 'close', 'net_mf_amount',
    'turnover_rate', 'pe_ttm', 'pb', 'adj_factor', 'value', 'north_money', 'south_money',
    'ggt_ss', 'ggt_sz', 'hgt', 'sgt', 'open', 'high', 'low', 'amount', 'volume',
  ];
  return keys
    .filter((key) => row[key] !== undefined && row[key] !== null && row[key] !== '')
    .slice(0, 5)
    .map((key) => `${key} ${valueText(row[key])}`)
    .join(' · ');
}

export function FactEvidencePanel({
  stockCode,
  tradeDate,
  title = '事实数据依据',
  initialData = null,
  loadWhenMissing = true,
}: {
  stockCode?: string;
  tradeDate?: string;
  title?: string;
  initialData?: FactEvidenceData | null;
  loadWhenMissing?: boolean;
}) {
  const [data, setData] = useState<FactEvidenceData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  function load() {
    setLoading(true);
    setError(null);
    fetchFactEvidence(tradeDate, stockCode)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取事实依据失败');
        setData(result.data);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    if (initialData) {
      setData(initialData);
      setError(null);
      setLoading(false);
      return;
    }
    if (!loadWhenMissing) {
      setData(null);
      setError(null);
      setLoading(false);
      return;
    }
    load();
  }, [stockCode, tradeDate, initialData, loadWhenMissing]);

  return (
    <article className="panel fact-evidence-panel">
      <div className="panel-title split">
        <span>
          <CheckCircle2 size={18} />
          <h2>{title}</h2>
        </span>
        <button type="button" className="quiet-button" onClick={load} disabled={loading} title="刷新事实数据">
          <RefreshCw size={14} className={loading ? 'spin' : ''} />
          刷新
        </button>
      </div>
      {loading && <p className="muted">正在读取指定交易日的事实数据…</p>}
      {error && <p className="fact-evidence-error"><AlertTriangle size={14} />{error}</p>}
      {data && (
        <>
          <div className="fact-evidence-meta">
            <span>事实日 {data.trade_date}</span>
            <span>范围 {data.stock_code || '市场样本'}</span>
            <strong className={statusClass(data.status)}>整体{statusLabel(data.status)}</strong>
          </div>
          <div className="fact-evidence-grid">
            {Object.values(data.facts).map((layer) => (
              <details className="fact-evidence-layer" key={layer.key}>
                <summary>
                  <span>{layer.label}</span>
                  <em className={statusClass(layer.status)}>{statusLabel(layer.status)}</em>
                </summary>
                <small>{layerSummary(layer)}</small>
                {layer.rows.slice(0, 3).map((row, index) => (
                  <p key={`${layer.key}-${index}`}>{previewRow(row) || '已记录，但没有可展示字段'}</p>
                ))}
              </details>
            ))}
          </div>
          <small className="fact-evidence-policy">{data.source_policy}</small>
        </>
      )}
    </article>
  );
}
