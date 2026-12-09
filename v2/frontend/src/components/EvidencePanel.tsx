import type { ScoreEvidenceDetail, StockEvidenceData } from '../api/client';

function textValue(value: unknown, fallback = '-') {
  if (value === null || value === undefined || value === '') {
    return fallback;
  }
  return String(value);
}

function numberValue(value: unknown, digits = 2) {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value.toFixed(digits);
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : '-';
}

function recordValue(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

function recordList(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value.map(recordValue).filter((item): item is Record<string, unknown> => Boolean(item)) : [];
}

function textList(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => textValue(item)).filter((item) => item !== '-') : [];
}

export interface EvidencePanelProps {
  summary: StockEvidenceData | null;
  detail: ScoreEvidenceDetail | null;
  title: string;
  emptyText: string;
  maxRows?: number;
  className?: string;
  contributionMeta?: 'label' | 'provider';
}

export function EvidencePanel({
  summary,
  detail,
  title,
  emptyText,
  maxRows = 12,
  className = '',
  contributionMeta = 'label',
}: EvidencePanelProps) {
  const rows = detail?.evidence ?? [];
  const explanation = recordValue(detail?.explanation);
  const factors = recordList(explanation?.factor_breakdown).slice(0, 6);
  const wrapperClass = ['evidence-panel', className].filter(Boolean).join(' ');

  return (
    <div className={wrapperClass}>
      {summary && (
        <div className="evidence-summary">
          <span>记录键：{summary.score_record_key}</span>
          <span>证据：{summary.evidence_count}</span>
          <span>关联：{summary.link_count}</span>
        </div>
      )}

      {explanation && (
        <div className="evidence-explanation">
          <div className="evidence-explanation-head">
            <strong>{textValue(explanation.score_table_label, '证据解释')}</strong>
            <span>{textValue(explanation.formula)}</span>
          </div>
          <div className="evidence-explanation-metrics">
            <span>来源数：{textValue(explanation.source_count)}</span>
            <span>证据数：{textValue(explanation.evidence_count)}</span>
            <span>贡献合计：{numberValue(explanation.contribution_total, 2)}</span>
            <span>最新日期：{textValue(explanation.latest_published_at)}</span>
          </div>
          {factors.length > 0 && (
            <div className="evidence-factor-list">
              {factors.map((factor, index) => {
                const sources = textList(factor.source_names).slice(0, 3).join(' / ');
                const terms = textList(factor.matched_terms).slice(0, 5).join(' / ');
                const note = textValue(factor.rule, terms || sources || '-');
                return (
                  <div className="evidence-factor-row" key={`${factor.label}-${index}`}>
                    <strong>{textValue(factor.label)}</strong>
                    <em>{numberValue(factor.contribution_score, 2)}</em>
                    <small>{note}</small>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {rows.length ? (
        <div className="evidence-detail-list">
          <h3>{title}</h3>
          {rows.slice(0, maxRows).map((item, index) => {
            const meta = contributionMeta === 'provider'
              ? `${textValue(item.source_provider)} · ${textValue(item.published_at)}`
              : `${textValue(item.contribution_label)} · ${textValue(item.published_at)}`;
            return (
              <div className="evidence-detail-row" key={`${item.evidence_id}-${index}`}>
                <strong>{textValue(item.source_name)}</strong>
                <span>{meta}</span>
                <em>{numberValue(item.contribution_score, 2)}</em>
                <small>{textValue(item.summary)}</small>
              </div>
            );
          })}
        </div>
      ) : (
        <p className="muted evidence-empty">{emptyText}</p>
      )}
    </div>
  );
}
