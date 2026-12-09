import { useEffect, useState } from 'react';
import { fetchDomains, type DomainListItem } from '../../api/client';
import { SharedMarketImpacts } from '../StandardTargetImpacts';
import { DomainTextEvidence } from '../DomainTextEvidence';

export function StandardEvidencePanel() {
  const [domains, setDomains] = useState<DomainListItem[]>([]);
  const [domainId, setDomainId] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    fetchDomains().then(response => {
      if (!active) return;
      if (!response.ok || !response.data) throw new Error(response.error || '领域读取失败');
      setDomains(response.data);
    }).catch(reason => { if (active) setError(String(reason)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  return <section className="standard-evidence-panel" aria-label="标准文本证据">
    <div className="filter-row">
      <label>领域<select value={domainId} onChange={event => setDomainId(event.target.value)}>
        <option value="">请选择领域</option>
        {domains.map(domain => <option key={domain.domain_id} value={domain.domain_id}>{domain.name}</option>)}
      </select></label>
    </div>
    {error ? <p role="alert">{error}</p> : loading ? <p role="status">正在读取领域…</p>
      : !domains.length ? <p>尚未创建领域。</p> : null}
    {domainId ? <DomainTextEvidence key={domainId} domainId={domainId} /> : <SharedMarketImpacts />}
  </section>;
}
