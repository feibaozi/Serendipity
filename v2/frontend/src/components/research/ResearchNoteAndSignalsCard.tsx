import React, { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Check,
  Copy,
  Globe2,
  NotebookPen,
  Plus,
  Save,
  Search,
  X,
} from 'lucide-react';
import {
  fetchGlobalRefCatalog,
  fetchGlobalRefSnapshots,
  type GlobalRefCatalogItem,
  type GlobalRefCategory,
  type GlobalRefSnapshotItem,
} from '../../api/globalRef';
import {
  deleteSubjectExternalSignal,
  fetchSubjectResearchNotes,
  saveSubjectResearchNote,
  upsertSubjectExternalSignal,
  type ExternalSignalLinkItem,
  type ResearchNoteSubjectType,
  type StructuredThesis,
  type ThesisStatus,
} from '../../api/researchNotes';
import {
  buildObsidianResearchCard,
  copyTextToClipboard,
  type ObsidianCardInput,
} from '../../utils/obsidianCard';
import { FluidTabs, toast } from '../ui';

const ExternalSignalDetailDrawer = lazy(() => import('./ExternalSignalDetailDrawer'));

export interface ResearchNoteAndSignalsCardProps {
  subjectType: ResearchNoteSubjectType;
  subjectKey: string;
  subjectTitle: string;
  obsidianKind?: ObsidianCardInput['kind'];
  domainId?: string;
  objectId?: string;
  symbols?: string[];
  compact?: boolean;
}

const CATEGORY_STYLE: Record<GlobalRefCategory, { label: string; dot: string; bg: string }> = {
  commodity: { label: '大宗商品', dot: '#f97316', bg: 'rgba(249,115,22,0.12)' },
  shipping_energy: { label: '航运能源', dot: '#10b981', bg: 'rgba(16,185,129,0.12)' },
  us_equity: { label: '美股13F', dot: '#38bdf8', bg: 'rgba(56,189,248,0.12)' },
  hk_ccass: { label: '港股CCASS', dot: '#a855f7', bg: 'rgba(168,85,247,0.12)' },
  tariff_sanction: { label: '关税制裁', dot: '#f43f5e', bg: 'rgba(244,63,94,0.12)' },
  macro_rate: { label: '宏观利率', dot: '#06b6d4', bg: 'rgba(6,182,212,0.12)' },
};

const ALL_CATEGORIES: ReadonlyArray<GlobalRefCategory> = [
  'commodity',
  'shipping_energy',
  'us_equity',
  'hk_ccass',
  'tariff_sanction',
  'macro_rate',
];

export default function ResearchNoteAndSignalsCard({
  subjectType,
  subjectKey,
  subjectTitle,
  obsidianKind = 'theme',
  domainId,
  objectId,
  symbols,
  compact = false,
}: ResearchNoteAndSignalsCardProps) {
  const [noteText, setNoteText] = useState('');
  const [savedNoteText, setSavedNoteText] = useState('');
  const [noteMode, setNoteMode] = useState<'thesis' | 'markdown'>('thesis');
  const [coreThesisText, setCoreThesisText] = useState('');
  const [trackingMetricsText, setTrackingMetricsText] = useState('');
  const [targetValuation, setTargetValuation] = useState('');
  const [killCriteriaText, setKillCriteriaText] = useState('');
  const [thesisStatus, setThesisStatus] = useState<ThesisStatus>('tracking');
  const [savedThesisJson, setSavedThesisJson] = useState<string>('');
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [signals, setSignals] = useState<ExternalSignalLinkItem[]>([]);
  const [snapshots, setSnapshots] = useState<Record<string, GlobalRefSnapshotItem>>({});
  const [loading, setLoading] = useState(false);
  const [savingNote, setSavingNote] = useState(false);
  const [copiedCard, setCopiedCard] = useState(false);

  // Add external signal picker state
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerCat, setPickerCat] = useState<GlobalRefCategory>('commodity');
  const [pickerQuery, setPickerQuery] = useState('');
  const [pickerItems, setPickerItems] = useState<GlobalRefCatalogItem[]>([]);
  const [pickerLoading, setPickerLoading] = useState(false);
  const [selectedCandidate, setSelectedCandidate] = useState<GlobalRefCatalogItem | null>(null);
  const [rationaleInput, setRationaleInput] = useState('');
  const [addingSignal, setAddingSignal] = useState(false);

  // Active signal drawer state
  const [activeSignal, setActiveSignal] = useState<ExternalSignalLinkItem | null>(null);

  const loadSubject = useCallback(() => {
    if (!subjectKey) return;
    let active = true;
    setLoading(true);
    fetchSubjectResearchNotes(subjectType, subjectKey)
      .then((res) => {
        if (!active || !res.ok || !res.data) return;
        setNoteText(res.data.note_markdown);
        setSavedNoteText(res.data.note_markdown);
        const th = res.data.thesis;
        if (th) {
          setCoreThesisText((th.core_thesis ?? []).join('\n'));
          setTrackingMetricsText((th.tracking_metrics ?? []).join('\n'));
          setTargetValuation(th.target_valuation ?? '');
          setKillCriteriaText((th.kill_criteria ?? []).join('\n'));
          setThesisStatus(th.status ?? 'tracking');
          setSavedThesisJson(JSON.stringify(th));
        } else {
          setCoreThesisText('');
          setTrackingMetricsText('');
          setTargetValuation('');
          setKillCriteriaText('');
          setThesisStatus('tracking');
          setSavedThesisJson('');
        }
        setUpdatedAt(res.data.updated_at);
        setSignals(res.data.signals);
      })
      .catch(() => {
        // fail gracefully
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [subjectType, subjectKey]);

  useEffect(() => {
    setPickerOpen(false);
    setActiveSignal(null);
    return loadSubject();
  }, [loadSubject]);

  // Batch-load live bubble snapshots whenever signals change
  useEffect(() => {
    if (signals.length === 0) {
      setSnapshots({});
      return;
    }
    let active = true;
    fetchGlobalRefSnapshots(
      signals.slice(0, 20).map((s) => ({
        category: s.source_category as GlobalRefCategory,
        key: s.source_key,
      })),
    )
      .then((res) => {
        if (!active || !res.ok || !res.data) return;
        const map: Record<string, GlobalRefSnapshotItem> = {};
        for (const snap of res.data.snapshots) {
          map[`${snap.category}::${snap.key}`] = snap;
        }
        setSnapshots(map);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [signals]);

  // Load picker catalog when open
  useEffect(() => {
    if (!pickerOpen) return;
    let active = true;
    setPickerLoading(true);
    const timer = window.setTimeout(() => {
      fetchGlobalRefCatalog({
        category: pickerCat,
        q: pickerQuery.trim() || undefined,
        limit: 20,
      })
        .then((res) => {
          if (active && res.ok && res.data) {
            setPickerItems(res.data.items);
          }
        })
        .catch(() => {})
        .finally(() => {
          if (active) setPickerLoading(false);
        });
    }, pickerQuery ? 200 : 0);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [pickerOpen, pickerCat, pickerQuery]);

  const currentThesisObj = useMemo<StructuredThesis>(
    () => ({
      core_thesis: coreThesisText.split('\n').map((s) => s.trim()).filter(Boolean),
      tracking_metrics: trackingMetricsText.split('\n').map((s) => s.trim()).filter(Boolean),
      target_valuation: targetValuation.trim(),
      kill_criteria: killCriteriaText.split('\n').map((s) => s.trim()).filter(Boolean),
      status: thesisStatus,
    }),
    [coreThesisText, trackingMetricsText, targetValuation, killCriteriaText, thesisStatus],
  );
  const currentThesisJson = useMemo(() => JSON.stringify(currentThesisObj), [currentThesisObj]);
  const isDirty = noteText !== savedNoteText;
  const isThesisDirty =
    currentThesisJson !== savedThesisJson &&
    (currentThesisObj.core_thesis.length > 0 ||
      currentThesisObj.tracking_metrics.length > 0 ||
      Boolean(currentThesisObj.target_valuation) ||
      currentThesisObj.kill_criteria.length > 0 ||
      savedThesisJson !== '');

  async function handleSaveNote() {
    if (savingNote || !subjectKey) return;
    setSavingNote(true);
    try {
      const res = await saveSubjectResearchNote(subjectType, subjectKey, noteText);
      if (res.ok && res.data) {
        setSavedNoteText(res.data.note_markdown);
        setUpdatedAt(res.data.updated_at);
        toast.success('个人研判备注已保存（已纳入 WAL 个人资产冷备保护）');
      } else {
        toast.error(res.error || '保存备注失败');
      }
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : '保存备注失败');
    } finally {
      setSavingNote(false);
    }
  }

  async function handleSaveThesis() {
    if (savingNote || !subjectKey) return;
    setSavingNote(true);
    try {
      const res = await saveSubjectResearchNote(subjectType, subjectKey, undefined, currentThesisObj);
      if (res.ok && res.data) {
        setSavedThesisJson(JSON.stringify(res.data.thesis ?? currentThesisObj));
        setUpdatedAt(res.data.updated_at);
        toast.success('结构化投资逻辑与证伪红线已保存（原自由备注完整保留）');
      } else {
        toast.error(res.error || '保存逻辑失败');
      }
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : '保存逻辑失败');
    } finally {
      setSavingNote(false);
    }
  }

  async function handleConfirmAddSignal() {
    if (!selectedCandidate || addingSignal) return;
    setAddingSignal(true);
    try {
      const res = await upsertSubjectExternalSignal(subjectType, subjectKey, {
        source_category: selectedCandidate.category,
        source_key: selectedCandidate.key,
        display_label: selectedCandidate.label,
        rationale_note: rationaleInput.trim(),
        sort_order: signals.length,
      });
      if (res.ok && res.data) {
        const added = res.data.signal;
        setSignals((prev) => {
          const exists = prev.some((s) => s.link_id === added.link_id);
          return exists ? prev.map((s) => (s.link_id === added.link_id ? added : s)) : [...prev, added];
        });
        setSelectedCandidate(null);
        setRationaleInput('');
        setPickerOpen(false);
        toast.success(`已挂载外部影响源：${added.display_label}`);
      } else {
        toast.error(res.error || '添加外部影响源失败');
      }
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : '添加外部影响源失败');
    } finally {
      setAddingSignal(false);
    }
  }

  async function handleRemoveSignal(linkId: number) {
    try {
      const res = await deleteSubjectExternalSignal(subjectType, subjectKey, linkId);
      if (res.ok && res.data?.deleted) {
        setSignals((prev) => prev.filter((s) => s.link_id !== linkId));
        toast.success('已移除外部影响源气泡');
      }
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : '移除气泡失败');
    }
  }

  const externalSignalsForExport = useMemo(
    () =>
      signals.map((s) => {
        const snap = snapshots[`${s.source_category}::${s.source_key}`];
        return {
          sourceCategory: s.source_category,
          sourceKey: s.source_key,
          displayLabel: s.display_label,
          summaryText: snap?.summary_text,
          rationaleNote: s.rationale_note,
        };
      }),
    [signals, snapshots],
  );

  async function handleCopyObsidian() {
    const md = buildObsidianResearchCard({
      kind: obsidianKind,
      title: subjectTitle || subjectKey,
      sourceSurface: `研究备注与外部影响源 (${subjectType})`,
      domainId,
      objectId,
      symbols,
      personalNote: noteText,
      externalSignals: externalSignalsForExport,
    });
    const ok = await copyTextToClipboard(md);
    if (ok) {
      setCopiedCard(true);
      toast.success('已复制含个人备注与外部影响源的 Obsidian 研究卡片（纯剪贴板零写盘）');
      window.setTimeout(() => setCopiedCard(false), 1800);
    } else {
      toast.error('剪贴板不可用');
    }
  }

  if (!subjectKey) return null;

  return (
    <section
      className={compact ? 'rounded-xl p-3 space-y-2.5 border' : 'rounded-xl p-4 space-y-3 border'}
      style={{
        background: 'var(--surface-1)',
        borderColor: 'var(--border-subtle)',
      }}
      data-testid={`research-notes-signals-${subjectType}`}
      aria-label={`个人研究备注与外部影响源：${subjectTitle}`}
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold" style={{ color: 'var(--fg-primary)' }}>
          <NotebookPen size={14} style={{ color: 'var(--accent)' }} />
          <span>个人研判备注 &amp; 外部影响源气泡</span>
          <span className="text-[10px] font-normal" style={{ color: 'var(--fg-muted)' }}>
            ({subjectTitle})
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => void handleCopyObsidian()}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] border transition-colors motion-reduce:transition-none"
            style={{
              background: 'var(--surface-2)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-secondary)',
            }}
            title="将个人备注与关联外部影响源纯前端复制为 Obsidian Markdown 卡片（零写盘）"
          >
            {copiedCard ? <Check size={12} style={{ color: 'var(--accent)' }} /> : <Copy size={12} />}
            <span>{copiedCard ? '已复制卡片' : '复制 Obsidian 卡片'}</span>
          </button>

          <button
            type="button"
            onClick={() => setPickerOpen((prev) => !prev)}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium border transition-colors motion-reduce:transition-none"
            style={{
              background: 'var(--accent-soft)',
              borderColor: 'var(--border-strong)',
              color: 'var(--accent)',
            }}
          >
            <Plus size={12} />
            <span>增加外部影响源</span>
          </button>
        </div>
      </div>

      {/* External Influence Signal Bubbles Bar */}
      <div className="flex flex-wrap items-center gap-1.5">
        {signals.length === 0 ? (
          <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            尚未挂载外部影响源（点击右上角「+ 增加外部影响源」从 6 大 QDC 实库目录手动选择，绝不自动盲配）。
          </span>
        ) : (
          signals.map((sig) => {
            const cat = sig.source_category as GlobalRefCategory;
            const styleMeta = CATEGORY_STYLE[cat] ?? CATEGORY_STYLE.macro_rate;
            const snap = snapshots[`${sig.source_category}::${sig.source_key}`];
            const bubbleText = snap?.summary_text || sig.display_label;
            const tooltip = sig.rationale_note
              ? `传导理由：${sig.rationale_note}（点击展开右侧玻璃箱详情抽屉）`
              : '点击展开右侧玻璃箱详情抽屉';

            return (
              <div
                key={sig.link_id}
                className="inline-flex items-center gap-1 rounded-full pl-2.5 pr-1.5 py-0.5 text-[11px] border"
                style={{
                  background: styleMeta.bg,
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--fg-primary)',
                }}
                title={tooltip}
              >
                <span
                  className="h-2 w-2 rounded-full shrink-0"
                  style={{ background: styleMeta.dot }}
                  aria-hidden="true"
                />
                <button
                  type="button"
                  onClick={() => setActiveSignal(sig)}
                  className="bg-transparent border-0 p-0 text-left text-[11px] font-medium hover:underline cursor-pointer"
                  style={{ color: 'var(--fg-primary)' }}
                >
                  {bubbleText}
                </button>
                <button
                  type="button"
                  onClick={() => void handleRemoveSignal(sig.link_id)}
                  aria-label={`移除外部影响源 ${sig.display_label}`}
                  className="inline-flex items-center justify-center rounded-full p-0.5 opacity-65 hover:opacity-100 bg-transparent border-0"
                  style={{ color: 'var(--fg-secondary)' }}
                >
                  <X size={11} />
                </button>
              </div>
            );
          })
        )}
      </div>

      {/* Inline Picker Panel for Adding Real QDC External Signals */}
      {pickerOpen ? (
        <div
          className="rounded-xl p-3 space-y-2.5 border"
          style={{
            background: 'var(--surface-2)',
            borderColor: 'var(--border-strong)',
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-medium" style={{ color: 'var(--fg-primary)' }}>
              <Globe2 size={13} style={{ color: 'var(--accent)' }} />
              <span>从 6 大 QDC 外部参考实库目录选择</span>
            </div>
            <button
              type="button"
              onClick={() => setPickerOpen(false)}
              className="bg-transparent border-0 p-1"
              style={{ color: 'var(--fg-muted)' }}
              aria-label="关闭外部影响源选择器"
            >
              <X size={14} />
            </button>
          </div>

          <div className="flex flex-wrap gap-1">
            {ALL_CATEGORIES.map((cat) => {
              const active = cat === pickerCat;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => {
                    setPickerCat(cat);
                    setSelectedCandidate(null);
                  }}
                  className="rounded-md px-2 py-1 text-[11px] border"
                  style={{
                    background: active ? 'var(--accent-soft)' : 'var(--surface-1)',
                    borderColor: active ? 'var(--border-strong)' : 'var(--border-subtle)',
                    color: active ? 'var(--accent)' : 'var(--fg-secondary)',
                  }}
                >
                  {CATEGORY_STYLE[cat].label}
                </button>
              );
            })}
          </div>

          <div className="relative">
            <Search
              size={13}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
              style={{ color: 'var(--fg-muted)' }}
            />
            <input
              type="search"
              value={pickerQuery}
              onChange={(e) => setPickerQuery(e.target.value)}
              placeholder="搜索代码或名称（如 CU、BDI、NVDA、00700、854231、CN_ERP_300）…"
              className="w-full rounded-lg pl-8 pr-2.5 py-1.5 text-xs border"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
            />
          </div>

          <div className="max-h-36 overflow-y-auto space-y-1">
            {pickerLoading ? (
              <div className="py-3 text-center text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                检索 QDC 目录中…
              </div>
            ) : pickerItems.length === 0 ? (
              <div className="py-3 text-center text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                未找到匹配的 QDC 标的
              </div>
            ) : (
              pickerItems.map((item) => {
                const chosen = selectedCandidate?.key === item.key && selectedCandidate?.category === item.category;
                return (
                  <button
                    key={`${item.category}::${item.key}`}
                    type="button"
                    onClick={() => setSelectedCandidate(item)}
                    className="w-full text-left rounded-md px-2.5 py-1.5 text-xs border flex items-center justify-between gap-2"
                    style={{
                      background: chosen ? 'var(--accent-soft)' : 'var(--surface-1)',
                      borderColor: chosen ? 'var(--border-strong)' : 'var(--border-subtle)',
                      color: 'var(--fg-primary)',
                    }}
                  >
                    <span className="truncate font-medium">{item.label}</span>
                    <span className="font-mono text-[10px] shrink-0" style={{ color: 'var(--fg-muted)' }}>
                      {item.key}
                    </span>
                  </button>
                );
              })
            )}
          </div>

          {selectedCandidate ? (
            <div className="space-y-2 pt-1 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
              <div className="text-[11px]" style={{ color: 'var(--fg-secondary)' }}>
                已选：<strong>{selectedCandidate.label}</strong>（<span className="font-mono">{selectedCandidate.key}</span>）
              </div>
              <input
                type="text"
                value={rationaleInput}
                onChange={(e) => setRationaleInput(e.target.value)}
                placeholder="可选：填写一句传导理由（例如：铜缆成本参考 / 下游算力 Capex 风向标）"
                className="w-full rounded-lg px-2.5 py-1.5 text-xs border"
                style={{
                  background: 'var(--surface-1)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--fg-primary)',
                }}
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setSelectedCandidate(null)}
                  className="rounded-md px-2.5 py-1 text-xs border"
                  style={{
                    background: 'var(--surface-1)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-secondary)',
                  }}
                >
                  重选
                </button>
                <button
                  type="button"
                  disabled={addingSignal}
                  onClick={() => void handleConfirmAddSignal()}
                  className="rounded-md px-3 py-1 text-xs font-semibold border"
                  style={{
                    background: 'var(--accent)',
                    borderColor: 'var(--accent)',
                    color: '#070b12',
                  }}
                >
                  {addingSignal ? '保存中…' : '确认挂载气泡'}
                </button>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Dual-View Switcher: Structured Thesis & Kill Criteria / Free Markdown */}
      <div className="space-y-2 pt-1 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <FluidTabs<'thesis' | 'markdown'>
            size="sm"
            layoutId={`note-mode-${subjectType}-${subjectKey}`}
            ariaLabel="研究笔记视图切换"
            value={noteMode}
            onChange={setNoteMode}
            options={[
              { id: 'thesis', label: '结构化逻辑 & 证伪红线' },
              { id: 'markdown', label: '自由备注 (Markdown)' },
            ]}
          />
          {noteMode === 'thesis' && (
            <div className="flex items-center gap-1 text-[11px]">
              {(
                [
                  { id: 'tracking', label: '跟踪中', color: 'var(--accent)' },
                  { id: 'validated', label: '已验证', color: 'var(--down)' },
                  { id: 'invalidated', label: '已证伪', color: 'var(--up)' },
                ] as const
              ).map((st) => (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => setThesisStatus(st.id)}
                  data-thesis-status={st.id}
                  className="px-2 py-0.5 rounded-full border text-[10px] font-semibold cursor-pointer"
                  style={{
                    background: thesisStatus === st.id ? 'var(--accent-soft)' : 'var(--surface-2)',
                    borderColor: thesisStatus === st.id ? st.color : 'var(--border-subtle)',
                    color: thesisStatus === st.id ? st.color : 'var(--fg-muted)',
                  }}
                >
                  {st.label}
                </button>
              ))}
            </div>
          )}
        </div>

        {noteMode === 'thesis' ? (
          <div className="space-y-2 text-xs" data-panel="structured-thesis-editor">
            <label className="block space-y-1">
              <span className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                核心看多假设（每行一条）
              </span>
              <textarea
                rows={2}
                value={coreThesisText}
                onChange={(e) => setCoreThesisText(e.target.value)}
                disabled={loading}
                placeholder="例：算力液冷渗透率提升带动单机价值量翻倍"
                data-testid="thesis-core-input"
                className="w-full rounded-lg px-2.5 py-1.5 text-xs border resize-y"
                style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </label>
            <label className="block space-y-1">
              <span className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                跟踪验证指标（每行一条）
              </span>
              <textarea
                rows={2}
                value={trackingMetricsText}
                onChange={(e) => setTrackingMetricsText(e.target.value)}
                disabled={loading}
                placeholder="例：单季毛利率 >= 35%，核心客户订单环比增长"
                data-testid="thesis-metrics-input"
                className="w-full rounded-lg px-2.5 py-1.5 text-xs border resize-y"
                style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </label>
            <label className="block space-y-1">
              <span className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                目标估值与赔率
              </span>
              <input
                type="text"
                value={targetValuation}
                onChange={(e) => setTargetValuation(e.target.value)}
                disabled={loading}
                placeholder="例：目标 PE 25–30x / 赔率 2.5:1"
                data-testid="thesis-valuation-input"
                className="w-full rounded-lg px-2.5 py-1.5 text-xs border"
                style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </label>
            <label className="block space-y-1">
              <span className="text-[11px] font-semibold" style={{ color: 'var(--up)' }}>
                证伪红线 Kill Criteria（触发即止损/重估，每行一条）
              </span>
              <textarea
                rows={2}
                value={killCriteriaText}
                onChange={(e) => setKillCriteriaText(e.target.value)}
                disabled={loading}
                placeholder="例：单季营收同比转负或核心大客户份额丢失"
                data-testid="thesis-kill-input"
                className="w-full rounded-lg px-2.5 py-1.5 text-xs border resize-y"
                style={{ background: 'var(--surface-2)', borderColor: 'rgba(244,63,94,0.35)', color: 'var(--fg-primary)' }}
              />
            </label>
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <span style={{ color: 'var(--fg-muted)' }}>
                {updatedAt ? `上次保存：${updatedAt}` : '尚未保存结构化逻辑'}
                {isThesisDirty ? ' · 有未保存修改' : ''}
              </span>
              <button
                type="button"
                disabled={savingNote || !isThesisDirty}
                onClick={() => void handleSaveThesis()}
                data-action="save-structured-thesis"
                className="inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium border transition-opacity disabled:opacity-50"
                style={{
                  background: isThesisDirty ? 'var(--accent-soft)' : 'var(--surface-2)',
                  borderColor: isThesisDirty ? 'var(--border-strong)' : 'var(--border-subtle)',
                  color: isThesisDirty ? 'var(--accent)' : 'var(--fg-secondary)',
                }}
              >
                <Save size={12} />
                <span>{savingNote ? '保存中…' : '保存逻辑与红线'}</span>
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-1.5" data-panel="free-markdown-editor">
            <textarea
              rows={compact ? 2 : 3}
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              disabled={loading}
              placeholder="记录您对该主体的独立研判备注（支持 Markdown，保存在本地个人库并受 WAL 冷备保护）…"
              data-testid="free-markdown-textarea"
              className="w-full rounded-lg px-2.5 py-2 text-xs border resize-y"
              style={{
                background: 'var(--surface-2)',
                borderColor: isDirty ? 'var(--border-strong)' : 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
            />
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <span style={{ color: 'var(--fg-muted)' }}>
                {updatedAt ? `上次保存：${updatedAt}` : '尚未保存个人备注'}
                {isDirty ? ' · 有未保存修改' : ''}
              </span>
              <button
                type="button"
                disabled={savingNote || !isDirty}
                onClick={() => void handleSaveNote()}
                data-action="save-free-markdown"
                className="inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium border transition-opacity disabled:opacity-50"
                style={{
                  background: isDirty ? 'var(--accent-soft)' : 'var(--surface-2)',
                  borderColor: isDirty ? 'var(--border-strong)' : 'var(--border-subtle)',
                  color: isDirty ? 'var(--accent)' : 'var(--fg-secondary)',
                }}
              >
                <Save size={12} />
                <span>{savingNote ? '保存中…' : '保存备注'}</span>
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Lazy Right-Side Glass-Box Detail Drawer */}
      {activeSignal ? (
        <Suspense fallback={null}>
          <ExternalSignalDetailDrawer
            open={true}
            onClose={() => setActiveSignal(null)}
            category={activeSignal.source_category as GlobalRefCategory}
            sourceKey={activeSignal.source_key}
            displayLabel={activeSignal.display_label}
            rationaleNote={activeSignal.rationale_note}
          />
        </Suspense>
      ) : null}
    </section>
  );
}
