import { FileSearch, ListChecks } from 'lucide-react';
import { StandardEvidencePanel } from './StandardEvidencePanel';
import { AdminSubWorkspaceNav } from './AdminSubWorkspaceNav';
import { StandardProcessingRecords } from './StandardProcessingRecords';
import type { AdminEvidenceWorkspace } from '../../hooks/useAdminNavigation';

export function EvidenceWorkspace({ mode, onModeChange }: {
  mode: AdminEvidenceWorkspace;
  onModeChange: (mode: AdminEvidenceWorkspace) => void;
}) {
  return <section className="evidence-workspace">
    <AdminSubWorkspaceNav title="证据与文本" subtitle="" activeKey={mode}
      onSelect={key => onModeChange(key as AdminEvidenceWorkspace)}
      panelIds={{ impacts: 'evidence-impacts', records: 'evidence-records' }}
      items={[
        { key: 'impacts', label: '文本影响', hint: '标准对象影响与市场解释', icon: FileSearch },
        { key: 'records', label: '处理记录', hint: '已保存的定向筛选、精读与准入', icon: ListChecks },
      ]} />
    {mode === 'impacts'
      ? <div id="evidence-impacts" role="tabpanel" aria-label="文本影响"><StandardEvidencePanel /></div>
      : <div id="evidence-records" role="tabpanel" aria-label="处理记录"><StandardProcessingRecords /></div>}
  </section>;
}
