import { deleteJson, getJson, postJson, putJson } from './http';
import type { ApiResponse } from './http';
import type {
  CompareCatalogData,
  ComparePresetCreatePayload,
  ComparePresetItem,
  ComparePresetListData,
  ComparePresetUpdatePayload,
  CompareResolveGroupData,
  CompareResolveGroupPayload,
} from './stocks';

export function fetchCompareCatalog(): Promise<ApiResponse<CompareCatalogData>> {
  return getJson<ApiResponse<CompareCatalogData>>('/api/v2/stocks/compare/catalog');
}

export function resolveCompareGroup(
  payload: CompareResolveGroupPayload,
): Promise<ApiResponse<CompareResolveGroupData>> {
  return postJson<ApiResponse<CompareResolveGroupData>>('/api/v2/stocks/compare/resolve-group', payload);
}

export function listComparePresets(): Promise<ApiResponse<ComparePresetListData>> {
  return getJson<ApiResponse<ComparePresetListData>>('/api/v2/stocks/compare/presets');
}

export function createComparePreset(
  payload: ComparePresetCreatePayload,
): Promise<ApiResponse<ComparePresetItem>> {
  return postJson<ApiResponse<ComparePresetItem>>('/api/v2/stocks/compare/presets', payload);
}

export function updateComparePreset(
  presetId: number,
  payload: ComparePresetUpdatePayload,
): Promise<ApiResponse<ComparePresetItem>> {
  return putJson<ApiResponse<ComparePresetItem>>(`/api/v2/stocks/compare/presets/${presetId}`, payload);
}

export function deleteComparePreset(
  presetId: number,
): Promise<ApiResponse<{ deleted: boolean; preset_id: number; llm_calls: number }>> {
  return deleteJson<ApiResponse<{ deleted: boolean; preset_id: number; llm_calls: number }>>(
    `/api/v2/stocks/compare/presets/${presetId}`,
  );
}
