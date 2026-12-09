import { useId, useState } from 'react';
import { Globe2, FileSearch } from 'lucide-react';
import { StandardTargetImpacts, SharedMarketImpacts } from './StandardTargetImpacts';
import { TextObservationDate, shanghaiToday } from './TextObservationDate';

export function DomainTextEvidence({ domainId }: { domainId: string }) {
  const [asOf, setAsOf] = useState(shanghaiToday);
  const [tab, setTab] = useState<'objects' | 'shared'>('objects');
  const id = useId();
  function moveTab(event: React.KeyboardEvent<HTMLButtonElement>, next: typeof tab) {
    if (['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) {
      event.preventDefault();
      const value = event.key === 'Home' ? 'objects' : event.key === 'End' ? 'shared' : next;
      setTab(value);
      requestAnimationFrame(() => document.getElementById(`${id}-${value}`)?.focus());
    }
  }
  return <section className="domain-text-evidence" aria-label="领域文本观察区">
    <div className="text-evidence-toolbar">
      <div className="text-evidence-tabs" role="tablist" aria-label="文本影响范围">
        <button id={`${id}-objects`} type="button" role="tab" tabIndex={tab==='objects' ? 0 : -1} aria-controls={`${id}-panel`} aria-selected={tab === 'objects'} onKeyDown={event => moveTab(event,'shared')} onClick={() => setTab('objects')}><FileSearch size={15} />领域对象影响</button>
        <button id={`${id}-shared`} type="button" role="tab" tabIndex={tab==='shared' ? 0 : -1} aria-controls={`${id}-panel`} aria-selected={tab === 'shared'} onKeyDown={event => moveTab(event,'objects')} onClick={() => setTab('shared')}><Globe2 size={15} />市场与宏观</button>
      </div>
      <TextObservationDate value={asOf} onChange={setAsOf} />
    </div>
    <div id={`${id}-panel`} role="tabpanel" aria-labelledby={`${id}-${tab}`}>
      {tab === 'objects' ? <StandardTargetImpacts key={domainId} targetType="domain" targetId={domainId} asOf={asOf} /> : <SharedMarketImpacts asOf={asOf} />}
    </div>
  </section>;
}
