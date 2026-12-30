import React, { useMemo, useState } from 'react';
import { motion } from 'motion/react';
import {
  ArrowUpRight,
  BookOpen,
  Check,
  Copy,
  Database,
  FileCode2,
  Shield,
  Terminal as TerminalIcon,
} from 'lucide-react';
import TerminalReplay from '@/components/terminal-replay';
import { SpotlightCard } from '@/components/SpotlightCard';
import {
  GITHUB_REPO_URL,
  KEY_ADRS,
  ROUTE_BREAKDOWN,
  type AdrEntry,
  type Lang,
  type Theme,
} from '@/data/siteData';

interface ArchitecturePageProps {
  lang: Lang;
  theme: Theme;
}

const ZERO_DATA_COMMANDS = `git clone https://github.com/feibaozi/Serendipity.git
cd Serendipity
Copy-Item .env.example .env
pip install -r requirements.txt
cd v2/frontend; npm ci; cd ../..
cd v2/backend; python -m pytest -m core; cd ../..
.\\start_v2.ps1`;

const ENV_VARS_TABLE = [
  {
    key: 'SERENDIPITY_MARKET_DB',
    role: { en: 'Unified market facts SQLite (opened ?mode=ro by all app services)', zh: '统一市场事实库 qdc_market.sqlite（业务查询强制 ?mode=ro 只读）' },
  },
  {
    key: 'SERENDIPITY_APP_DB',
    role: { en: 'Core business & user asset SQLite (auto-initialized from schema_app_core.sql, 89 tables)', zh: '业务应用与个人资产库 serendipity_app.sqlite（89 核心表自动建表）' },
  },
  {
    key: 'SERENDIPITY_COCKPIT_DB',
    role: { en: 'Derived market cockpit accelerator (6 tables: Macro ERP, Capital, ETF Flows, Ladder)', zh: '盘面总控派生加速库 market_cockpit.sqlite（6 张宏观/资金宽表）' },
  },
  {
    key: 'SERENDIPITY_QDC_ROOT',
    role: { en: 'Read-only raw Parquet volumes (1m/5m intraday, ETF PCF, chip supply, 06 external ref)', zh: '本地只读 Parquet 原卷目录（1m 分时、ETF PCF、筹码与 06 外部参考）' },
  },
  {
    key: 'SERENDIPITY_QUANT_LAKE_ROOT',
    role: { en: 'Derived 10-year PIT columnar Parquet lake (DuckDB + Polars, 2017–2026, 100 cols)', zh: '量化工作坊 10 年 PIT 列式湖目录（DuckDB + Polars，2017–2026 · 100 列）' },
  },
];

export function ArchitecturePage({ lang, theme }: ArchitecturePageProps) {
  const [adrFilter, setAdrFilter] = useState<'all' | AdrEntry['group']>('all');
  const [copied, setCopied] = useState(false);

  const visibleAdrs = useMemo(
    () => (adrFilter === 'all' ? KEY_ADRS : KEY_ADRS.filter((a) => a.group === adrFilter)),
    [adrFilter],
  );

  const copyCommands = () => {
    try {
      navigator.clipboard.writeText(ZERO_DATA_COMMANDS);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  return (
    <div className="mx-auto max-w-7xl px-5 py-12 sm:px-8">
      {/* Header */}
      <div className="max-w-3xl border-b pb-8" style={{ borderColor: 'var(--border-hairline)' }}>
        <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
          {lang === 'en' ? 'SYSTEM ARCHITECTURE · ADRS · QUICK START' : '系统架构 · 工程宪法 · 双轨部署'}
        </div>
        <h1 className="font-editorial mt-2 text-4xl sm:text-5xl" style={{ color: 'var(--fg-primary)' }}>
          {lang === 'en'
            ? 'Five-layer local data sovereignty, engineered for zero surprises.'
            : '五层本地数据主权架构，把每条红线写进代码与测试。'}
        </h1>
        <p className="mt-3 text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
          {lang === 'en'
            ? 'No cloud lock-in, no silent background spend, no destructive migrations. Every market read is strictly ?mode=ro, every paid LLM endpoint enforces HTTP 403 confirmation, and all 343 offline core tests run in GitHub Actions CI.'
            : '无云端绑定、无静默后台扣费、零破坏性库迁移。所有行情读取严格 ?mode=ro，所有付费 LLM 端点强制 HTTP 403 确认门禁，343 项离线核心单测在 GitHub Actions 云端持续绿灯验证。'}
        </p>
      </div>

      {/* 1. 5-LAYER DATA TOPOLOGY SVG */}
      <section className="mt-12">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
              {lang === 'en' ? '01 · FIVE-LAYER LOCAL TOPOLOGY' : '01 · 五层本地数据拓扑'}
            </div>
            <h2 className="font-editorial mt-1 text-3xl" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'SQLite WAL + DuckDB/Polars PIT Lake + Isolated Sidecars' : '双 SQLite + DuckDB/Polars 列式湖 + 安全隔离边车'}
            </h2>
          </div>
          <a
            href={`${GITHUB_REPO_URL}/blob/main/v2/docs/handbook/modules/10-data-layer-schema-dictionary.md`}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 text-xs font-bold hover:underline"
            style={{ color: 'var(--accent)' }}
          >
            <Database size={14} />
            <span>{lang === 'en' ? 'Full Schema Dictionary (116 Active Tables)' : '查看完整全库表字段字典（116 活跃表）'}</span>
            <ArrowUpRight size={13} />
          </a>
        </div>

        <div className="device-frame overflow-hidden rounded-2xl p-3 sm:p-5">
          <img
            src={lang === 'en' ? './diagrams/architecture-topology-en.svg' : './diagrams/architecture-topology-zh.svg'}
            alt={lang === 'en' ? 'System Architecture & 5-Layer Local Data Topology' : '系统架构与五层本地数据拓扑'}
            className="w-full rounded-xl"
          />
        </div>
      </section>

      {/* 2. 397 ROUTE BREAKDOWN + OBSIDIAN COMPANION */}
      <section className="mt-14 grid gap-6 lg:grid-cols-12">
        <SpotlightCard className="p-6 lg:col-span-7" hoverLift={false}>
          <div className="flex items-center justify-between gap-3">
            <div>
              <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
                {lang === 'en' ? '02 · FASTAPI /API/V2 SURFACE' : '02 · FASTAPI /API/V2 路由分布'}
              </div>
              <h3 className="mt-1 text-xl font-bold" style={{ color: 'var(--fg-primary)' }}>
                {lang === 'en' ? '397 Active Routes · 25 Modules · Sealed = 0' : '397 条活跃路由 · 25 模块 · 封存多 Agent = 0'}
              </h3>
            </div>
            <FileCode2 size={18} style={{ color: 'var(--accent)' }} />
          </div>

          <div className="mt-5 space-y-2.5">
            {ROUTE_BREAKDOWN.map((r) => (
              <div key={r.module} className="grid grid-cols-12 items-center gap-2 text-xs">
                <span className="font-mono-tech col-span-5 truncate font-semibold sm:col-span-4" style={{ color: 'var(--fg-primary)' }}>
                  {r.module}
                </span>
                <div className="col-span-5 h-2 overflow-hidden rounded-full sm:col-span-6" style={{ background: 'var(--bg-subtle)' }}>
                  <motion.div
                    initial={{ width: 0 }}
                    whileInView={{ width: `${Math.max(8, (r.count / 102) * 100)}%` }}
                    viewport={{ once: true }}
                    transition={{ duration: 0.6, ease: 'easeOut' }}
                    className="h-full rounded-full"
                    style={{ background: r.accent }}
                  />
                </div>
                <span className="font-mono-tech col-span-2 text-right font-bold" style={{ color: 'var(--fg-secondary)' }}>
                  {r.count}
                </span>
              </div>
            ))}
          </div>
        </SpotlightCard>

        <SpotlightCard className="flex flex-col justify-between p-6 lg:col-span-5" hoverLift={false}>
          <div>
            <div className="flex items-center justify-between">
              <span className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--amber)' }}>
                {lang === 'en' ? 'OBSIDIAN COMPANION · ADR-10' : 'OBSIDIAN 单向知识协同 · ADR-10'}
              </span>
              <BookOpen size={18} style={{ color: 'var(--amber)' }} />
            </div>
            <h3 className="mt-2 text-xl font-bold" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'Clipboard-Only Knowledge Synthesis' : '纯剪贴板零写盘知识沉淀'}
            </h3>
            <p className="mt-2.5 text-sm leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
              {lang === 'en'
                ? 'Serendipity OS treats your personal Obsidian vault as the long-term source of truth for human synthesis, while remaining strictly decoupled as a read-safe upstream contributor.'
                : '将个人 Obsidian 知识库视为长期投研认知的主阵地，本系统仅作单向上游证据贡献方，彻底杜绝后端误改个人笔记。'}
            </p>
            <ul className="mt-4 space-y-2 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
              <li>
                •{' '}
                {lang === 'en'
                  ? 'One-click YAML-frontmatter Markdown cards across all 6 zones (Daily Brief, Industry Heatmap, News Citations, Stock Thesis + External Bubbles, Validation & Quant Reports).'
                  : '全站 6 大业务面一键复制规范 YAML Frontmatter Markdown 卡片（含每日日报、产业热力、新闻溯源、个股逻辑与外部气泡、量化报告）。'}
              </li>
              <li>
                •{' '}
                {lang === 'en'
                  ? 'Optional local read-only ECharts chart sidecar (scripts/obsidian_market/live_chart.py) embeds live 1Y / 5Y / All charts inside Obsidian.'
                  : '可选本地只读动态图表伴侣服务（live_chart.py），支持在 Obsidian 内按需嵌入 1Y / 5Y / 全部交互行情曲线。'}
              </li>
              <li>
                •{' '}
                {lang === 'en'
                  ? 'Legacy backend vault patchers permanently retired — zero backend disk writes to personal vaults.'
                  : '旧后端写库器已物理下线，Web 后端永不触碰个人知识库目录。'}
              </li>
            </ul>
          </div>

          <div
            className="font-mono-tech mt-5 rounded-xl border px-3.5 py-2.5 text-[11px]"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)', color: 'var(--fg-muted)' }}
          >
            obsidianCard.ts · quantObsidianCard.ts · writes_performed = False
          </div>
        </SpotlightCard>
      </section>

      {/* 3. FILTERABLE ADR CONSTITUTION */}
      <section className="mt-16">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
              {lang === 'en' ? '03 · ARCHITECTURE DECISION RECORDS' : '03 · 核心架构决议录（ADR 索引）'}
            </div>
            <h2 className="font-editorial mt-1 text-3xl" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'Hard engineering guardrails, not optional guidelines.' : '刻入代码与测试的硬性工程红线。'}
            </h2>
          </div>

          <div
            className="inline-flex flex-wrap items-center gap-1 rounded-full border p-1"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
          >
            {(
              [
                { id: 'all', label: { en: 'All', zh: '全部' } },
                { id: 'data', label: { en: 'Data & PIT', zh: '数据与时间' } },
                { id: 'quant', label: { en: 'Quant Rigor', zh: '量化严谨性' } },
                { id: 'ai', label: { en: 'AI & Security', zh: 'AI 与安全' } },
                { id: 'product', label: { en: 'Product', zh: '产品边界' } },
              ] as const
            ).map((g) => {
              const active = adrFilter === g.id;
              return (
                <button
                  key={g.id}
                  type="button"
                  onClick={() => setAdrFilter(g.id)}
                  className="rounded-full px-3 py-1 text-xs font-semibold transition"
                  style={{
                    background: active ? 'var(--ink-badge)' : 'transparent',
                    color: active ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                  }}
                >
                  {g.label[lang]}
                </button>
              );
            })}
          </div>
        </div>

        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {visibleAdrs.map((adr) => (
            <SpotlightCard key={adr.id} className="p-5">
              <div className="flex items-center justify-between">
                <span
                  className="font-mono-tech rounded px-2 py-0.5 text-[11px] font-bold"
                  style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                >
                  {adr.id}
                </span>
                <Shield size={14} style={{ color: 'var(--fg-muted)' }} />
              </div>
              <h3 className="mt-3 text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                {adr.title[lang]}
              </h3>
              <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                {adr.rule[lang]}
              </p>
            </SpotlightCard>
          ))}
        </div>
      </section>

      {/* 4. DUAL-MODE QUICK START + TERMINAL REPLAY */}
      <section className="mt-16 border-t pt-14" style={{ borderColor: 'var(--border-hairline)' }}>
        <div className="max-w-3xl">
          <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
            {lang === 'en' ? '04 · DUAL-MODE QUICK START' : '04 · 双轨快速启动指南'}
          </div>
          <h2 className="font-editorial mt-1 text-3xl sm:text-4xl" style={{ color: 'var(--fg-primary)' }}>
            {lang === 'en'
              ? 'Verify 343 offline tests right after clone — connect local data when ready.'
              : '克隆后零数据立即可跑 343 项单测，随时按契约接入本地市场库。'}
          </h2>
        </div>

        <div className="mt-8 grid gap-6 lg:grid-cols-12">
          {/* Copyable CLI box */}
          <div className="paper-card flex flex-col justify-between overflow-hidden rounded-2xl lg:col-span-6">
            <div>
              <div
                className="flex items-center justify-between border-b px-5 py-3.5"
                style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}
              >
                <span className="inline-flex items-center gap-2 text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
                  <TerminalIcon size={14} style={{ color: 'var(--accent)' }} />
                  {lang === 'en' ? 'Mode A · Zero-Data Quick Try (PowerShell)' : '模式 A · 无本地历史库快速体验（PowerShell）'}
                </span>
                <button
                  type="button"
                  onClick={copyCommands}
                  className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition hover:opacity-85"
                  style={{ borderColor: 'var(--border-strong)', color: 'var(--fg-primary)', background: 'var(--bg-paper)' }}
                >
                  {copied ? <Check size={12} className="text-emerald-600" /> : <Copy size={12} />}
                  <span>{copied ? (lang === 'en' ? 'Copied' : '已复制') : lang === 'en' ? 'Copy' : '复制'}</span>
                </button>
              </div>
              <pre
                className="font-mono-tech m-0 overflow-x-auto p-5 text-xs leading-6 text-slate-100"
                style={{ background: 'var(--bg-code)' }}
              >
                {ZERO_DATA_COMMANDS}
              </pre>
            </div>
            <div className="border-t px-5 py-3 text-xs" style={{ borderColor: 'var(--border-hairline)', color: 'var(--fg-secondary)' }}>
              {lang === 'en'
                ? 'Requires Python 3.11+ & Node.js 20+ (Windows 10/11 primary). Web Terminal opens at http://127.0.0.1:5173.'
                : '需要 Python 3.11+ 与 Node.js 20+（主力支持 Windows 10/11）。启动后访问 http://127.0.0.1:5173。'}
            </div>
          </div>

          {/* Animated Terminal Replay */}
          <div className="lg:col-span-6">
            <TerminalReplay
              title={lang === 'en' ? 'serendipity-os — preflight & core regression' : 'serendipity-os — 启动自检与离线核心回归'}
              directory="~/Serendipity"
              theme="dark"
              accentColor="#2dd4bf"
              height={340}
              script={[
                { type: 'command', text: 'python -m pytest -m core' },
                {
                  type: 'spinner',
                  text: 'Running 343 offline core tests (0 LLM, 0 external network)...',
                  duration: 1200,
                  done: '[success]✓ 343 passed[/] [muted]in 81.77s — 397 routes & 89 core tables verified[/]',
                },
                { type: 'command', text: '.\\start_v2.ps1' },
                {
                  type: 'output',
                  lines: [
                    '[info][backend][/]  Uvicorn running on [bold]http://127.0.0.1:8703[/] [muted](sealed=0)[/]',
                    '[success][frontend][/] Vite ready at [bold]http://127.0.0.1:5173[/] [muted](406.22 kB bundle)[/]',
                    '[success]✓ Serendipity OS ready — 0 default paid LLM spend[/]',
                  ],
                },
              ]}
            />
          </div>
        </div>

        {/* Mode B Env Var Table */}
        <div className="paper-card mt-8 overflow-hidden rounded-2xl">
          <div
            className="border-b px-5 py-3.5 text-xs font-bold"
            style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)', color: 'var(--fg-primary)' }}
          >
            {lang === 'en'
              ? 'Mode B · Connect Full Local Market Databases & 10-Year PIT Lake (.env)'
              : '模式 B · 对接完整本地市场库与 10 年 PIT 列式湖（.env 配置契约）'}
          </div>
          <div className="divide-y" style={{ borderColor: 'var(--border-hairline)' }}>
            {ENV_VARS_TABLE.map((row) => (
              <div key={row.key} className="grid gap-2 px-5 py-3 sm:grid-cols-12 sm:items-center">
                <code className="font-mono-tech text-xs font-bold sm:col-span-4" style={{ color: 'var(--accent)' }}>
                  {row.key}
                </code>
                <span className="text-xs leading-relaxed sm:col-span-8" style={{ color: 'var(--fg-secondary)' }}>
                  {row.role[lang]}
                </span>
              </div>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
