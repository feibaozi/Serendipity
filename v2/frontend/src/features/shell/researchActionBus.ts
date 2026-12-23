import { fetchGlobalRefSnapshots, type GlobalRefCategory } from '../../api/globalRef';
import { fetchSubjectResearchNotes, type ResearchNoteSubjectType } from '../../api/researchNotes';
import {
  buildObsidianResearchCard,
  copyTextToClipboard,
  type ObsidianCardFact,
  type ObsidianExternalSignal,
} from '../../utils/obsidianCard';

export interface ResearchActionPayload {
  kind: 'stock' | 'sector' | 'theme' | 'object' | 'news';
  title: string;
  sourceSurface: string;
  summary?: string;
  tradeDate?: string;
  availableDate?: string;
  asOf?: string;
  domainId?: string;
  objectId?: string;
  boardCode?: string;
  symbols?: string[];
  facts?: ObsidianCardFact[];
  citations?: string[];
  promptHint?: string;
  noteSubject?: { subjectType: ResearchNoteSubjectType; subjectKey: string };
}

function buildDefaultSingleAgentPrompt(payload: ResearchActionPayload): string {
  const parts: string[] = [
    `请基于 Serendipity 本地 QDC 事实数据，对「${payload.title}」进行独立定量核验与反证分析：`,
  ];
  if (payload.tradeDate) parts.push(`- 目标交易日：${payload.tradeDate}`);
  if (payload.boardCode) parts.push(`- 关联东财板块：${payload.boardCode}`);
  if (payload.domainId) parts.push(`- 关联研究领域：${payload.domainId}`);
  if (payload.symbols && payload.symbols.length > 0) {
    parts.push(`- 关联标的：${payload.symbols.slice(0, 10).join(', ')}`);
  }
  if (payload.summary) parts.push(`- 背景摘要：${payload.summary.slice(0, 260)}`);
  if (payload.promptHint) parts.push(`- 重点问题：${payload.promptHint}`);
  parts.push('- 要求：严格遵守 ADR-01/ADR-02（不引用未来数据、缺失字段不补零），输出可验证结论与反证清单。');
  return parts.join('\n');
}

/**
 * Action 1: Open Single-Agent Lab with prefilled title/prompt/source ONLY.
 * Strictly NEVER auto-submits paid LLM calls.
 */
export function buildSingleAgentLabUrl(payload: ResearchActionPayload): string {
  const params = new URLSearchParams();
  params.set('tool', 'research-lab');
  params.set('action', 'new');
  params.set('prefill_title', payload.title.slice(0, 120));
  params.set('prefill_prompt', buildDefaultSingleAgentPrompt(payload).slice(0, 1500));
  params.set('prefill_source', payload.sourceSurface.slice(0, 80));
  return `/?${params.toString()}`;
}

/**
 * Action 2: Open Backtest workbench pre-loaded with symbols or Eastmoney board_code.
 */
export function buildBacktestBasketUrl(payload: ResearchActionPayload): string {
  const params = new URLSearchParams();
  params.set('view', 'backtest');
  params.set('section', 'run');
  if (payload.symbols && payload.symbols.length > 0) {
    params.set('symbols', payload.symbols.slice(0, 20).join(','));
  }
  if (payload.boardCode) {
    params.set('board_code', payload.boardCode);
  }
  if (payload.tradeDate) {
    params.set('entry_date', payload.tradeDate);
  }
  return `/?${params.toString()}`;
}

/**
 * Action 3: Deep-link into Visual Workbench focused on domain/object.
 */
export function buildVisualWorkbenchUrl(payload: ResearchActionPayload): string {
  const params = new URLSearchParams();
  params.set('tool', 'visual-workbench');
  if (payload.domainId) params.set('domain_id', payload.domainId);
  if (payload.objectId) params.set('object_id', payload.objectId);
  return `/?${params.toString()}`;
}

function resolveNoteSubject(
  payload: ResearchActionPayload,
): { subjectType: ResearchNoteSubjectType; subjectKey: string } | null {
  if (payload.noteSubject) return payload.noteSubject;
  if (payload.kind === 'stock' && payload.symbols?.[0]) {
    return { subjectType: 'stock', subjectKey: payload.symbols[0] };
  }
  if (payload.kind === 'object' && payload.objectId) {
    return { subjectType: 'standard_object', subjectKey: payload.objectId };
  }
  if (payload.domainId && payload.kind === 'theme') {
    return { subjectType: 'domain', subjectKey: payload.domainId };
  }
  return null;
}

/**
 * Action 4: Pure client-side Obsidian Markdown card clipboard copy (zero disk writes).
 * Automatically enriches with the subject's personal Markdown note & external signal bubbles if present.
 */
export async function copyObsidianResearchCard(payload: ResearchActionPayload): Promise<{ ok: boolean; markdown: string }> {
  let personalNote: string | undefined;
  let externalSignals: ObsidianExternalSignal[] | undefined;

  const subject = resolveNoteSubject(payload);
  if (subject) {
    try {
      const noteRes = await fetchSubjectResearchNotes(subject.subjectType, subject.subjectKey);
      if (noteRes.ok && noteRes.data) {
        if (noteRes.data.note_markdown.trim()) {
          personalNote = noteRes.data.note_markdown;
        }
        if (noteRes.data.signals.length > 0) {
          const snapMap = new Map<string, string>();
          try {
            const snapRes = await fetchGlobalRefSnapshots(
              noteRes.data.signals.slice(0, 20).map((s) => ({
                category: s.source_category as GlobalRefCategory,
                key: s.source_key,
              })),
            );
            for (const snap of snapRes.data?.snapshots ?? []) {
              snapMap.set(`${snap.category}::${snap.key}`, snap.summary_text);
            }
          } catch {
            // graceful fallback to display_label only
          }
          externalSignals = noteRes.data.signals.map((s) => ({
            sourceCategory: s.source_category,
            sourceKey: s.source_key,
            displayLabel: s.display_label,
            summaryText: snapMap.get(`${s.source_category}::${s.source_key}`),
            rationaleNote: s.rationale_note,
          }));
        }
      }
    } catch {
      // fail gracefully without blocking clipboard export
    }
  }

  const markdown = buildObsidianResearchCard({
    kind: payload.kind,
    title: payload.title,
    sourceSurface: payload.sourceSurface,
    summary: payload.summary,
    tradeDate: payload.tradeDate,
    availableDate: payload.availableDate,
    asOf: payload.asOf,
    domainId: payload.domainId,
    objectId: payload.objectId,
    boardCode: payload.boardCode,
    symbols: payload.symbols,
    facts: payload.facts,
    citations: payload.citations,
    personalNote,
    externalSignals,
  });
  const ok = await copyTextToClipboard(markdown);
  return { ok, markdown };
}
