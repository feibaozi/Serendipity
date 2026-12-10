export interface ObsidianCardFact {
  label: string;
  value: string;
}

export interface ObsidianCardInput {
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
}

function escapeYaml(value: string): string {
  return value.replace(/"/g, '\\"').replace(/\r?\n/g, ' ').trim();
}

export function buildObsidianResearchCard(input: ObsidianCardInput): string {
  const nowIso = new Date().toISOString();
  const tags = [
    'serendipity',
    `serendipity/${input.kind}`,
    ...(input.domainId ? [`domain/${input.domainId}`] : []),
    ...(input.boardCode ? [`board/${input.boardCode.replace(/[^a-zA-Z0-9_-]/g, '')}`] : []),
  ];

  const lines: string[] = [
    '---',
    `title: "${escapeYaml(input.title)}"`,
    `kind: ${input.kind}`,
    `source_surface: "${escapeYaml(input.sourceSurface)}"`,
    `created_at: "${nowIso}"`,
    ...(input.tradeDate ? [`trade_date: "${escapeYaml(input.tradeDate)}"`] : []),
    ...(input.availableDate ? [`available_date: "${escapeYaml(input.availableDate)}"`] : []),
    ...(input.asOf ? [`as_of: "${escapeYaml(input.asOf)}"`] : []),
    ...(input.domainId ? [`domain_id: "${escapeYaml(input.domainId)}"`] : []),
    ...(input.objectId ? [`object_id: "${escapeYaml(input.objectId)}"`] : []),
    ...(input.boardCode ? [`board_code: "${escapeYaml(input.boardCode)}"`] : []),
    ...(input.symbols && input.symbols.length > 0 ? [`symbols: [${input.symbols.slice(0, 12).map((s) => `"${escapeYaml(s)}"`).join(', ')}]`] : []),
    `tags: [${tags.join(', ')}]`,
    '---',
    '',
    `# ${input.title}`,
    '',
    `> 来源视图：${input.sourceSurface} · 交易日：${input.tradeDate || '未指定'} · 可知日期：${input.availableDate || input.tradeDate || '未指定'} · 生成时点：${nowIso}`,
    '',
  ];

  if (input.summary) {
    lines.push('## 核心摘要', '', input.summary.trim(), '');
  }

  if (input.facts && input.facts.length > 0) {
    lines.push('## QDC 事实要点', '');
    for (const fact of input.facts) {
      lines.push(`- **${fact.label}**：${fact.value}`);
    }
    lines.push('');
  }

  if (input.symbols && input.symbols.length > 0) {
    const primary = input.symbols[0];
    lines.push(
      '## 关联标的与动态图嵌入',
      '',
      `- 标的清单：${input.symbols.slice(0, 15).join(', ')}`,
      '',
      '```bash',
      `# 可选：在 Obsidian 市场脚本中生成动态 K 线图（人工执行，不自动写库）`,
      `python scripts/obsidian_market/live_chart.py --symbol ${primary} --days 120`,
      '```',
      '',
    );
  }

  if (input.citations && input.citations.length > 0) {
    lines.push('## 来源引用与口径备注', '');
    for (const cite of input.citations.slice(0, 8)) {
      lines.push(`- ${cite}`);
    }
    lines.push('');
  }

  lines.push('---', '*由 Serendipity V2 研究动作总线在浏览器端生成（零自动写盘、零直接修改个人知识库）。*');
  return lines.join('\n');
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall through to execCommand fallback
    }
  }
  if (typeof document === 'undefined') return false;
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', 'true');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  } finally {
    document.body.removeChild(area);
  }
  return ok;
}
