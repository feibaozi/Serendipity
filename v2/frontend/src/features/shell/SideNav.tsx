import {
  Activity,
  BarChart3,
  CalendarClock,
  Cpu,
  Database,
  LineChart,
  Network,
  Newspaper,
  Target,
} from 'lucide-react';
import type { HealthResponse } from '../../api/client';
import { viewLabels, type ViewKey } from './navigation';

interface SideNavProps {
  view: ViewKey;
  health: HealthResponse | null;
  onChangeView: (next: ViewKey) => void;
}

export function SideNav({ view, health, onChangeView }: SideNavProps) {
  return (
    <aside className="side-nav">
      <div className="brand-mark">
        <span>S2</span>
        <strong>Serendipity V2</strong>
      </div>
      <nav>
        {(Object.keys(viewLabels) as ViewKey[]).map((key) => (
          <button
            className={view === key ? 'active' : ''}
            key={key}
            type="button"
            onClick={() => onChangeView(key)}
          >
            {key === 'workspace' && <BarChart3 size={18} />}
            {key === 'discovery' && <Activity size={18} />}
            {key === 'domain' && <Network size={18} />}
            {key === 'stock' && <Target size={18} />}
            {key === 'news' && <Newspaper size={18} />}
            {key === 'research' && <CalendarClock size={18} />}
            {key === 'backtest' && <LineChart size={18} />}
            {key === 'quant' && <Cpu size={18} />}
            {key === 'admin' && <Database size={18} />}
            {viewLabels[key]}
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
