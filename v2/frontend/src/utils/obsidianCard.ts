export interface ObsidianCardFact {
  label: string;
  value: string;
}

export interface ObsidianExternalSignal {
  sourceCategory: string;
  sourceKey: string;
  displayLabel: string;
  summaryText?: string;
  rationaleNote?: string;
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
  personalNote?: string;
  externalSignals?: ObsidianExternalSignal[];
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

  if (input.personalNote && input.personalNote.trim()) {
    lines.push('## 个人研判备注', '', input.personalNote.trim(), '');
  }

  if (input.externalSignals && input.externalSignals.length > 0) {
    lines.push('## 关联外部影响源', '');
    for (const sig of input.externalSignals) {
      const summaryPart = sig.summaryText ? ` · ${sig.summaryText}` : '';
      const rationalePart = sig.rationaleNote ? ` — 传导理由：${sig.rationaleNote}` : '';
      lines.push(`- [${sig.sourceCategory}] **${sig.displayLabel}** (\`${sig.sourceKey}\`)${summaryPart}${rationalePart}`);
    }
    lines.push('');
  }

  lines.push('---', '*由 Serendipity V2 研究动作总线在浏览器端生成（零自动写盘、零直接修改个人知识库）。*');
  return lines.join('\n');
}

export interface DailyWorkbenchObsidianInput {
  tradeDate: string;
  domainName: string;
  environment?: {
    totalScore?: number | null;
    regimeLabel?: string | null;
  } | null;
  breadth?: {
    upCount?: number | null;
    downCount?: number | null;
    limitUpCount?: number | null;
    limitDownCount?: number | null;
    amountYuan?: number | null;
  } | null;
  causalHmm?: {
    dominantLabel?: string | null;
    probabilities?: Record<string, number>;
    sampleAdequacyBadge?: string | null;
  } | null;
  broadIndices?: Array<{
    name: string;
    close: number | null;
    pct1d: number | null;
    pct5d: number | null;
  }>;
  scissors?: {
    largeVsSmall1d?: number | null;
    largeVsSmall5d?: number | null;
    valueVsStar1d?: number | null;
    valueVsStar5d?: number | null;
  } | null;
  styles?: Array<{
    shortLabel: string;
    spread1dPct: number | null;
    spread5dPct: number | null;
  }>;
  topSectors?: Array<{
    name: string;
    boardCode: string;
    ret1d: number | null;
    ret5d: number | null;
    topLeader?: string | null;
  }>;
  crossDomains?: Array<{
    name: string;
    topThemeName?: string | null;
    topThemeScore?: number | null;
    heatingCount: number;
    coolingCount: number;
    priorityActionCount: number;
  }>;
  topCitations?: Array<{
    title: string;
    availableDate?: string | null;
    objects?: string[];
  }>;
  watchlistItems?: Array<{
    stockCode: string;
    stockName: string | null;
    groupName: string;
    pct1d: number | null;
    factScore: number | null;
    factRating: string | null;
    newsHitCount7d: number;
    note?: string;
  }>;
  paperPortfolios?: Array<{
    name: string;
    latestNav: number;
    dailyReturnPct: number | null;
    dailyExcessPct: number | null;
    pendingEod: boolean;
    pendingOrdersCount: number;
  }>;
  personalNote?: string;
  externalSignals?: ObsidianExternalSignal[];
}

function fmtPctMd(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  return `${val > 0 ? '+' : ''}${val.toFixed(2)}%`;
}

function fmtAmountYi(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  return `${(val / 1e8).toFixed(2)} 亿元`;
}

export function buildDailyWorkbenchObsidianMarkdown(input: DailyWorkbenchObsidianInput): string {
  const nowIso = new Date().toISOString();
  const tradeDate = input.tradeDate || nowIso.slice(0, 10);
  const lines: string[] = [
    '---',
    `title: "Serendipity 盘后投研日报 · ${escapeYaml(tradeDate)}"`,
    'kind: daily_workbench_brief',
    'source_surface: "今日工作台 · 全站总控台"',
    `trade_date: "${escapeYaml(tradeDate)}"`,
    `domain: "${escapeYaml(input.domainName || '全市场')}"`,
    `created_at: "${nowIso}"`,
    'formal_text_score_impact: false',
    'tags: [serendipity, serendipity/daily-brief, workbench]',
    '---',
    '',
    `# Serendipity 盘后投研日报（${tradeDate}）`,
    '',
    `> 聚焦领域：${input.domainName || '全市场'} · 生成时点：${nowIso} · 口径：QDC 本地统一双库只读 + 单向只读量化印证（ADR-01/02/05/10/16/19/20）`,
    '',
    '## 1. 全市场 30 秒态势与双状态印证',
    '',
  ];

  const envScore = input.environment?.totalScore != null ? `${input.environment.totalScore.toFixed(2)} / 100` : '--';
  lines.push(`- **规则市场环境**：${input.environment?.regimeLabel || '--'}（综合分 ${envScore}）`);
  if (input.breadth) {
    lines.push(
      `- **涨跌宽度与成交额**：上涨 ${input.breadth.upCount ?? '--'} / 下跌 ${input.breadth.downCount ?? '--'} · 涨停 ${input.breadth.limitUpCount ?? '--'} / 跌停 ${input.breadth.limitDownCount ?? '--'} · 成交额 ${fmtAmountYi(input.breadth.amountYuan)}`,
    );
  }
  if (input.causalHmm?.dominantLabel) {
    const probs = input.causalHmm.probabilities ?? {};
    const bull = probs.risk_on_bull != null ? `${(probs.risk_on_bull * 100).toFixed(0)}%` : '--';
    const mid = probs.choppy_neutral != null ? `${(probs.choppy_neutral * 100).toFixed(0)}%` : '--';
    const bear = probs.risk_off_bear != null ? `${(probs.risk_off_bear * 100).toFixed(0)}%` : '--';
    lines.push(
      `- **因果 HMM 前向滤波印证**：${input.causalHmm.dominantLabel}（牛 ${bull} / 震荡 ${mid} / 熊 ${bear}）${input.causalHmm.sampleAdequacyBadge ? ` · [${input.causalHmm.sampleAdequacyBadge}]` : ''}（单向只读，不改主观分）`,
    );
  }
  lines.push('');

  if (input.broadIndices && input.broadIndices.length > 0) {
    lines.push('## 2. 核心宽基指数与剪刀差', '');
    lines.push('| 宽基指数 | 收盘 | 1D 涨跌 | 5D 涨跌 |', '| :--- | ---: | ---: | ---: |');
    for (const idx of input.broadIndices) {
      lines.push(
        `| ${idx.name} | ${idx.close != null ? idx.close.toFixed(2) : '--'} | ${fmtPctMd(idx.pct1d)} | ${fmtPctMd(idx.pct5d)} |`,
      );
    }
    if (input.scissors) {
      lines.push(
        '',
        `- **大小盘剪刀差（沪深300 - 中证1000）**：1D ${fmtPctMd(input.scissors.largeVsSmall1d)} · 5D ${fmtPctMd(input.scissors.largeVsSmall5d)}`,
        `- **价值/科创剪刀差（上证50 - 科创50）**：1D ${fmtPctMd(input.scissors.valueVsStar1d)} · 5D ${fmtPctMd(input.scissors.valueVsStar5d)}`,
      );
    }
    lines.push('');
  }

  if (input.styles && input.styles.length > 0) {
    lines.push('## 3. Lite-Barra 8 风格风口（Top20% - Bottom20%）', '');
    lines.push('| 风格 | 当日分位差 | 近5日分位差 |', '| :--- | ---: | ---: |');
    for (const st of input.styles) {
      lines.push(`| ${st.shortLabel} | ${fmtPctMd(st.spread1dPct)} | ${fmtPctMd(st.spread5dPct)} |`);
    }
    lines.push('');
  }

  if (input.topSectors && input.topSectors.length > 0) {
    lines.push('## 4. 东财领涨板块 Top 5（ADR-02 已观测成分口径）', '');
    for (const sec of input.topSectors.slice(0, 5)) {
      lines.push(
        `- **${sec.name}**（\`${sec.boardCode}\`）：1D ${fmtPctMd(sec.ret1d)} · 5D ${fmtPctMd(sec.ret5d)}${sec.topLeader ? ` · 领涨股 ${sec.topLeader}` : ''}`,
      );
    }
    lines.push('- *注：东财板块历史完整分母未知（`expected_member_count=NULL, member_ranking_ready=False`）。*', '');
  }

  if (input.crossDomains && input.crossDomains.length > 0) {
    lines.push('## 5. 跨领域全景主线', '');
    for (const dom of input.crossDomains) {
      const topStr = dom.topThemeName
        ? `${dom.topThemeName} (${dom.topThemeScore != null ? dom.topThemeScore.toFixed(1) : '--'})`
        : '暂无快照';
      lines.push(
        `- **${dom.name}**：头部题材 ${topStr} · 升温 ${dom.heatingCount} / 降温 ${dom.coolingCount} · 优先动作 ${dom.priorityActionCount}`,
      );
    }
    lines.push('');
  }

  if (input.topCitations && input.topCitations.length > 0) {
    lines.push('## 6. Top 5 冻结新闻与事件引用（盘后研究口径，不改量化分）', '');
    for (const [idx, cite] of input.topCitations.slice(0, 5).entries()) {
      const objStr = cite.objects?.length ? ` · 关联：${cite.objects.slice(0, 3).join('、')}` : '';
      lines.push(`${idx + 1}. ${cite.title}（${cite.availableDate || tradeDate}${objStr}）`);
    }
    lines.push('');
  }

  if (input.watchlistItems && input.watchlistItems.length > 0) {
    lines.push('## 7. 个人自选异动摘要', '');
    for (const item of input.watchlistItems.slice(0, 10)) {
      const v3 = item.factScore != null ? `v3 ${item.factScore.toFixed(1)}/${item.factRating || '-'}` : 'v3 --';
      const news = item.newsHitCount7d > 0 ? ` · 7日新闻 ${item.newsHitCount7d} 篇` : '';
      const note = item.note ? ` · 备注：${item.note}` : '';
      lines.push(
        `- [${item.groupName}] **${item.stockName || item.stockCode}** (\`${item.stockCode}\`)：1D ${fmtPctMd(item.pct1d)} · ${v3}${news}${note}`,
      );
    }
    lines.push('');
  }

  if (input.paperPortfolios && input.paperPortfolios.length > 0) {
    lines.push('## 8. 活跃量化盘后模拟盘快览', '');
    for (const p of input.paperPortfolios) {
      lines.push(
        `- **${p.name}**：净值 ${p.latestNav.toFixed(4)} · 当日 ${fmtPctMd(p.dailyReturnPct)}（超额 ${fmtPctMd(p.dailyExcessPct)}）· ${p.pendingEod ? '待推进 EOD' : '已记账'} · 次日建议单 ${p.pendingOrdersCount} 笔`,
      );
    }
    lines.push('');
  }

  if (input.personalNote && input.personalNote.trim()) {
    lines.push('## 9. 个人研判备注', '', input.personalNote.trim(), '');
  }

  if (input.externalSignals && input.externalSignals.length > 0) {
    lines.push('## 10. 关联外部影响源', '');
    for (const sig of input.externalSignals) {
      const summaryPart = sig.summaryText ? ` · ${sig.summaryText}` : '';
      const rationalePart = sig.rationaleNote ? ` — 传导理由：${sig.rationaleNote}` : '';
      lines.push(`- [${sig.sourceCategory}] **${sig.displayLabel}** (\`${sig.sourceKey}\`)${summaryPart}${rationalePart}`);
    }
    lines.push('');
  }

  lines.push('---', '*由 Serendipity V2 今日工作台纯前端生成并复制到剪贴板（零自动写盘、零修改 D:/个人知识库，ADR-10）。*');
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
