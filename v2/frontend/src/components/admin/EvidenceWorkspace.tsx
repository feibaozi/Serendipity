import { lazy, Suspense } from 'react';
import { BookOpen, FileDiff, FileSearch, FolderTree, Link2, ScanLine, ListChecks } from 'lucide-react';
import { StandardEvidencePanel } from './StandardEvidencePanel';
import { AdminSubWorkspaceNav } from './AdminSubWorkspaceNav';
import { StandardProcessingRecords } from './StandardProcessingRecords';
import type { AdminEvidenceWorkspace, AdminKnowledgeTool } from '../../hooks/useAdminNavigation';

const EvidenceGraphPanel = lazy(() => import('./EvidenceGraphPanel').then(m => ({ default: m.EvidenceGraphPanel })));
const EvidenceAffectedPagesPanel = lazy(() => import('./EvidenceAffectedPagesPanel').then(m => ({ default: m.EvidenceAffectedPagesPanel })));
const EvidenceVaultLintPanel = lazy(() => import('./EvidenceVaultLintPanel').then(m => ({ default: m.EvidenceVaultLintPanel })));
const EvidenceKnowledgePatchPanel = lazy(() => import('./EvidenceKnowledgePatchPanel').then(m => ({ default: m.EvidenceKnowledgePatchPanel })));
const ObsidianSourcePreviewPanel = lazy(() => import('./ObsidianSourcePreviewPanel').then(m => ({ default: m.ObsidianSourcePreviewPanel })));
const ObsidianImpactSummaryPanel = lazy(() => import('./ObsidianImpactSummaryPanel').then(m => ({ default: m.ObsidianImpactSummaryPanel })));

export function EvidenceWorkspace({ mode, tool, onModeChange, onToolChange }: {
  mode: AdminEvidenceWorkspace; tool: AdminKnowledgeTool;
  onModeChange: (mode: AdminEvidenceWorkspace) => void; onToolChange: (tool: AdminKnowledgeTool) => void;
}) {
  return <section className="evidence-workspace">
    <AdminSubWorkspaceNav title="证据与文本" subtitle="" activeKey={mode}
      onSelect={key => onModeChange(key as AdminEvidenceWorkspace)}
      panelIds={{ impacts: 'evidence-impacts', records: 'evidence-records', knowledge: 'evidence-knowledge' }}
      items={[
        { key: 'impacts', label: '文本影响', hint: '标准对象影响与市场解释', icon: FileSearch },
        { key: 'records', label: '处理记录', hint: '已保存的定向筛选、精读与准入', icon: ListChecks },
        { key: 'knowledge', label: '知识维护', hint: '知识出处与Vault维护', icon: BookOpen },
      ]} />
    {mode === 'impacts' ? <div id="evidence-impacts" role="tabpanel" aria-label="文本影响"><StandardEvidencePanel /></div>
      : mode === 'records' ? <div id="evidence-records" role="tabpanel" aria-label="处理记录"><StandardProcessingRecords /></div>
      : <div id="evidence-knowledge" role="tabpanel" aria-label="知识维护">
        <AdminSubWorkspaceNav title="知识维护" subtitle="" activeKey={tool} onSelect={key => onToolChange(key as AdminKnowledgeTool)}
          panelIds={Object.fromEntries(['provenance','obsidian','obsidian-impact','affected','lint','patch'].map(key => [key, `knowledge-${key}`]))}
          items={[
            { key: 'provenance', label: '知识出处', hint: '已有知识及其原文依据', icon: Link2 },
            { key: 'obsidian', label: '源页预览', hint: 'Obsidian源页预览', icon: BookOpen },
            { key: 'obsidian-impact', label: '对象摘要', hint: 'Obsidian对象摘要', icon: BookOpen },
            { key: 'affected', label: '受影响页面', hint: '知识引用页面', icon: FolderTree },
            { key: 'lint', label: '健康检查', hint: 'Vault健康检查', icon: ScanLine },
            { key: 'patch', label: '变更集', hint: '知识变更集预览', icon: FileDiff },
          ]} />
        <div id={`knowledge-${tool}`} role="tabpanel">
          <Suspense fallback={<p role="status">正在读取知识工具…</p>}>
            {tool === 'provenance' ? <EvidenceGraphPanel /> : tool === 'obsidian' ? <ObsidianSourcePreviewPanel />
              : tool === 'obsidian-impact' ? <ObsidianImpactSummaryPanel /> : tool === 'affected' ? <EvidenceAffectedPagesPanel />
              : tool === 'lint' ? <EvidenceVaultLintPanel /> : <EvidenceKnowledgePatchPanel />}
          </Suspense>
        </div>
      </div>}
  </section>;
}
