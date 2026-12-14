/**
 * Pure frontend clipboard-only Obsidian Markdown card generators for Quant Studio (ADR-10).
 * Strictly ZERO disk writes — never touches D:/个人知识库.
 */
import type {
  QuantPaperPortfolioDetail,
  QuantPostmortemResponse,
  QuantSingleFactorEvalResponse,
  QuantStrategyDetail,
} from '../api/quant';

function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return 'N/A';
  return `${(v * 100).toFixed(digits)}%`;
}

export function buildFactorEvalObsidianMarkdown(ev: QuantSingleFactorEvalResponse): string {
  const s = ev.ic_summary;
  return [
    `# 量化因子检验报告 · ${ev.factor_id} (${ev.factor_version})`,
    '',
    `- **样本跨度**：${ev.start_date} ~ ${ev.end_date}（${ev.trading_days} 交易日 · ${ev.sample_adequacy_detail.badge}）`,
    `- **Rank IC / Rank ICIR**：${s.rank_ic_mean?.toFixed(4) ?? 'N/A'} / ${s.rank_icir?.toFixed(3) ?? 'N/A'}`,
    `- **Newey-West t / p**：${s.rank_ic_nw_t?.toFixed(2) ?? 'N/A'} / ${s.rank_ic_nw_p?.toFixed(4) ?? 'N/A'}`,
    `- **单调性得分**：${ev.quantiles.monotonicity.score?.toFixed(2) ?? 'N/A'}`,
    `- **多头双边换手**：${fmtPct(ev.quantiles.turnover.top_mean)}`,
    '',
    '> *由 Serendipity V2 量化工作坊生成（纯剪贴板导出，ADR-05 独立于主观研究总分）*',
  ].join('\n');
}

export function buildStrategyArchiveObsidianMarkdown(st: QuantStrategyDetail): string {
  const v = st.versions[0];
  return [
    `# 量化策略档案 · ${st.name} (${st.strategy_id}@${st.active_version || 'v1'})`,
    '',
    `- **范式 / 来源**：${st.strategy_kind} · ${st.source_kind}`,
    `- **状态**：${st.status}`,
    `- **说明**：${st.description || '无'}`,
    ...(v
      ? [
          `- **配置指纹 (SHA-256)**：\`${v.config_sha256.slice(0, 16)}\``,
          `- **股票池 / 调仓 / 配权**：${v.config?.universe_id ?? 'N/A'} / ${v.config?.rebalance_freq ?? 'N/A'} / ${v.config?.weighting_method ?? 'N/A'}`,
        ]
      : []),
    '',
    '> *由 Serendipity V2 量化工作坊生成（纯剪贴板导出，零写盘）*',
  ].join('\n');
}

export function buildPaperPortfolioObsidianMarkdown(port: QuantPaperPortfolioDetail): string {
  const lastNav = port.nav_curve[port.nav_curve.length - 1];
  const topHoldings = port.positions
    .slice(0, 10)
    .map((p) => `| ${p.instrument_id} | ${p.total_shares} | ${fmtPct(p.weight)} | ¥${p.market_value.toLocaleString('zh-CN')} |`);

  return [
    `# 盘后模拟盘跟踪月报 · ${port.name}`,
    '',
    `- **组合 ID / 策略版本**：\`${port.portfolio_id}\` · \`${port.strategy_id}@${port.strategy_version}\``,
    `- **最新记账日**：${port.latest_trade_day || '尚未推进'}`,
    `- **模拟净值 / 权益**：${port.latest_nav.toFixed(4)} / ¥${port.latest_equity.toLocaleString('zh-CN')}`,
    ...(lastNav
      ? [
          `- **理论回测净值 / 执行偏差 (IS)**：${lastNav.theoretical_nav.toFixed(4)} / ${lastNav.implementation_shortfall_bps.toFixed(1)} bps`,
        ]
      : []),
    `- **明日建议调仓单**：${port.pending_orders.length} 笔（手工核验，非自动下单）`,
    '',
    '## 最新前 10 持仓',
    '| 标的 | 股数 | 权重 | 市值 |',
    '| --- | ---: | ---: | ---: |',
    ...(topHoldings.length > 0 ? topHoldings : ['| 暂无持仓 | — | — | — |']),
    '',
    '> *由 Serendipity V2 量化工作坊盘后模拟盘生成（纯剪贴板导出，遵循 ADR-10 零自动写盘）*',
  ].join('\n');
}

export function buildPostmortemObsidianMarkdown(
  pm: QuantPostmortemResponse,
  baseMarkdown?: string,
): string {
  const section = [
    pm.obsidian_markdown.trim(),
    '',
    `- **审计 Run ID**：\`${pm.copilot_run_id}\` · 输入摘要 \`${pm.input_payload_bytes} B\``,
    '> *由 Serendipity V2 量化工作坊投委会 AI 诊断医生生成（纯剪贴板导出，遵循 ADR-10 零写盘）*',
  ].join('\n');
  if (baseMarkdown && baseMarkdown.trim()) {
    return `${baseMarkdown.trim()}\n\n---\n\n${section}`;
  }
  return section;
}

export async function copyMarkdownToClipboard(markdown: string): Promise<boolean> {
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(markdown);
      return true;
    }
  } catch {
    // Fallback below
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = markdown;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}
