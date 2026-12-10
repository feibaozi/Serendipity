export type SingleAgentTurnState = 'idle' | 'running' | 'succeeded' | 'failed';

export type SingleAgentTurnStatus = {
  turn_id?: string | null;
  session_id: string;
  mode?: 'new' | 'message' | null;
  model?: string | null;
  status: SingleAgentTurnState;
  started_at?: string | null;
  finished_at?: string | null;
  exit_code?: number | null;
  error_summary?: string | null;
};

export type SingleAgentClosure = {
  closed: boolean;
  closed_at?: string | null;
  note?: string | null;
};

export type SingleAgentRuntimeStatus = {
  venv_available: boolean;
  venv_source: string;
  venv_label: string;
  busy: boolean;
  active_session_id?: string | null;
  active_turn_id?: string | null;
  supported_models: string[];
};

export type SingleAgentSessionSummary = {
  session_id: string;
  phase: string;
  plan_id?: string | null;
  reviewed: boolean;
  delivered: boolean;
  closed: boolean;
  closed_at?: string | null;
  closure_note?: string | null;
  turn_state?: SingleAgentTurnState;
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
  turn_status?: SingleAgentTurnStatus | null;
  closure?: SingleAgentClosure | null;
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

async function requestSingleAgent<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(`/api/v2/single-agent/${path}`, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(String(body.detail || `HTTP ${response.status}`));
  }
  const payload = await response.json();
  return payload.data as T;
}

export function fetchSingleAgentRuntimeStatus(signal?: AbortSignal) {
  return requestSingleAgent<SingleAgentRuntimeStatus>('runtime-status', { signal });
}

export function fetchSingleAgentSessions(signal?: AbortSignal) {
  return requestSingleAgent<{ root: string; items: SingleAgentSessionSummary[] }>('sessions', { signal });
}

export function fetchSingleAgentSession(sessionId: string, signal?: AbortSignal) {
  return requestSingleAgent<SingleAgentSessionDetail>(`sessions/${encodeURIComponent(sessionId)}`, { signal });
}

export function fetchSingleAgentTurnStatus(sessionId: string, signal?: AbortSignal) {
  return requestSingleAgent<SingleAgentTurnStatus>(
    `sessions/${encodeURIComponent(sessionId)}/turn-status`,
    { signal },
  );
}

export function createSingleAgentSession(payload: {
  session_id?: string;
  question: string;
  model?: string;
  confirm_paid_llm: boolean;
  context_meta?: { title?: string; source?: string };
}) {
  return requestSingleAgent<{ session_id: string; turn_status: SingleAgentTurnStatus }>('sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function postSingleAgentMessage(
  sessionId: string,
  payload: {
    text: string;
    model?: string;
    confirm_paid_llm: boolean;
  },
) {
  return requestSingleAgent<{ session_id: string; turn_status: SingleAgentTurnStatus }>(
    `sessions/${encodeURIComponent(sessionId)}/messages`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  );
}

export function closeSingleAgentSession(
  sessionId: string,
  payload: { confirmed: boolean; note?: string },
) {
  return requestSingleAgent<SingleAgentClosure>(
    `sessions/${encodeURIComponent(sessionId)}/close`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  );
}

export function executeSingleAgentPlan(
  sessionId: string,
  payload: { plan_id: string; approved: boolean; start: boolean },
) {
  return requestSingleAgent<Record<string, unknown>>(
    `sessions/${encodeURIComponent(sessionId)}/execute`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  );
}

export function fetchSingleAgentCatalogue(signal?: AbortSignal) {
  return requestSingleAgent<SingleAgentCatalogue>('catalogue', { signal });
}

export function singleAgentArtifactUrl(sessionId: string, filename: string): string {
  return `/api/v2/single-agent/sessions/${encodeURIComponent(sessionId)}/artifacts/${filename
    .split('/')
    .map(encodeURIComponent)
    .join('/')}`;
}
