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

export interface SubjectResearchNotesPayload {
  subject_type: ResearchNoteSubjectType;
  subject_key: string;
  note_markdown: string;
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
  noteMarkdown: string,
): Promise<
  ApiResponse<{
    subject_type: ResearchNoteSubjectType;
    subject_key: string;
    note_markdown: string;
    updated_at: string;
  }>
> {
  return putJson(
    `/api/v2/research-notes/${encodeURIComponent(subjectType)}/${encodeURIComponent(subjectKey)}`,
    { note_markdown: noteMarkdown },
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
