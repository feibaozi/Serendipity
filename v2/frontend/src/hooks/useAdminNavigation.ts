import { useEffect, useRef, useState } from 'react';
import type { AdminWorkspacePage } from '../components/admin/AdminWorkspaceNav';

export type AdminEvidenceWorkspace = 'impacts' | 'records';

export type AdminNavigationState = {
  page: AdminWorkspacePage;
  evidenceWorkspace: AdminEvidenceWorkspace;
};

const adminPages: AdminWorkspacePage[] = [
  'operations',
  'routes',
  'evidence',
  'browser',
  'sectors',
  'crosswalk',
  'overseas',
];

function readAdminNavigationFromUrl(): AdminNavigationState {
  const params = new URLSearchParams(window.location.search);
  const page = params.get('admin_page');
  const evidenceWorkspace = params.get('admin_evidence');
  return {
    page: page && adminPages.includes(page as AdminWorkspacePage) ? (page as AdminWorkspacePage) : 'operations',
    evidenceWorkspace: evidenceWorkspace === 'records' ? 'records' : 'impacts',
  };
}

function syncAdminNavigationUrl(state: AdminNavigationState, mode: 'replace' | 'push' = 'replace') {
  const url = new URL(window.location.href);
  url.searchParams.set('view', 'admin');
  url.searchParams.delete('section');
  url.searchParams.set('admin_page', state.page);
  url.searchParams.set('admin_evidence', state.evidenceWorkspace);
  url.searchParams.delete('admin_quality');
  url.searchParams.delete('admin_operations');
  url.searchParams.delete('admin_governance');
  url.searchParams.delete('admin_knowledge');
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
