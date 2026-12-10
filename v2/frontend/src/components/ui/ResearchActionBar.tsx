import { useState } from 'react';
import { Check, Copy, FlaskConical, LineChart, Network } from 'lucide-react';
import {
  buildBacktestBasketUrl,
  buildSingleAgentLabUrl,
  buildVisualWorkbenchUrl,
  copyObsidianResearchCard,
  type ResearchActionPayload,
} from '../../features/shell/researchActionBus';
import { toast } from './ToastProvider';

export interface ResearchActionBarProps {
  payload: ResearchActionPayload;
  compact?: boolean;
  className?: string;
}

export function ResearchActionBar({ payload, compact = false, className = '' }: ResearchActionBarProps) {
  const [copied, setCopied] = useState(false);

  const canBacktest = Boolean((payload.symbols && payload.symbols.length > 0) || payload.boardCode);
  const canGraph = Boolean(payload.domainId || payload.objectId);

  const singleAgentUrl = buildSingleAgentLabUrl(payload);
  const backtestUrl = canBacktest ? buildBacktestBasketUrl(payload) : '';
  const graphUrl = canGraph ? buildVisualWorkbenchUrl(payload) : '';

  async function handleCopyObsidian() {
    const { ok } = await copyObsidianResearchCard(payload);
    if (ok) {
      setCopied(true);
      toast.success('已复制 Obsidian 研究卡片到剪贴板（纯前端生成，零自动写盘）');
      window.setTimeout(() => setCopied(false), 1800);
    } else {
      toast.error('剪贴板不可用，请检查浏览器权限');
    }
  }

  const btnClass = compact
    ? 'inline-flex items-center gap-1 px-2 py-1 rounded-md border text-[11px] font-medium transition-colors'
    : 'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition-colors';

  const baseStyle: React.CSSProperties = {
    borderColor: 'var(--border-subtle)',
    background: 'var(--surface-2)',
    color: 'var(--fg-primary)',
    textDecoration: 'none',
    cursor: 'pointer',
  };

  return (
    <div
      className={`flex flex-wrap items-center gap-1.5 ${className}`}
      data-component="research-action-bar"
      data-kind={payload.kind}
      aria-label="研究动作总线"
    >
      <a
        href={singleAgentUrl}
        className={btnClass}
        style={baseStyle}
        title="仅预填单 Agent 实验室新建表单，绝不自动发起付费 LLM 调用"
      >
        <FlaskConical size={compact ? 12 : 13} style={{ color: 'var(--accent)' }} />
        <span>送入单 Agent 验证</span>
      </a>

      {canBacktest && (
        <a
          href={backtestUrl}
          className={btnClass}
          style={baseStyle}
          title="携带标的或东财板块代码跳转至回测复盘运行区"
        >
          <LineChart size={compact ? 12 : 13} style={{ color: 'var(--up)' }} />
          <span>导入回测篮子</span>
        </a>
      )}

      {canGraph && (
        <a
          href={graphUrl}
          className={btnClass}
          style={baseStyle}
          title="在图谱工作台中自动定位并聚焦该领域或对象"
        >
          <Network size={compact ? 12 : 13} style={{ color: 'var(--gold)' }} />
          <span>定位到图谱</span>
        </a>
      )}

      <button
        type="button"
        onClick={() => void handleCopyObsidian()}
        className={btnClass}
        style={baseStyle}
        title="纯前端生成含三时间口径与 QDC 要点的 Markdown 卡片并复制到剪贴板"
      >
        {copied ? (
          <Check size={compact ? 12 : 13} style={{ color: 'var(--up)' }} />
        ) : (
          <Copy size={compact ? 12 : 13} style={{ color: 'var(--fg-secondary)' }} />
        )}
        <span>{copied ? '已复制卡片' : '复制 Obsidian 卡片'}</span>
      </button>
    </div>
  );
}
