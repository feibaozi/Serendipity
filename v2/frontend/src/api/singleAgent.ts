export type SingleAgentSessionSummary = {
  session_id: string;
  phase: string;
  plan_id?: string | null;
  reviewed: boolean;
  delivered: boolean;
  closed: boolean;
  research_purpose?: string | null;
  artifact_count: number;
  execution_state?: string | null;
  updated_at: string;
};

export type SingleAgentArtifact = {
  path: string;
  bytes: number;
  sha256: string;
};

export type SingleAgentSessionDetail = {
  summary: SingleAgentSessionSummary;
  plan?: {
    plan_id: string;
    research_purpose?: string | null;
    limitations?: string[] | null;
    synthetic_trial?: Record<string, unknown> | null;
    facts?: Record<string, unknown> | null;
    code_files?: Record<string, string>;
  } | null;
  execution?: {
    state: string;
    plan_id: string;
    approved?: boolean;
    start?: boolean;
    method_version?: string;
    inputs?: string[];
    artifacts?: SingleAgentArtifact[];
  } | null;
  review?: Record<string, unknown> | null;
  answer?: string | null;
  delivered_execution?: string | null;
};

export type SingleAgentCatalogueProduct = {
  product_id: string;
  domain?: string;
  purpose: string;
  publication_id: number;
  pause_reason?: string | null;
  enabled?: boolean;
  platform_updated_at?: string | null;
  symbols: string[];
  symbol_count: number;
  start: string;
  end: string;
  columns: Record<string, string>;
  keys: string[];
  store_kind?: string;
  limitations?: string[];
};

export type SingleAgentCatalogue = {
  status: string;
  store_kind?: string;
  products: SingleAgentCatalogueProduct[];
  prepare_input?: Record<string, unknown>;
  detail?: string;
};

async function readSingleAgent<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v2/single-agent/${path}`, { signal });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(String(body.detail || `HTTP ${response.status}`));
  }
  const payload = await response.json();
  return payload.data as T;
}

export function fetchSingleAgentSessions(signal?: AbortSignal) {
  return readSingleAgent<{ root: string; items: SingleAgentSessionSummary[] }>('sessions', signal);
}

export function fetchSingleAgentSession(sessionId: string, signal?: AbortSignal) {
  return readSingleAgent<SingleAgentSessionDetail>(`sessions/${encodeURIComponent(sessionId)}`, signal);
}

export function fetchSingleAgentCatalogue(signal?: AbortSignal) {
  return readSingleAgent<SingleAgentCatalogue>('catalogue', signal);
}

export function singleAgentArtifactUrl(sessionId: string, filename: string): string {
  return `/api/v2/single-agent/sessions/${encodeURIComponent(sessionId)}/artifacts/${filename
    .split('/')
    .map(encodeURIComponent)
    .join('/')}`;
}
