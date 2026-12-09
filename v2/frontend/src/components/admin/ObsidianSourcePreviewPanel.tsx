import { useState } from 'react';
import { BookOpen, Check, Clipboard, FileText, LoaderCircle, ShieldCheck } from 'lucide-react';
import {
  exportEvidenceObsidianSource,
  fetchEvidenceObsidianSourcePreview,
  type ObsidianSourceExportData,
  type ObsidianSourcePreviewData,
} from '../../api/client';

function qualityLabel(level?: string) {
  return {
    full_text: '完整正文',
    summary_only: '仅有摘要',
    metadata_only: '仅有元数据',
    not_applicable: '非文本证据',
  }[level || ''] || '文本状态未知';
}

export function ObsidianSourcePreviewPanel() {
  const [relationId, setRelationId] = useState('');
  const [asOf, setAsOf] = useState('');
  const [preview, setPreview] = useState<ObsidianSourcePreviewData | null>(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [vaultPath, setVaultPath] = useState('');
  const [overwrite, setOverwrite] = useState(false);
  const [exportResult, setExportResult] = useState<ObsidianSourceExportData | null>(null);

  const loadPreview = async () => {
    const normalizedId = relationId.trim();
    if (!normalizedId) {
      setError('请输入已确认的证据关系 ID。');
      setPreview(null);
      return;
    }
    setLoading(true);
    setError(null);
    setCopied(false);
    setExportResult(null);
    try {
      const result = await fetchEvidenceObsidianSourcePreview(normalizedId, asOf || undefined);
      if (!result.ok || !result.data) throw new Error(result.error || '读取 Obsidian 源页预览失败');
      setPreview(result.data);
    } catch (loadError) {
      setPreview(null);
      setError(loadError instanceof Error ? loadError.message : '读取 Obsidian 源页预览失败');
    } finally {
      setLoading(false);
    }
  };

  const exportSource = async () => {
    if (!preview) return;
    const normalizedPath = vaultPath.trim();
    if (!normalizedPath) {
      setError('请输入后端可访问的 Obsidian Vault 绝对路径。');
      return;
    }
    setExporting(true);
    setError(null);
    setExportResult(null);
    try {
      const result = await exportEvidenceObsidianSource({
        relationId,
        vaultPath: normalizedPath,
        asOf: asOf || undefined,
        overwrite,
      });
      if (!result.ok || !result.data) throw new Error(result.error || '导出 Obsidian 源页失败');
      setExportResult(result.data);
    } catch (exportError) {
      setError(exportError instanceof Error ? exportError.message : '导出 Obsidian 源页失败');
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
          <span className="panel-kicker">OBSIDIAN SOURCE PREVIEW</span>
          <h2><BookOpen size={19} />Obsidian 源页预览</h2>
          <p>把一条已确认的证据关系整理成可审阅的 Markdown 源页，供后续人工复制或接入 Vault 导出。</p>
        </div>
        <span className="obsidian-source-preview-badge"><ShieldCheck size={14} />只读预览</span>
      </header>

      <div className="obsidian-source-preview-policy">
        <strong>当前边界</strong>
        <span>只接受已确认关系</span>
        <span>不写入数据库</span>
        <span>不写入 Obsidian Vault</span>
        <span>不调用 LLM</span>
      </div>

      <div className="obsidian-source-preview-toolbar">
        <label>
          证据关系 ID
          <input
            value={relationId}
            onChange={(event) => setRelationId(event.target.value)}
            placeholder="例如 rel_..."
            onKeyDown={(event) => { if (event.key === 'Enter') void loadPreview(); }}
          />
        </label>
        <label>
          历史截面（可选）
          <input type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)} />
        </label>
        <button type="button" className="primary-button" onClick={() => void loadPreview()} disabled={loading}>
          {loading ? <LoaderCircle className="spin" size={14} /> : <FileText size={14} />}
          生成源页预览
        </button>
      </div>

      {error && <p className="quality-error">{error}</p>}
      {!preview && !error && !loading && (
        <div className="evidence-review-empty obsidian-source-preview-empty">
          <FileText size={22} />
          <strong>等待输入已确认的证据关系</strong>
          <span>可先在“候选关联审核”中确认关系，再复制关系 ID 到这里。</span>
        </div>
      )}
      {preview && (
        <div className="obsidian-source-preview-result">
          <div className="obsidian-source-preview-meta">
            <div><span>文档 ID</span><strong>{preview.doc_id}</strong></div>
            <div><span>文本质量</span><strong>{qualityLabel(preview.text_quality.level)}</strong></div>
            <div><span>写入状态</span><strong>未写入</strong></div>
          </div>
          <div className="obsidian-source-preview-path">
            <span>建议路径</span>
            <code>{preview.relative_path}</code>
          </div>
          <div className="obsidian-source-preview-code-head">
            <div><strong>Markdown 源页</strong><span>可复制审阅，后续切片再接入 Vault 导出。</span></div>
            <button type="button" className="quiet-button" onClick={() => void copyMarkdown()}>
              {copied ? <Check size={14} /> : <Clipboard size={14} />}
              {copied ? '已复制' : '复制 Markdown'}
            </button>
          </div>
          <pre className="obsidian-source-preview-code"><code>{preview.markdown}</code></pre>
          <div className="obsidian-source-export-box">
            <div>
              <strong>显式导出到 Vault</strong>
              <span>路径由你指定；系统只写入上方建议的相对路径。</span>
            </div>
            <label>
              Vault 绝对路径
              <input value={vaultPath} onChange={(event) => setVaultPath(event.target.value)} placeholder="例如 C:\\Users\\...\\MyVault" />
            </label>
            <label className="obsidian-source-export-check">
              <input type="checkbox" checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)} />
              允许覆盖同路径且内容不同的文件
            </label>
            <button type="button" className="primary-button" onClick={() => void exportSource()} disabled={exporting}>
              {exporting ? <LoaderCircle className="spin" size={14} /> : <BookOpen size={14} />}
              {exporting ? '正在导出…' : '写入 Vault'}
            </button>
          </div>
          {exportResult && (
            <div className="obsidian-source-export-result">
              <Check size={15} />
              <strong>{exportResult.export_status === 'created' ? '已创建' : exportResult.export_status === 'updated' ? '已更新' : '内容未变化'}</strong>
              <code>{exportResult.absolute_path}</code>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
