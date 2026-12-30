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
  'browser',
];

function readAdminNavigationFromUrl(): AdminNavigationState {
  const params = new URLSearchParams(window.location.search);
  const page = params.get('admin_page');
  const evidenceWorkspace = params.get('admin_evidence');
  // Legacy URLs (?admin_page=evidence|sectors|crosswalk|overseas) gracefully fall back to 'operations'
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
  url.searchParams.delete('admin_evidence');
  url.searchParams.delete('admin_quality');
  url.searchParams.delete('admin_operations');
  url.searchParams.delete('admin_governance');
  url.searchParams.delete('admin_knowledge');
  const nextUrl = `${url.pathname}${url.search}${url.hash}`;
  if (mode === 'push') window.history.pushState(window.history.state ?? {}, '', nextUrl);
  else window.history.replaceState(window.history.state ?? {}, '', nextUrl);
}

export type AdminExternalSync = {
  page?: string;
  seq: number;
};

/**
 * T1 Guard: `isActive` ensures that when AdminPage is kept alive in background (`display: none`),
 * this hook NEVER hijacks `popstate` or rewrites the URL back to `view=admin`.
 */
export function useAdminNavigation(
  isActive = true,
  onRecordAdminNavigate?: (page: AdminWorkspacePage) => void,
  externalSync?: AdminExternalSync,
) {
  const [state, setState] = useState<AdminNavigationState>(readAdminNavigationFromUrl);
  const latest = useRef(state);
  const isActiveRef = useRef(isActive);

  useEffect(() => {
    isActiveRef.current = isActive;
    if (isActive) {
      const fromUrl = readAdminNavigationFromUrl();
      if (fromUrl.page !== latest.current.page || fromUrl.evidenceWorkspace !== latest.current.evidenceWorkspace) {
        latest.current = fromUrl;
        setState(fromUrl);
      }
    }
  }, [isActive]);

  useEffect(() => {
    if (!externalSync || externalSync.seq <= 0) return;
    const fromUrl = readAdminNavigationFromUrl();
    const targetPage: AdminWorkspacePage =
      externalSync.page && adminPages.includes(externalSync.page as AdminWorkspacePage)
        ? (externalSync.page as AdminWorkspacePage)
        : fromUrl.page;
    const nextState: AdminNavigationState = {
      page: targetPage,
      evidenceWorkspace: fromUrl.evidenceWorkspace,
    };
    if (nextState.page !== latest.current.page || nextState.evidenceWorkspace !== latest.current.evidenceWorkspace) {
      latest.current = nextState;
      setState(nextState);
    }
  }, [externalSync]);

  useEffect(() => {
    if (!isActive) return;
    if (state.page !== latest.current.page || state.evidenceWorkspace !== latest.current.evidenceWorkspace) {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    if (params.get('view') !== 'admin') return;
    syncAdminNavigationUrl(state, 'replace');
  }, [state, isActive]);

  useEffect(() => {
    const handlePopState = () => {
      if (!isActiveRef.current) return;
      const params = new URLSearchParams(window.location.search);
      if (params.get('view') !== 'admin') return;
      latest.current = readAdminNavigationFromUrl();
      setState(latest.current);
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  const update = (patch: Partial<AdminNavigationState>) => {
    const prevPage = latest.current.page;
    const nextState = { ...latest.current, ...patch };
    latest.current = nextState;
    setState(nextState);
    if (!isActiveRef.current) return;
    if (onRecordAdminNavigate) {
      if (nextState.page !== prevPage) {
        // Push the new history entry FIRST so the previous entry's URL is never overwritten
        onRecordAdminNavigate(nextState.page);
      } else {
        syncAdminNavigationUrl(nextState, 'replace');
      }
    } else {
      syncAdminNavigationUrl(nextState, 'push');
    }
  };

  return [state, update] as const;
}
