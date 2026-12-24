import { useEffect, useMemo, useState } from 'react';
import { Check, Copy, FileText, Printer, X } from 'lucide-react';
import type { AnomalySignalTag } from '../../api/stocks';
import { copyTextToClipboard } from '../../utils/obsidianCard';
import { toast } from '../ui';

export interface TearSheetSection {
  heading: string;
  items: Array<{ label: string; value: string }>;
  bullets?: string[];
}

export interface TearSheetModalProps {
  open: boolean;
  onClose: () => void;
  kind: 'stock' | 'daily_brief';
  title: string;
  subtitle: string;
  asOfDate?: string;
  summaryLine?: string;
  signals?: AnomalySignalTag[];
  sections: TearSheetSection[];
  footerNote?: string;
}

export default function TearSheetModal({
  open,
  onClose,
  kind,
  title,
  subtitle,
  asOfDate,
  summaryLine,
  signals = [],
  sections,
  footerNote = '本一页纸由 Serendipity V2 本地只读投研底座确定性生成（0 LLM、0 外部抓取、仅作研究参考）。',
}: TearSheetModalProps) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const markdownContent = useMemo(() => {
    const lines: string[] = [
      `# ${title}`,
      `> ${subtitle}${asOfDate ? ` · 截至 ${asOfDate}` : ''}`,
      '',
    ];
    if (summaryLine) {
      lines.push(`**核心结论**：${summaryLine}`, '');
    }
    if (signals.length > 0) {
      lines.push(
        `**异常背离信号**：${signals.map((s) => `【${s.label}】${s.evidence}`).join('；')}`,
        '',
      );
    }
    for (const sec of sections) {
      lines.push(`## ${sec.heading}`);
      if (sec.items.length > 0) {
        lines.push('| 指标 | 数值 |', '| --- | --- |');
        for (const it of sec.items) {
          lines.push(`| ${it.label} | ${it.value} |`);
        }
        lines.push('');
      }
      if (sec.bullets && sec.bullets.length > 0) {
        for (const b of sec.bullets) {
          lines.push(`- ${b}`);
        }
        lines.push('');
      }
    }
    lines.push('---', `*${footerNote}*`);
    return lines.join('\n');
  }, [title, subtitle, asOfDate, summaryLine, signals, sections, footerNote]);

  if (!open) return null;

  async function handleCopyMd() {
    const ok = await copyTextToClipboard(markdownContent);
    if (ok) {
      setCopied(true);
      toast.success('已复制结构化一页纸 Markdown（纯剪贴板零写盘，可直接粘贴至 Obsidian / 飞书）');
      window.setTimeout(() => setCopied(false), 1800);
    } else {
      toast.error('剪贴板写入受限');
    }
  }

  function handlePrint() {
    window.print();
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 tear-sheet-backdrop"
      style={{ background: 'rgba(2, 6, 23, 0.72)' }}
      role="dialog"
      aria-modal="true"
      aria-label={title}
      data-testid={`tear-sheet-modal-${kind}`}
    >
      <div
        className="w-full max-w-[900px] max-h-[90vh] flex flex-col rounded-2xl border shadow-2xl overflow-hidden tear-sheet-shell"
        style={{
          background: 'var(--surface-1)',
          borderColor: 'var(--border-strong)',
          color: 'var(--fg-primary)',
        }}
      >
        {/* Action Header (hidden in print) */}
        <div
          className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b tear-sheet-no-print"
          style={{ background: 'var(--surface-2-solid)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center gap-2 text-sm font-extrabold">
            <FileText size={16} style={{ color: 'var(--accent)' }} />
            <span>{kind === 'stock' ? '个股一页纸研报（One-Pager Tear Sheet）' : '每日复盘一页纸简报（Daily Tear Sheet）'}</span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => void handleCopyMd()}
              data-action="tear-sheet-copy-md"
              className="quiet-button px-2.5 py-1 text-xs inline-flex items-center gap-1"
            >
              {copied ? <Check size={13} style={{ color: 'var(--down)' }} /> : <Copy size={13} />}
              <span>{copied ? '已复制 Markdown' : '复制 Markdown'}</span>
            </button>
            <button
              type="button"
              onClick={handlePrint}
              data-action="tear-sheet-print"
              className="primary-button px-3 py-1 text-xs inline-flex items-center gap-1"
            >
              <Printer size={13} />
              <span>打印 / 另存 PDF (A4)</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="关闭一页纸预览"
              className="quiet-button p-1.5"
              data-action="tear-sheet-close"
            >
              <X size={14} />
            </button>
          </div>
        </div>

        {/* Printable A4 Sheet Content */}
        <div className="overflow-auto p-6 space-y-4 tear-sheet-printable">
          <header className="border-b pb-3 space-y-1" style={{ borderColor: 'var(--border-strong)' }}>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h1 className="text-xl font-black m-0" style={{ color: 'var(--fg-primary)' }}>{title}</h1>
              <span className="text-xs font-mono" style={{ color: 'var(--fg-muted)' }}>
                {asOfDate ? `数据截至 ${asOfDate}` : '本地实时快照'} · Serendipity Research
              </span>
            </div>
            <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>{subtitle}</p>
            {summaryLine && (
              <div
                className="mt-2 rounded-lg px-3 py-2 text-xs font-semibold"
                style={{ background: 'var(--accent-soft)', color: 'var(--fg-primary)' }}
              >
                {summaryLine}
              </div>
            )}
            {signals.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {signals.map((s) => (
                  <span
                    key={s.code}
                    className="px-2 py-0.5 rounded-full text-[11px] font-semibold"
                    style={{
                      background:
                        s.tone === 'risk'
                          ? 'rgba(244,63,94,0.14)'
                          : s.tone === 'warning'
                            ? 'rgba(245,158,11,0.14)'
                            : 'rgba(16,185,129,0.14)',
                      color:
                        s.tone === 'risk'
                          ? 'var(--up)'
                          : s.tone === 'warning'
                            ? '#f59e0b'
                            : 'var(--down)',
                    }}
                  >
                    {s.label}：{s.evidence}
                  </span>
                ))}
              </div>
            )}
          </header>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {sections.map((sec) => (
              <section
                key={sec.heading}
                className="rounded-xl border p-3.5 space-y-2 break-inside-avoid"
                style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
              >
                <h2 className="text-xs font-extrabold m-0 pb-1.5 border-b" style={{ color: 'var(--accent)', borderColor: 'var(--border-subtle)' }}>
                  {sec.heading}
                </h2>
                {sec.items.length > 0 && (
                  <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-xs tabular">
                    {sec.items.map((it) => (
                      <div key={it.label} className="flex flex-col">
                        <span className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>{it.label}</span>
                        <strong className="font-mono text-xs truncate" style={{ color: 'var(--fg-primary)' }}>{it.value}</strong>
                      </div>
                    ))}
                  </div>
                )}
                {sec.bullets && sec.bullets.length > 0 && (
                  <ul className="m-0 pl-4 space-y-1 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                    {sec.bullets.map((b, i) => (
                      <li key={i}>{b}</li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
          </div>

          <footer className="pt-2 border-t text-[10px] font-mono" style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}>
            {footerNote}
          </footer>
        </div>
      </div>
    </div>
  );
}
