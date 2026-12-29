import { deleteJson, getJson, postJson, putJson } from './http';

export type LlmProviderKey = 'deepseek' | 'qwen' | 'volcengine_ark' | 'zhipu' | 'custom';

export interface LlmProviderPreset {
  provider: LlmProviderKey;
  label: string;
  default_base_url: string;
  default_model: string;
  default_thinking: boolean;
  default_max_tokens: number;
  default_context_window: number;
}

export interface LlmProfileItem {
  profile_id: string;
  name: string;
  provider: LlmProviderKey;
  base_url: string;
  model_name: string;
  configured: boolean;
  encryption: 'dpapi' | 'b64' | 'none';
  thinking_enabled: boolean;
  max_tokens: number;
  context_window: number;
  is_active: boolean;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface LlmRecommendedHint {
  model: string;
  mode: string;
  reason: string;
}

export interface LlmTaskRouteBinding {
  profile_id: string | null;
  backup_profile_id?: string | null;
  fallback_enabled: boolean;
  max_tokens_override: number | null;
  thinking_override: boolean | null;
  updated_at?: string;
}

export interface LlmProfilesPayload {
  store_mode: string;
  fallback_mode: string;
  updated_at: string;
  presets: LlmProviderPreset[];
  profiles: LlmProfileItem[];
  task_routes: Record<string, LlmTaskRouteBinding>;
  recommended_hints?: Record<string, LlmRecommendedHint>;
  security_note: string;
}

export interface LlmProfileMutationResponse {
  ok: boolean;
  profile?: LlmProfileItem;
  deleted?: boolean;
  profile_id?: string;
  route?: Record<string, unknown>;
  store: LlmProfilesPayload;
}

export interface LlmProfileTestResponse {
  ok: boolean;
  profile_id: string;
  provider: string;
  model_name: string;
  health_status: string;
  http_status: number | null;
  latency_ms: number;
  message: string;
}

export function fetchLlmProfiles(): Promise<LlmProfilesPayload> {
  return getJson<LlmProfilesPayload>('/api/v2/text-research/llm-profiles');
}

export function createLlmProfile(payload: {
  name: string;
  provider: LlmProviderKey;
  base_url: string;
  model_name: string;
  api_key: string;
  thinking_enabled?: boolean;
  max_tokens?: number;
  context_window?: number;
  activate?: boolean;
  notes?: string;
}): Promise<LlmProfileMutationResponse> {
  return postJson<LlmProfileMutationResponse>('/api/v2/text-research/llm-profiles', payload);
}

export function updateLlmProfile(
  profileId: string,
  payload: {
    name?: string;
    provider?: LlmProviderKey;
    base_url?: string;
    model_name?: string;
    api_key?: string;
    thinking_enabled?: boolean;
    max_tokens?: number;
    context_window?: number;
    notes?: string;
  },
): Promise<LlmProfileMutationResponse> {
  return putJson<LlmProfileMutationResponse>(
    `/api/v2/text-research/llm-profiles/${encodeURIComponent(profileId)}`,
    payload,
  );
}

export function deleteLlmProfile(profileId: string): Promise<LlmProfileMutationResponse> {
  return deleteJson<LlmProfileMutationResponse>(
    `/api/v2/text-research/llm-profiles/${encodeURIComponent(profileId)}`,
  );
}

export function activateLlmProfile(profileId: string): Promise<LlmProfileMutationResponse> {
  return postJson<LlmProfileMutationResponse>(
    `/api/v2/text-research/llm-profiles/${encodeURIComponent(profileId)}/activate`,
  );
}

export function testLlmProfileConnection(
  profileId: string,
  confirmPaidLlm: boolean,
): Promise<LlmProfileTestResponse> {
  return postJson<LlmProfileTestResponse>(
    `/api/v2/text-research/llm-profiles/${encodeURIComponent(profileId)}/test`,
    { confirm_paid_llm: confirmPaidLlm },
  );
}

export function updateLlmTaskRouting(
  taskId: string,
  payload: {
    profile_id: string | null;
    backup_profile_id?: string | null;
    fallback_enabled?: boolean;
    max_tokens_override?: number | null;
    thinking_override?: boolean | null;
  },
): Promise<LlmProfileMutationResponse> {
  return putJson<LlmProfileMutationResponse>(
    `/api/v2/text-research/llm-task-routing/${encodeURIComponent(taskId)}`,
    payload,
  );
}
