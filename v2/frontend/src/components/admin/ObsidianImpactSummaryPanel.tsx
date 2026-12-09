import { useState } from 'react';
import { BookOpen, Check, Clipboard, FileText, LoaderCircle, ShieldCheck } from 'lucide-react';
import {
  exportEvidenceObsidianImpactSummary,
  fetchEvidenceObsidianImpactSummaryPreview,
  type ObsidianImpactSummaryExportData,
  type ObsidianImpactSummaryPreviewData,
  type TextEvidenceImpactItem,
} from '../../api/client';

type TargetType = 'domain' | 'theme' | 'chain_node' | 'stock';

const targetLabels: Record<TargetType, string> = {
  domain: '领域',
  theme: '题材',
  chain_node: '产业链节点',
  stock: '个股',
};

const directionLabels: Record<string, string> = {
  positive: '正向',
  negative: '负向',
  neutral: '中性',
  mixed: '混合',
  uncertain: '不确定',
};

function pct(value: number | null | undefined) {
  return `${(Number(value || 0) * 100).toFixed(1)}%`;
}

function ItemList({ items, emptyText }: { items: TextEvidenceImpactItem[]; emptyText: string }) {
  if (!items.length) return <p className="evidence-context-note">{emptyText}</p>;
  return (
    <div className="text-evidence-impact-group">
      {items.slice(0, 20).map((item) => (
        <article className="text-evidence-impact-item" key={`${item.relation_id}-${item.snapshot_id}`}>
          <b>{directionLabels[item.direction] || item.direction} · {item.transmission_stage} · {item.relation_id}</b>
          <small>
            证据 {item.evidence_ids.join('、') || '未绑定'} · 事件日 {item.event_date || '未标注'} ·
            有效贡献 {pct(item.contribution)} · 衰减 {pct(item.time_decay)}
          </small>
          {item.mechanisms.slice(0, 2).map((mechanism, index) => (
            <span key={`${item.snapshot_id}-mechanism-${index}`}>机制：{mechanism.mechanism} · {mechanism.statement || '暂无说明'}</span>
          ))}
          {item.unknowns_and_risks.slice(0, 1).map((risk, index) => (
            <span key={`${item.snapshot_id}-risk-${index}`}>待验证：{risk.statement}</span>
          ))}
        </article>
      ))}
      {items.length > 20 && <small className="muted">仅展示前 20 条，完整内容保留在后端摘要中。</small>}
    </div>
  );
}

export function ObsidianImpactSummaryPanel() {
  const [targetType, setTargetType] = useState<TargetType>('domain');
  const [targetId, setTargetId] = useState('');
  const [asOf, setAsOf] = useState(() => new Date().toISOString().slice(0, 10));
  const [preview, setPreview] = useState<ObsidianImpactSummaryPreviewData | null>(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [vaultPath, setVaultPath] = useState('D:\\Serendipity_obsidian');
  const [overwrite, setOverwrite] = useState(false);
  const [exportResult, setExportResult] = useState<ObsidianImpactSummaryExportData | null>(null);

  const loadPreview = async () => {
    const normalizedId = targetId.trim();
    if (!normalizedId || !asOf) {
      setError('请输入对象 ID 和观察截面。');
      setPreview(null);
      return;
    }
    setLoading(true);
    setError(null);
    setCopied(false);
    setExportResult(null);
    try {
      const result = await fetchEvidenceObsidianImpactSummaryPreview({ targetType, targetId: normalizedId, asOf });
      if (!result.ok || !result.data) throw new Error(result.error || '读取对象摘要预览失败');
      setPreview(result.data);
    } catch (loadError) {
      setPreview(null);
      setError(loadError instanceof Error ? loadError.message : '读取对象摘要预览失败');
    } finally {
      setLoading(false);
    }
  };

  const exportSummary = async () => {
    if (!preview || !vaultPath.trim()) {
      setError('请输入后端可访问的 Obsidian Vault 绝对路径。');
      return;
    }
    setExporting(true);
    setError(null);
    setExportResult(null);
    try {
      const result = await exportEvidenceObsidianImpactSummary({
        targetType,
        targetId: targetId.trim(),
        asOf,
        vaultPath: vaultPath.trim(),
        overwrite,
      });
      if (!result.ok || !result.data) throw new Error(result.error || '导出对象摘要失败');
      setExportResult(result.data);
    } catch (exportError) {
      setError(exportError instanceof Error ? exportError.message : '导出对象摘要失败');
    } finally {
      setExporting(false);
    }
  };

  const copyMarkdown = async () => {
    if (!preview) return;
    await navigator.clipboard.writeText(preview.markdown);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  };

  return (
    <section className="obsidian-source-preview-page">
      <header className="evidence-review-hero obsidian-source-preview-hero">
        <div>
          <span className="panel-kicker">OBSIDIAN OBJECT SUMMARY</span>
          <h2><BookOpen size={19} />Obsidian 对象摘要</h2>
          <p>将一个领域、题材、产业链节点或个股的跨来源文本影响摘要整理成独立知识页，不复制新闻原文。</p>
        </div>
        <span className="obsidian-source-preview-badge"><ShieldCheck size={14} />派生只读摘要</span>
      </header>

      <div className="obsidian-source-preview-policy">
        <strong>当前边界</strong>
        <span>来源仍以数据库为准</span>
        <span>不复制原文</span>
        <span>不改变正式评分</span>
        <span>显式导出到 Vault</span>
      </div>

      <div className="obsidian-source-preview-toolbar">
        <label>
          对象类型
          <select value={targetType} onChange={(event) => setTargetType(event.target.value as TargetType)}>
            {(Object.keys(targetLabels) as TargetType[]).map((value) => <option value={value} key={value}>{targetLabels[value]}</option>)}
          </select>
        </label>
        <label>
          对象 ID
          <input value={targetId} onChange={(event) => setTargetId(event.target.value)} placeholder="例如 solar_pv" onKeyDown={(event) => { if (event.key === 'Enter') void loadPreview(); }} />
        </label>
        <label>
          观察截面
          <input type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)} />
        </label>
        <button type="button" className="primary-button" onClick={() => void loadPreview()} disabled={loading}>
          {loading ? <LoaderCircle className="spin" size={14} /> : <FileText size={14} />}生成摘要预览
        </button>
      </div>

      {error && <p className="quality-error">{error}</p>}
      {!preview && !error && !loading && (
        <div className="evidence-review-empty obsidian-source-preview-empty">
          <FileText size={22} />
          <strong>等待生成对象摘要</strong>
          <span>输入对象 ID 和有数据的观察截面后生成预览。</span>
        </div>
      )}

      {preview && (
        <div className="obsidian-source-preview-result">
          <div className="obsidian-source-preview-meta">
            <div><span>文档 ID</span><strong>{preview.doc_id}</strong></div>
            <div><span>方向</span><strong>{preview.summary.headline.directional_state}</strong></div>
            <div><span>正式评分影响</span><strong>否</strong></div>
            <div><span>状态</span><strong>{preview.summary.status}</strong></div>
          </div>
          <div className="obsidian-source-preview-path">
            <span>建议路径</span>
            <code>{preview.relative_path}</code>
          </div>
          <div className="text-evidence-impact-metrics">
            <div><span>支持压力</span><strong>{pct(preview.summary.headline.positive_pressure)}</strong></div>
            <div><span>约束压力</span><strong>{pct(preview.summary.headline.negative_pressure)}</strong></div>
            <div><span>净压力</span><strong>{pct(preview.summary.headline.net_pressure)}</strong></div>
            <div><span>冲突度</span><strong>{pct(preview.summary.headline.conflict_ratio)}</strong></div>
          </div>
          <details className="text-evidence-impact-summary" open>
            <summary>查看摘要证据分组</summary>
            <ItemList items={preview.summary.supporting_evidence} emptyText="当前没有支持证据。" />
            <ItemList items={preview.summary.constraining_evidence} emptyText="当前没有约束证据。" />
            <ItemList items={preview.summary.unresolved_evidence} emptyText="当前没有未决证据。" />
          </details>
          <div className="obsidian-source-preview-code-head">
            <div><strong>Markdown 对象摘要页</strong><span>只保存派生结论与证据 ID，不保存原文正文。</span></div>
            <button type="button" className="quiet-button" onClick={() => void copyMarkdown()}>
              {copied ? <Check size={14} /> : <Clipboard size={14} />}{copied ? '已复制' : '复制 Markdown'}
            </button>
          </div>
          <pre className="obsidian-source-preview-code"><code>{preview.markdown}</code></pre>
          <div className="obsidian-source-export-box">
            <div><strong>显式导出到 Vault</strong><span>系统只写入上方建议的相对路径。</span></div>
            <label>Vault 绝对路径<input value={vaultPath} onChange={(event) => setVaultPath(event.target.value)} placeholder="例如 D:\\Serendipity_obsidian" /></label>
            <label className="obsidian-source-export-check"><input type="checkbox" checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)} />允许覆盖同路径且内容不同的文件</label>
            <button type="button" className="primary-button" onClick={() => void exportSummary()} disabled={exporting}>
              {exporting ? <LoaderCircle className="spin" size={14} /> : <BookOpen size={14} />}{exporting ? '正在导出…' : '写入 Vault'}
            </button>
          </div>
          {exportResult && <div className="obsidian-source-export-result"><Check size={15} /><strong>{exportResult.export_status === 'created' ? '已创建' : exportResult.export_status === 'updated' ? '已更新' : '内容未变化'}</strong><code>{exportResult.absolute_path}</code></div>}
        </div>
      )}
    </section>
  );
}
