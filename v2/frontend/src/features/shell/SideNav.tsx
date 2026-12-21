import {
  BarChart3,
  Cpu,
  Network,
  Newspaper,
  Target,
} from 'lucide-react';
import type { HealthResponse } from '../../api/client';
import { PRIMARY_ZONES, primaryZoneForView, type PrimaryZoneKey, type ViewKey } from './navigation';

interface SideNavProps {
  view: ViewKey;
  health: HealthResponse | null;
  onChangeView: (next: ViewKey) => void;
}

function zoneIcon(id: PrimaryZoneKey) {
  switch (id) {
    case 'workspace':
      return <BarChart3 size={18} />;
    case 'domain':
      return <Network size={18} />;
    case 'news':
      return <Newspaper size={18} />;
    case 'stock':
      return <Target size={18} />;
    case 'quant':
      return <Cpu size={18} />;
  }
}

export function SideNav({ view, health, onChangeView }: SideNavProps) {
  const activeZone = primaryZoneForView(view);

  return (
    <aside className="side-nav" data-testid="os-side-nav">
      <div className="brand-mark">
        <span>OS</span>
        <strong>Serendipity OS</strong>
      </div>
      <nav aria-label="五大认知主战区" data-testid="os-primary-nav">
        {PRIMARY_ZONES.map((zone) => (
          <button
            className={activeZone === zone.id ? 'active' : ''}
            key={zone.id}
            type="button"
            data-nav-zone={zone.id}
            onClick={() => onChangeView(zone.id)}
            title={zone.shortDesc}
          >
            {zoneIcon(zone.id)}
            <span>{zone.label}</span>
          </button>
        ))}
      </nav>
      <div className="api-state">
        <span className={health?.ok ? 'status-dot' : 'status-dot muted-dot'} />
        <strong>{health?.ok ? 'API 已连接' : 'API 未连接'}</strong>
        <small>{health?.version ?? '-'}</small>
      </div>
    </aside>
  );
}
