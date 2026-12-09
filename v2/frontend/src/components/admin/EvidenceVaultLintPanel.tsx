import { useState } from 'react';
import { AlertTriangle, CheckCircle2, FileCheck2, LoaderCircle, ScanLine, ShieldCheck } from 'lucide-react';
import { fetchEvidenceVaultLint, type VaultLintData, type VaultLintFinding } from '../../api/client';

const statusLabels: Record<string, string> = {
  passed: '通过',
  partial: '部分通过',
  blocked: '存在阻断',
};

const severityLabels: Record<string, string> = {
  error: '阻断',
  warning: '需处理',
  info: '提示',
};

const categoryLabels: Record<string, string> = {
  broken_link: '断链',
  broken_wikilink: 'Wiki 断链',
  missing_root_file: '固定入口缺失',
  frontmatter_invalid: 'Frontmatter 错误',
  source_frontmatter_incomplete: 'Source 字段不完整',
  duplicate_doc_id: 'doc_id 重复',
  duplicate_evidence_id: '来源重复映射',
  source_evidence_missing: '数据库证据缺失',
  source_relation_missing: '已确认关系缺失',
  future_source: '超出检查截面',
  orphan_page: '孤立页面',
  unreferenced_source: '未被引用的来源页',
  database_check_unavailable: '数据库检查不可用',
};

function statusClass(status: string) {
  return status === 'passed' ? 'passed' : status === 'partial' ? 'partial' : 'blocked';
}

function FindingCard({ finding }: { finding: VaultLintFinding }) {
  return (
    <article className={`vault-lint-finding ${finding.severity}`}>
      <div className="vault-lint-finding-head">
        <span className="vault-lint-severity">{severityLabels[finding.severity] || finding.severity}</span>
        <strong>{categoryLabels[finding.category] || finding.category}</strong>
      </div>
      <p>{finding.message}</p>
      {finding.path && <code>{finding.path}{finding.line ? `:${finding.line}` : ''}</code>}
    </article>
  );
}

export function EvidenceVaultLintPanel() {
  const [vaultPath, setVaultPath] = useState('D:\\Serendipity_obsidian');
  const [asOf, setAsOf] = useState('');
  const [data, setData] = useState<VaultLintData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const scan = async () => {
    const normalizedPath = vaultPath.trim();
    if (!normalizedPath) {
      setError('请输入 Obsidian Vault 的绝对路径。');
      setData(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const result = await fetchEvidenceVaultLint({ vaultPath: normalizedPath, asOf: asOf || undefined });
      if (!result.ok || !result.data) throw new Error(result.error || 'Vault 扫描失败');
      setData(result.data);
    } catch (scanError) {
      setData(null);
      setError(scanError instanceof Error ? scanError.message : 'Vault 扫描失败');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="vault-lint-page">
      <header className="evidence-review-hero vault-lint-hero">
        <div>
          <span className="panel-kicker">OBSIDIAN VAULT HEALTH</span>
          <h2><ScanLine size={19} />Vault 健康检查</h2>
          <p>检查固定入口、链接、Source Frontmatter 与数据库证据关联。扫描只读，不会删除、创建或改写 Vault 文件。</p>
        </div>
        <span className="obsidian-source-preview-badge"><ShieldCheck size={14} />只读扫描</span>
      </header>

      <div className="vault-lint-policy">
        <strong>判断边界</strong>
        <span>数据库是事实权威</span>
        <span>孤立来源页只提示</span>
        <span>不自动修复</span>
      </div>

      <div className="vault-lint-toolbar">
        <label>
          Vault 路径
          <input value={vaultPath} onChange={(event) => setVaultPath(event.target.value)} placeholder="D:\\Serendipity_obsidian" onKeyDown={(event) => { if (event.key === 'Enter') void scan(); }} />
        </label>
        <label>
          历史截面（可选）
          <input type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)} />
        </label>
        <button type="button" className="primary-button" onClick={() => void scan()} disabled={loading}>
          {loading ? <LoaderCircle size={14} className="spin" /> : <FileCheck2 size={14} />}扫描 Vault
        </button>
      </div>

      {error && <p className="quality-error">{error}</p>}
      {!data && !error && !loading && (
        <div className="evidence-review-empty vault-lint-empty">
          <ScanLine size={22} />
          <strong>等待扫描 Vault</strong>
          <span>默认路径是 D:\\Serendipity_obsidian，也可以替换为其他绝对路径。</span>
        </div>
      )}

      {data && (
        <div className="vault-lint-result">
          <div className={`vault-lint-status ${statusClass(data.status)}`}>
            {data.status === 'passed' ? <CheckCircle2 size={20} /> : <AlertTriangle size={20} />}
            <div><strong>{statusLabels[data.status] || data.status}</strong><span>{data.read_only ? '本次未写入任何文件' : '扫描策略异常'}</span></div>
          </div>
          <div className="vault-lint-summary">
            <div><span>Markdown 文件</span><strong>{data.summary.file_count}</strong></div>
            <div><span>Source 页面</span><strong>{data.summary.source_page_count}</strong></div>
            <div><span>链接</span><strong>{data.summary.link_count}</strong></div>
            <div><span>阻断 / 警告</span><strong>{data.summary.error_count} / {data.summary.warning_count}</strong></div>
          </div>
          {data.findings.length > 0 ? (
            <div className="vault-lint-findings">
              {data.findings.map((finding, index) => <FindingCard key={`${finding.category}:${finding.path || 'global'}:${index}`} finding={finding} />)}
            </div>
          ) : (
            <div className="vault-lint-empty-state"><CheckCircle2 size={17} />未发现需要处理的结构问题。</div>
          )}
          <details className="vault-lint-policy-details">
            <summary>查看扫描规则</summary>
            {data.policy.map((item) => <p key={item}>{item}</p>)}
          </details>
        </div>
      )}
    </section>
  );
}
