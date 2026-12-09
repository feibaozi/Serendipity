import { useEffect, useRef, useState } from 'react';
import type { AdminWorkspacePage } from '../components/admin/AdminWorkspaceNav';
import type { QualityWorkspacePage } from '../components/admin/QualityWorkspaceNav';

export type AdminOperationsWorkspace = 'daily_update' | 'news_import';
export type AdminGovernanceWorkspace = 'source_overview' | 'source_probe';
export type AdminEvidenceWorkspace = 'impacts' | 'records' | 'knowledge';
export type AdminKnowledgeTool = 'provenance' | 'obsidian' | 'obsidian-impact' | 'affected' | 'lint' | 'patch';

export type AdminNavigationState = {
  page: AdminWorkspacePage;
  qualityWorkspace: QualityWorkspacePage;
  operationsWorkspace: AdminOperationsWorkspace;
  governanceWorkspace: AdminGovernanceWorkspace;
  evidenceWorkspace: AdminEvidenceWorkspace;
  knowledgeTool: AdminKnowledgeTool;
};

const adminPages: AdminWorkspacePage[] = ['operations', 'routes', 'quality', 'governance', 'evidence', 'browser', 'sectors', 'crosswalk', 'ledger', 'overseas'];
const qualityWorkspaces: QualityWorkspacePage[] = ['summary', 'operations', 'coverage', 'analysis', 'backfill'];

function readAdminNavigationFromUrl(): AdminNavigationState {
  const params = new URLSearchParams(window.location.search);
  const page = params.get('admin_page');
  const qualityWorkspace = params.get('admin_quality');
  const operationsWorkspace = params.get('admin_operations');
  const governanceWorkspace = params.get('admin_governance');
  const evidenceWorkspace = params.get('admin_evidence');
  const knowledgeTool = params.get('admin_knowledge');
  return {
    page: page && adminPages.includes(page as AdminWorkspacePage) ? page as AdminWorkspacePage : 'operations',
    qualityWorkspace: qualityWorkspace && qualityWorkspaces.includes(qualityWorkspace as QualityWorkspacePage)
      ? qualityWorkspace as QualityWorkspacePage
      : 'summary',
    operationsWorkspace: operationsWorkspace === 'news_import' ? operationsWorkspace : 'daily_update',
    governanceWorkspace: governanceWorkspace === 'source_probe' ? 'source_probe' : 'source_overview',
    evidenceWorkspace: evidenceWorkspace === 'records' || evidenceWorkspace === 'knowledge' ? evidenceWorkspace : 'impacts',
    knowledgeTool: ['provenance','obsidian','obsidian-impact','affected','lint','patch'].includes(knowledgeTool || '') ? knowledgeTool as AdminKnowledgeTool : 'provenance',
  };
}

function syncAdminNavigationUrl(state: AdminNavigationState, mode: 'replace' | 'push' = 'replace') {
  const url = new URL(window.location.href);
  url.searchParams.set('view', 'admin');
  url.searchParams.delete('section');
  url.searchParams.set('admin_page', state.page);
  url.searchParams.set('admin_quality', state.qualityWorkspace);
  url.searchParams.set('admin_operations', state.operationsWorkspace);
  url.searchParams.set('admin_governance', state.governanceWorkspace);
  url.searchParams.set('admin_evidence', state.evidenceWorkspace);
  url.searchParams.set('admin_knowledge', state.knowledgeTool);
  const nextUrl = `${url.pathname}${url.search}${url.hash}`;
  if (mode === 'push') window.history.pushState({}, '', nextUrl);
  else window.history.replaceState({}, '', nextUrl);
}

export function useAdminNavigation() {
  const [state, setState] = useState<AdminNavigationState>(readAdminNavigationFromUrl);
  const latest = useRef(state);

  useEffect(() => {
    syncAdminNavigationUrl(state);
  }, [state]);

  useEffect(() => {
    const handlePopState = () => {
      latest.current = readAdminNavigationFromUrl();
      setState(latest.current);
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  const update = (patch: Partial<AdminNavigationState>) => {
    const nextState = { ...latest.current, ...patch };
    latest.current = nextState;
    setState(nextState);
    syncAdminNavigationUrl(nextState, 'push');
  };

  return [state, update] as const;
}
