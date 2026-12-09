import { useEffect, useState } from 'react';
import { ArrowRight, CheckCircle2, Info, RefreshCw, ShieldAlert } from 'lucide-react';
import {
  fetchSectorTaxonomyCrosswalk,
  type SectorTaxonomyCrosswalk,
  type SectorTaxonomyCrosswalkOverview,
} from '../api/client';

function taxonomyLabel(value: string) {
  return value === 'shenwan' ? '申万' : value === 'ths' ? '同花顺' : value;
}

function relationLabel(value: string) {
  return ({
    exact: '精确对应',
    parent: '上位关系',
    partial: '部分对应',
    no_equivalent: '无对应项',
  } as Record<string, string>)[value] ?? value;
}

function confidenceLabel(value: string) {
  return ({ high: '高', medium: '中', low: '低' } as Record<string, string>)[value] ?? value;
}

function CrosswalkRow({ row }: { row: SectorTaxonomyCrosswalk }) {
  const evidenceRef = String(row.evidence?.evidence_ref ?? '-');
  return (
    <article className="sector-crosswalk-row">
      <div className="sector-crosswalk-side">
        <small>当前目录 · {taxonomyLabel(row.from_taxonomy)}</small>
        <strong>{row.from_sector_name}</strong>
        <span>{row.from_sector_code}</span>
      </div>
      <ArrowRight size={17} className="sector-crosswalk-arrow" />
      <div className="sector-crosswalk-side">
        <small>历史口径 · {taxonomyLabel(row.to_taxonomy)}</small>
        <strong>{row.to_sector_name ?? '无对应行业'}</strong>
        <span>{row.to_sector_code ?? '-'}</span>
      </div>
      <div className="sector-crosswalk-meta">
        <span className="sector-crosswalk-pill">{relationLabel(row.relation_type)}</span>
        <span>可信度 {confidenceLabel(row.confidence)}</span>
        <small>证据 {evidenceRef}</small>
      </div>
    </article>
  );
}

export function SectorTaxonomyCrosswalkPanel() {
  const [overview, setOverview] = useState<SectorTaxonomyCrosswalkOverview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = () => {
    setLoading(true);
    setError(null);
    fetchSectorTaxonomyCrosswalk()
      .then((response) => {
        if (!response.ok || !response.data) throw new Error(response.error ?? '口径对照读取失败');
        setOverview(response.data);
      })
      .catch((caught) => setError(caught instanceof Error ? caught.message : '口径对照读取失败'))
      .finally(() => setLoading(false));
  };

  useEffect(() => refresh(), []);

  return (
    <section className="sector-crosswalk-panel">
      <div className="source-section-heading">
        <Info size={16} />
        <span>板块口径对照</span>
        <small>只用于解释与导航，不参与量化计算</small>
      </div>

      <article className="panel sector-crosswalk-notice">
        <div className="panel-title split">
          <span><ShieldAlert size={17} /><h2>两套体系分工</h2></span>
          <button type="button" className="quiet-button" onClick={refresh} disabled={loading}>
            <RefreshCw size={14} />{loading ? '读取中' : '刷新'}
          </button>
        </div>
        <p>{overview?.notice ?? '交叉参考只用于解释和页面导航，不参与评分、收益、回测或严格准入。'}</p>
        <div className="sector-crosswalk-contract-grid">
          {(overview?.source_contract ?? []).map((source) => (
            <div className="sector-crosswalk-contract" key={source.source_id}>
              <div>
                <strong>{taxonomyLabel(source.taxonomy)}</strong>
                <span className={source.strict_historical_source ? 'crosswalk-source-strict' : 'crosswalk-source-current'}>
                  {source.strict_historical_source ? '历史严格来源' : '当前监控来源'}
                </span>
              </div>
              <small>{source.role}</small>
              <code>{source.source_id}</code>
              <div className="sector-crosswalk-allowed">{source.allowed_for.join(' · ')}</div>
            </div>
          ))}
        </div>
      </article>

      {error && <p className="quality-error">{error}</p>}
      <article className="panel">
        <div className="panel-title split">
          <span><CheckCircle2 size={17} /><h2>已审核展示映射</h2></span>
          <span className="sector-crosswalk-count">{overview?.stored_count ?? 0} 条 · 严格可用 {overview?.strict_eligible_count ?? 0} 条</span>
        </div>
        {overview?.crosswalks?.length ? (
          <div className="sector-crosswalk-list">
            {overview.crosswalks.map((row) => <CrosswalkRow key={row.crosswalk_id} row={row} />)}
          </div>
        ) : (
          <div className="sector-crosswalk-empty">
            <strong>暂无已审核映射</strong>
            <span>当前不会自动按名称猜测 SW 与 THS 的对应关系。获得可复核证据后，才允许写入展示映射。</span>
          </div>
        )}
      </article>
    </section>
  );
}
