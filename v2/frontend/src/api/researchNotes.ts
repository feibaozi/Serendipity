import { deleteJson, getJson, postJson, putJson, type ApiResponse } from './http';

export type ResearchNoteSubjectType =
  | 'domain'
  | 'chain_node'
  | 'standard_object'
  | 'stock'
  | 'research_event';

export type ExternalSignalCategory =
  | 'commodity'
  | 'shipping_energy'
  | 'us_equity'
  | 'hk_ccass'
  | 'tariff_sanction'
  | 'macro_rate';

export interface ExternalSignalLinkItem {
  link_id: number;
  subject_type: ResearchNoteSubjectType;
  subject_key: string;
  source_category: ExternalSignalCategory;
  source_key: string;
  display_label: string;
  rationale_note: string;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export type ThesisStatus = 'tracking' | 'validated' | 'invalidated';

export interface StructuredThesis {
  core_thesis: string[];
  tracking_metrics: string[];
  target_valuation: string;
  kill_criteria: string[];
  status: ThesisStatus;
}

export interface SubjectResearchNotesPayload {
  subject_type: ResearchNoteSubjectType;
  subject_key: string;
  note_markdown: string;
  thesis: StructuredThesis | null;
  updated_at: string | null;
  signals: ExternalSignalLinkItem[];
  writes_performed: boolean;
  llm_calls: number;
}

export async function fetchSubjectResearchNotes(
  subjectType: ResearchNoteSubjectType,
  subjectKey: string,
): Promise<ApiResponse<SubjectResearchNotesPayload>> {
  return getJson<ApiResponse<SubjectResearchNotesPayload>>(
    `/api/v2/research-notes/${encodeURIComponent(subjectType)}/${encodeURIComponent(subjectKey)}`,
  );
}

export async function saveSubjectResearchNote(
  subjectType: ResearchNoteSubjectType,
  subjectKey: string,
  noteMarkdown?: string,
  thesis?: StructuredThesis | null,
): Promise<
  ApiResponse<{
    subject_type: ResearchNoteSubjectType;
    subject_key: string;
    note_markdown: string;
    thesis: StructuredThesis | null;
    updated_at: string;
  }>
> {
  const body: Record<string, unknown> = {};
  if (noteMarkdown !== undefined) body.note_markdown = noteMarkdown;
  if (thesis !== undefined) body.thesis = thesis;
  return putJson(
    `/api/v2/research-notes/${encodeURIComponent(subjectType)}/${encodeURIComponent(subjectKey)}`,
    body,
  );
}

export async function upsertSubjectExternalSignal(
  subjectType: ResearchNoteSubjectType,
  subjectKey: string,
  payload: {
    source_category: ExternalSignalCategory;
    source_key: string;
    display_label: string;
    rationale_note?: string;
    sort_order?: number;
  },
): Promise<ApiResponse<{ signal: ExternalSignalLinkItem }>> {
  return postJson(
    `/api/v2/research-notes/${encodeURIComponent(subjectType)}/${encodeURIComponent(subjectKey)}/signals`,
    payload,
  );
}

export async function deleteSubjectExternalSignal(
  subjectType: ResearchNoteSubjectType,
  subjectKey: string,
  linkId: number,
): Promise<ApiResponse<{ deleted: boolean; link_id: number }>> {
  return deleteJson(
    `/api/v2/research-notes/${encodeURIComponent(subjectType)}/${encodeURIComponent(subjectKey)}/signals/${linkId}`,
  );
}
