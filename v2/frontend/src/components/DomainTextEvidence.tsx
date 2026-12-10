import { useState } from 'react';
import { Globe2, FileSearch } from 'lucide-react';
import type { ThemeSummary } from '../api/client';
import { StandardTargetImpacts, SharedMarketImpacts } from './StandardTargetImpacts';
import { TextObservationDate, shanghaiToday } from './TextObservationDate';
import { FluidTabs } from './ui';

export function DomainTextEvidence({
  domainId,
  themes,
  onPickStock,
}: {
  domainId: string;
  themes?: ThemeSummary[];
  onPickStock?: (stockCode: string) => void;
}) {
  const [asOf, setAsOf] = useState(shanghaiToday);
  const [tab, setTab] = useState<'objects' | 'shared'>('objects');

  return (
    <section className="domain-text-evidence space-y-3" aria-label="领域文本观察区">
      <div className="text-evidence-toolbar flex flex-wrap items-center justify-between gap-2">
        <FluidTabs<'objects' | 'shared'>
          options={[
            { id: 'objects', label: '领域对象影响', icon: <FileSearch size={14} /> },
            { id: 'shared', label: '市场与宏观', icon: <Globe2 size={14} /> },
          ]}
          value={tab}
          onChange={setTab}
          ariaLabel="文本影响范围"
          layoutId={`domain-text-tabs-${domainId}`}
        />
        <TextObservationDate value={asOf} onChange={setAsOf} />
      </div>
      <div>
        {tab === 'objects' ? (
          <StandardTargetImpacts
            key={domainId}
            targetType="domain"
            targetId={domainId}
            asOf={asOf}
            themes={themes}
            onPickStock={onPickStock}
          />
        ) : (
          <SharedMarketImpacts asOf={asOf} />
        )}
      </div>
    </section>
  );
}
