import React, { useMemo, useState } from 'react';
import { Bot, Check, Copy, Cpu, Database, FileText, ShieldCheck, Terminal } from 'lucide-react';
import TerminalReplay from '@/components/terminal-replay';
import { SpotlightCard } from '@/components/SpotlightCard';
import { ENV_VARS_TABLE, KEY_ADRS, ZERO_DATA_COMMANDS, type Lang, type Theme } from '@/data/siteData';

interface ArchitecturePageProps {
  lang: Lang;
  theme: Theme;
}

export function ArchitecturePage({ lang }: ArchitecturePageProps) {
  const [adrFilter, setAdrFilter] = useState<'all' | 'data' | 'graph' | 'quant' | 'safety'>('all');
  const [copied, setCopied] = useState(false);

  const visibleAdrs = useMemo(() => {
    if (adrFilter === 'all') return KEY_ADRS;
    return KEY_ADRS.filter((a) => a.category === adrFilter);
  }, [adrFilter]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(ZERO_DATA_COMMANDS);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="mx-auto max-w-7xl px-5 py-12 sm:px-8 sm:py-16">
      {/* Header */}
      <div className="max-w-3xl">
        <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
          {lang === 'en' ? 'SYSTEM ARCHITECTURE & DEVELOPER ONBOARDING' : '系统架构、底层 Harness 与本地接入'}
        </div>
        <h1 className="font-editorial mt-2 text-4xl sm:text-5xl" style={{ color: 'var(--fg-primary)' }}>
          {lang === 'en'
            ? 'Pluggable local data sovereignty, engineered for auditability.'
            : '可插拔的五层本地数据主权架构，把每条红线写进代码与契约。'}
        </h1>
        <p className="mt-4 text-base leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
          {lang === 'en'
            ? 'Serendipity OS separates the research engine from market data providers. Launch immediately in zero-data demo mode, or point standardized read-only interfaces at your own local historical datasets (such as QDC Parquet volumes or custom market feeds).'
            : 'Serendipity OS 将投研系统本体与外部数据源彻底解耦：你可以零数据直接启动体验完整工作台，也可以通过标准化只读接口接入自己的本地历史行情与基本面数据（例如本地 QDC Parquet 原卷或任意自定义数据适配器）。'}
        </p>
      </div>

      {/* 5-Layer Pluggable Topology SVG */}
      <div className="paper-card mt-10 overflow-hidden rounded-2xl p-3 sm:p-5">
        <img
          src={lang === 'en' ? './diagrams/architecture-topology-en.svg' : './diagrams/architecture-topology-zh.svg'}
          alt={lang === 'en' ? 'Pluggable 5-Layer Local Data Topology' : '可插拔五层本地数据拓扑'}
          className="block w-full h-auto rounded-xl"
        />
      </div>

      {/* Single-Agent Harness & Obsidian Companion Cards */}
      <div className="mt-8 grid gap-6 lg:grid-cols-12">
        <SpotlightCard className="p-6 lg:col-span-7">
          <div className="flex items-center gap-2">
            <Bot size={16} style={{ color: '#4f46e5' }} />
            <span className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: '#4f46e5' }}>
              {lang === 'en' ? 'SINGLE-AGENT HARNESS STACK' : '单 AGENT 底层 HARNESS 技术栈'}
            </span>
          </div>
          <h2 className="mt-2 text-xl font-bold" style={{ color: 'var(--fg-primary)' }}>
            {lang === 'en' ? 'Why Single-Agent + 3-Tier Air-Gapped Docker?' : '为什么选择单 Agent + 三层无网 Docker 沙箱？'}
          </h2>
          <p className="mt-2 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
            {lang === 'en'
              ? 'Multi-agent role-playing introduces handoff drift and state sync overhead. Serendipity uses a single end-to-end research agent orchestrated with deepagents + LangGraph + SQLite Checkpoints, equipped with 10 specialized read-only/approval tools and three physically isolated Docker containers (Dev/Chat with zero raw data → Synthetic Trial with zero host mounts → Approved One-Shot Private Execution with network_mode=none).'
              : '多 Agent 角色分工极易出现传话失真与状态不同步。Serendipity 采用单个端到端研究 Agent（基于 deepagents + LangGraph + SQLite Checkpoint），配备 10 个专用只读/审批研究工具，并将运行环境物理拆分为三层无网 Docker 容器（开发对话无真实数据 → 合成试跑零宿主机挂载 → 人工批准后一次性断网私有实算）。'}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            {[
              'deepagents + LangGraph',
              'SQLite Checkpoint',
              '10 Custom Research Tools',
              'SHA-256 Plan Freeze',
              'network_mode=none',
              'DPAPI Encrypted Vault',
            ].map((chip) => (
              <span
                key={chip}
                className="font-mono-tech rounded-full border px-2.5 py-1 text-[11px] font-semibold"
                style={{ borderColor: 'var(--border-strong)', background: 'var(--bg-subtle)', color: 'var(--fg-primary)' }}
              >
                {chip}
              </span>
            ))}
          </div>
        </SpotlightCard>

        <SpotlightCard className="p-6 lg:col-span-5">
          <div className="flex items-center gap-2">
            <FileText size={16} style={{ color: 'var(--accent)' }} />
            <span className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
              {lang === 'en' ? 'PERSONAL KNOWLEDGE BOUNDARY' : '个人知识库零侵入协同'}
            </span>
          </div>
          <h2 className="mt-2 text-xl font-bold" style={{ color: 'var(--fg-primary)' }}>
            {lang === 'en' ? 'Clipboard-Only Obsidian Companion' : 'Obsidian 纯剪贴板单向协同'}
          </h2>
          <p className="mt-2 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
            {lang === 'en'
              ? 'Your personal vault stays sacred. Every stock card, daily brief, and thesis snapshot exports clean Markdown strictly to your system clipboard — the web backend never touches or mutates your personal Obsidian folders.'
              : '系统尊重个人笔记主权：所有个股卡片、盘后简报与假设结论均通过前端纯剪贴板一键导出规范 Markdown，Web 后端绝不直写或篡改你的个人 Obsidian 知识库目录。'}
          </p>
          <div className="mt-4 flex items-center gap-2 text-xs font-semibold" style={{ color: 'var(--accent)' }}>
            <Cpu size={14} />
            <span>{lang === 'en' ? 'Zero disk writes · Zero secret exposure' : '纯剪贴板零写盘 · 绝不泄露本地密钥'}</span>
          </div>
        </SpotlightCard>
      </div>

      {/* Filterable Engineering Standards (ADRs) */}
      <section className="mt-16">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
              {lang === 'en' ? 'ARCHITECTURAL DECISION RECORDS (ADR)' : '核心工程决策契约索引（ADR）'}
            </div>
            <h2 className="font-editorial mt-1.5 text-3xl" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'Guardrails enforced by code & automated tests.' : '每一条投研红线，都有自动化单测兜底。'}
            </h2>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {(
              [
                { id: 'all', label: { en: 'All', zh: '全部' } },
                { id: 'data', label: { en: 'Data & PIT', zh: '数据与时点' } },
                { id: 'graph', label: { en: 'Dual-Graph', zh: '双图谱' } },
                { id: 'quant', label: { en: 'Quant Rigor', zh: '量化严谨度' } },
                { id: 'safety', label: { en: 'Safety & Isolation', zh: '安全与隔离' } },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setAdrFilter(f.id)}
                className="rounded-full border px-3 py-1 text-xs font-semibold transition"
                style={{
                  background: adrFilter === f.id ? 'var(--ink-badge)' : 'var(--bg-paper)',
                  color: adrFilter === f.id ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                  borderColor: 'var(--border-strong)',
                }}
              >
                {f.label[lang]}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-6 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {visibleAdrs.map((adr) => (
            <div
              key={adr.code}
              className="paper-card rounded-xl p-4"
            >
              <div className="flex items-center justify-between">
                <span className="font-mono-tech text-xs font-bold" style={{ color: 'var(--accent)' }}>
                  {adr.code}
                </span>
                <ShieldCheck size={13} style={{ color: 'var(--fg-muted)' }} />
              </div>
              <div className="mt-2 text-sm font-bold" style={{ color: 'var(--fg-primary)' }}>
                {adr.title[lang]}
              </div>
              <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                {adr.detail[lang]}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* Quick Start (Mode A & Mode B) */}
      <section className="mt-16 border-t pt-14" style={{ borderColor: 'var(--border-hairline)' }}>
        <div className="max-w-3xl">
          <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
            {lang === 'en' ? 'QUICK START & DATA ONBOARDING' : '快速启动与本地数据对接'}
          </div>
          <h2 className="font-editorial mt-1.5 text-3xl sm:text-4xl" style={{ color: 'var(--fg-primary)' }}>
            {lang === 'en' ? 'Launch in 5 minutes — connect your own data when ready.' : '5 分钟零数据启动体验，随时对接你的本地数据源。'}
          </h2>
        </div>

        <div className="mt-8 grid gap-6 lg:grid-cols-12">
          {/* Mode A CLI */}
          <div className="paper-card flex flex-col justify-between overflow-hidden rounded-2xl lg:col-span-6">
            <div>
              <div
                className="flex items-center justify-between border-b px-5 py-3"
                style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}
              >
                <span className="inline-flex items-center gap-2 text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
                  <Terminal size={14} style={{ color: 'var(--accent)' }} />
                  {lang === 'en' ? 'Mode A · Zero-Data Local Launch' : '模式 A · 零数据本地快速启动'}
                </span>
                <button
                  type="button"
                  onClick={handleCopy}
                  className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold transition"
                  style={{ borderColor: 'var(--border-strong)', background: 'var(--bg-paper)', color: 'var(--fg-primary)' }}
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
                ? 'Requires Python 3.11+ & Node.js 20+. Web Terminal opens at http://127.0.0.1:5173.'
                : '需要 Python 3.11+ 与 Node.js 20+。启动后访问 http://127.0.0.1:5173。'}
            </div>
          </div>

          {/* Animated Terminal Replay */}
          <div className="lg:col-span-6">
            <TerminalReplay
              title={lang === 'en' ? 'serendipity-os — local verification & launch' : 'serendipity-os — 本地校验与启动'}
              directory="~/Serendipity"
              theme="dark"
              accentColor="#2dd4bf"
              height={340}
              script={[
                { type: 'command', text: 'python -m pytest -m core' },
                {
                  type: 'spinner',
                  text: 'Running offline core verification suite...',
                  duration: 1100,
                  done: '[success]✓ Core regression passed[/] [muted]— schema, PIT guards & isolation verified[/]',
                },
                { type: 'command', text: '.\\start_v2.ps1' },
                {
                  type: 'output',
                  lines: [
                    '[info][backend][/]  FastAPI running on [bold]http://127.0.0.1:8703[/]',
                    '[success][frontend][/] Web Workbench ready at [bold]http://127.0.0.1:5173[/]',
                    '[success]✓ Serendipity OS ready — local-first, pluggable data layer[/]',
                  ],
                },
              ]}
            />
          </div>
        </div>

        {/* Mode B Pluggable Data Interface Table (QDC cited only as an optional reference example) */}
        <div className="paper-card mt-8 overflow-hidden rounded-2xl">
          <div
            className="flex flex-wrap items-center justify-between gap-2 border-b px-5 py-3.5 text-xs font-bold"
            style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)', color: 'var(--fg-primary)' }}
          >
            <span className="inline-flex items-center gap-2">
              <Database size={14} style={{ color: 'var(--accent)' }} />
              {lang === 'en'
                ? 'Mode B · Connect Your Own Local Market Data (.env Interfaces — e.g., QDC Parquet or Custom Feed)'
                : '模式 B · 对接你自己的本地市场数据（.env 标准接口契约 · 如 QDC Parquet 或自定义数据源示例）'}
            </span>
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
