import React, { useMemo, useState } from 'react';
import { motion } from 'motion/react';
import { Activity, Cpu, GitBranch, Info, Zap } from 'lucide-react';
import {
  SANDBOX_CATALYSTS,
  SANDBOX_EDGES,
  SANDBOX_NODES,
  type Lang,
  type SandboxNode,
} from '@/data/content';

interface InteractiveSandboxSectionProps {
  lang: Lang;
}

const EDGE_ROLE_LABELS: Record<string, Record<Lang, string>> = {
  demand_pull: { zh: '需求拉动 +1', en: 'demand_pull +1' },
  cost_input: { zh: '成本挤压 -1', en: 'cost_input -1' },
  substitute: { zh: '技术替代 -1', en: 'substitute -1' },
  company_exposure: { zh: '公司暴露 +1', en: 'exposure +1' },
};

function RadarChart({ node, lang }: { node: SandboxNode; lang: Lang }) {
  const axes = [
    { key: 'liquidity' as const, label: lang === 'zh' ? '量价流动' : 'Liquidity' },
    { key: 'valuation' as const, label: lang === 'zh' ? '估值水位' : 'Valuation' },
    { key: 'flow' as const, label: lang === 'zh' ? '主力资金' : 'Flow' },
    { key: 'quality' as const, label: lang === 'zh' ? '财务质量' : 'Quality' },
    { key: 'risk' as const, label: lang === 'zh' ? '风险态' : 'Risk' },
  ];
  const cx = 110;
  const cy = 104;
  const maxR = 66;

  const pointAt = (idx: number, ratio: number) => {
    const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / axes.length;
    return {
      x: cx + Math.cos(angle) * maxR * ratio,
      y: cy + Math.sin(angle) * maxR * ratio,
    };
  };

  const dataPoints = axes.map((a, idx) => pointAt(idx, node.radar[a.key] / 100));
  const polygonStr = dataPoints.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');

  return (
    <svg viewBox="0 0 220 212" className="mx-auto h-52 w-52" role="img" aria-label="5D Stock Fact Radar">
      {[0.33, 0.66, 1].map((ring) => {
        const pts = axes
          .map((_, idx) => {
            const p = pointAt(idx, ring);
            return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
          })
          .join(' ');
        return (
          <polygon
            key={ring}
            points={pts}
            fill="none"
            stroke="var(--border-strong)"
            strokeWidth="1"
            strokeDasharray={ring < 1 ? '2 3' : undefined}
          />
        );
      })}
      {axes.map((a, idx) => {
        const end = pointAt(idx, 1);
        const labelPos = pointAt(idx, 1.24);
        return (
          <g key={a.key}>
            <line x1={cx} y1={cy} x2={end.x} y2={end.y} stroke="var(--border-subtle)" strokeWidth="1" />
            <text
              x={labelPos.x}
              y={labelPos.y}
              textAnchor="middle"
              dominantBaseline="middle"
              fontSize="10"
              fontWeight="600"
              fill="var(--fg-secondary)"
            >
              {a.label}
            </text>
          </g>
        );
      })}
      <motion.polygon
        animate={{ points: polygonStr }}
        transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
        fill="rgba(13, 148, 136, 0.22)"
        stroke="var(--accent)"
        strokeWidth="2.2"
      />
      {dataPoints.map((p, idx) => (
        <motion.circle
          key={axes[idx].key}
          animate={{ cx: p.x, cy: p.y }}
          transition={{ duration: 0.35 }}
          r="3.5"
          fill="var(--accent)"
        />
      ))}
    </svg>
  );
}

export function InteractiveSandboxSection({ lang }: InteractiveSandboxSectionProps) {
  const [catalystId, setCatalystId] = useState(SANDBOX_CATALYSTS[0].id);
  const [selectedNodeId, setSelectedNodeId] = useState<string>('co_beta');

  const catalyst = useMemo(
    () => SANDBOX_CATALYSTS.find((c) => c.id === catalystId) ?? SANDBOX_CATALYSTS[0],
    [catalystId],
  );
  const selectedNode = useMemo(
    () => SANDBOX_NODES.find((n) => n.id === selectedNodeId) ?? SANDBOX_NODES[0],
    [selectedNodeId],
  );

  const nodeById = useMemo(
    () => Object.fromEntries(SANDBOX_NODES.map((n) => [n.id, n])) as Record<string, SandboxNode>,
    [],
  );

  const activeEdgeMap = useMemo(() => {
    const m = new Map<string, 'positive' | 'negative'>();
    catalyst.activeEdges.forEach((e) => m.set(`${e.from}->${e.to}`, e.impact));
    return m;
  }, [catalyst]);

  return (
    <section id="sandbox" className="subtle-grid-bg border-y py-16 sm:py-24" style={{ borderColor: 'var(--border-subtle)' }}>
      <div className="mx-auto max-w-7xl px-5 sm:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="max-w-2xl">
            <span className="inline-flex items-center gap-1.5 font-mono text-xs font-bold tracking-widest uppercase" style={{ color: 'var(--accent)' }}>
              <GitBranch size={13} />
              {lang === 'zh' ? 'SIGNATURE DIFFERENTIATOR · INTERACTIVE SANDBOX' : 'SIGNATURE DIFFERENTIATOR · INTERACTIVE SANDBOX'}
            </span>
            <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-4xl">
              {lang === 'zh'
                ? '当「产业链图谱」遇见「PIT 量化因子」'
                : 'When Industry-Chain Graphs Meet PIT Alpha Factors'}
            </h2>
            <p className="mt-3 text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
              {lang === 'zh'
                ? '无需启动后端即可直接体验：切换下方产业催化场景，观察信号如何沿 rev=4 有向边传导，并点击任意节点查看业务纯度与五维客观事实雷达。'
                : 'Try it right here with zero backend: switch industry catalysts to watch signals propagate along rev=4 typed edges, and click any node to inspect purity & its 5D objective fact radar.'}
            </p>
          </div>
          <span
            className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-[11px] font-semibold"
            style={{ background: 'var(--bg-elevated)', borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}
          >
            <Info size={12} style={{ color: 'var(--accent)' }} />
            {lang === 'zh' ? '脱敏交互示例 · 零后端依赖' : 'Sanitized Interactive Sample · Zero Backend'}
          </span>
        </div>

        {/* Catalyst Switcher */}
        <div className="mt-8 grid gap-3 md:grid-cols-3" data-testid="sandbox-catalyst-tabs">
          {SANDBOX_CATALYSTS.map((c) => {
            const isActive = c.id === catalyst.id;
            return (
              <button
                key={c.id}
                type="button"
                onClick={() => {
                  setCatalystId(c.id);
                  if (c.id === 'demand') setSelectedNodeId('co_beta');
                  else if (c.id === 'cost') setSelectedNodeId('co_alpha');
                  else setSelectedNodeId('co_gamma');
                }}
                className="cursor-pointer rounded-2xl border p-4 text-left transition"
                style={{
                  background: isActive ? 'var(--bg-solid)' : 'var(--bg-elevated)',
                  borderColor: isActive ? 'var(--accent)' : 'var(--border-subtle)',
                  boxShadow: isActive ? '0 14px 32px -18px rgba(13, 148, 136, 0.5)' : undefined,
                }}
              >
                <div className="flex items-center gap-2 text-xs font-bold" style={{ color: isActive ? 'var(--accent)' : 'var(--fg-primary)' }}>
                  <Zap size={13} />
                  <span>{c.title[lang]}</span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--fg-muted)' }}>
                  {c.summary[lang]}
                </p>
              </button>
            );
          })}
        </div>

        {/* Main Sandbox Stage: Left Graph Canvas + Right 5D Radar & Quant Formula */}
        <div className="mt-6 grid gap-6 lg:grid-cols-12">
          {/* Left Interactive Propagation Graph */}
          <div className="glass-panel flex flex-col justify-between rounded-2xl p-5 lg:col-span-7">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b" style={{ borderColor: 'var(--border-subtle)' }}>
              <div className="text-xs font-bold">
                {lang === 'zh' ? 'rev=4 有向传导拓扑（点击任意节点检视）' : 'rev=4 Directional Propagation Topology (Click any node)'}
              </div>
              <div className="flex flex-wrap items-center gap-3 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-emerald-500" />
                  {lang === 'zh' ? '正向拉动 (+1)' : 'Positive (+1)'}
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-rose-500" />
                  {lang === 'zh' ? '成本/替代承压 (-1)' : 'Cost/Sub (-1)'}
                </span>
              </div>
            </div>

            <div className="relative my-3 w-full overflow-hidden rounded-xl" style={{ background: 'var(--bg-subtle)' }}>
              <svg viewBox="0 0 640 360" className="h-[320px] w-full sm:h-[360px]" role="img" aria-label="Interactive supply chain graph">
                <defs>
                  <marker id="arrow-pos" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#10b981" />
                  </marker>
                  <marker id="arrow-neg" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#f43f5e" />
                  </marker>
                  <marker id="arrow-dim" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8" opacity="0.55" />
                  </marker>
                </defs>

                {/* Edges */}
                {SANDBOX_EDGES.map((edge) => {
                  const a = nodeById[edge.from];
                  const b = nodeById[edge.to];
                  const x1 = (a.x / 100) * 640;
                  const y1 = (a.y / 100) * 360;
                  const x2 = (b.x / 100) * 640;
                  const y2 = (b.y / 100) * 360;
                  const mx = (x1 + x2) / 2;
                  const my = (y1 + y2) / 2;
                  const impact = activeEdgeMap.get(`${edge.from}->${edge.to}`);
                  const stroke =
                    impact === 'positive' ? '#10b981' : impact === 'negative' ? '#f43f5e' : 'var(--border-strong)';
                  const marker =
                    impact === 'positive' ? 'url(#arrow-pos)' : impact === 'negative' ? 'url(#arrow-neg)' : 'url(#arrow-dim)';

                  return (
                    <g key={`${edge.from}-${edge.to}`}>
                      <line
                        x1={x1}
                        y1={y1}
                        x2={x2}
                        y2={y2}
                        stroke={stroke}
                        strokeWidth={impact ? 2.6 : 1.3}
                        strokeDasharray={impact ? undefined : '4 4'}
                        opacity={impact ? 0.95 : 0.45}
                        markerEnd={marker}
                      />
                      {impact && (
                        <motion.circle
                          r="4.5"
                          fill={stroke}
                          initial={{ cx: x1, cy: y1, opacity: 0.9 }}
                          animate={{ cx: [x1, x2], cy: [y1, y2], opacity: [0.95, 0.95, 0] }}
                          transition={{ duration: 1.7, repeat: Infinity, ease: 'easeInOut' }}
                        />
                      )}
                      {impact && (
                        <g transform={`translate(${mx}, ${my - 10})`}>
                          <rect
                            x="-42"
                            y="-9"
                            width="84"
                            height="18"
                            rx="9"
                            fill="var(--bg-solid)"
                            stroke={stroke}
                            strokeWidth="1"
                          />
                          <text
                            textAnchor="middle"
                            dominantBaseline="middle"
                            fontSize="9.5"
                            fontWeight="700"
                            fill={stroke}
                          >
                            {EDGE_ROLE_LABELS[edge.role][lang]}
                          </text>
                        </g>
                      )}
                    </g>
                  );
                })}

                {/* Nodes */}
                {SANDBOX_NODES.map((node) => {
                  const nx = (node.x / 100) * 640;
                  const ny = (node.y / 100) * 360;
                  const isSelected = node.id === selectedNode.id;
                  const isSource = node.id === catalyst.sourceNodeId;
                  const isCompany = node.kind === 'company';

                  return (
                    <g
                      key={node.id}
                      transform={`translate(${nx}, ${ny})`}
                      onClick={() => setSelectedNodeId(node.id)}
                      className="cursor-pointer"
                      data-testid={`sandbox-node-${node.id}`}
                    >
                      {isSource && (
                        <motion.circle
                          r="28"
                          fill="none"
                          stroke="#14b8a6"
                          strokeWidth="2"
                          animate={{ r: [24, 34], opacity: [0.75, 0] }}
                          transition={{ duration: 1.8, repeat: Infinity }}
                        />
                      )}
                      <rect
                        x="-68"
                        y="-24"
                        width="136"
                        height="48"
                        rx="12"
                        fill="var(--bg-solid)"
                        stroke={isSelected ? 'var(--accent)' : isCompany ? '#6366f1' : '#0284c7'}
                        strokeWidth={isSelected ? 2.5 : 1.4}
                      />
                      <text
                        y="-4"
                        textAnchor="middle"
                        fontSize="11"
                        fontWeight="700"
                        fill="var(--fg-primary)"
                      >
                        {node.label[lang]}
                      </text>
                      <text
                        y="12"
                        textAnchor="middle"
                        fontSize="9.5"
                        fontWeight="600"
                        fill={isCompany ? '#6366f1' : 'var(--accent)'}
                      >
                        {isCompany
                          ? `${lang === 'zh' ? '纯度' : 'Purity'} ${Math.round((node.purity ?? 0) * 100)}% · ${node.score.toFixed(1)}`
                          : `${lang === 'zh' ? '链上评分' : 'Chain Score'} ${node.score.toFixed(1)}`}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            {/* Active Proprietary PIT Factor Strip */}
            <div
              className="rounded-xl border p-3.5"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-bold" style={{ color: 'var(--accent)' }}>
                  <Cpu size={14} />
                  {lang === 'zh' ? '对应独门开箱 PIT 因子' : 'Mapped Proprietary PIT Alpha Factor'}
                </span>
                <code className="rounded-md px-2 py-0.5 font-mono text-[11px]" style={{ background: 'var(--bg-solid)', color: 'var(--fg-primary)' }}>
                  {catalyst.factorId}
                </code>
              </div>
              <div className="mt-1.5 text-xs font-semibold">{catalyst.factorName[lang]}</div>
              <div className="mt-1 font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                {catalyst.factorFormula[lang]}
              </div>
            </div>
          </div>

          {/* Right Node Inspector & 5D Fact Radar */}
          <div className="glass-panel flex flex-col justify-between rounded-2xl p-5 lg:col-span-5" data-testid="sandbox-inspector">
            <div>
              <div className="flex items-start justify-between gap-3 border-b pb-3" style={{ borderColor: 'var(--border-subtle)' }}>
                <div>
                  <span
                    className="inline-block rounded-full px-2 py-0.5 font-mono text-[10px] font-bold"
                    style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                  >
                    {selectedNode.kind === 'company'
                      ? `${selectedNode.ticker} · ${lang === 'zh' ? '公司终点' : 'Company Node'}`
                      : lang === 'zh'
                        ? '产业链标准对象'
                        : 'Canonical Chain Object'}
                  </span>
                  <h3 className="mt-1.5 text-lg font-extrabold">{selectedNode.label[lang]}</h3>
                </div>
                <div className="text-right tabular-nums">
                  <div className="text-2xl font-black" style={{ color: 'var(--accent)' }}>
                    {selectedNode.score.toFixed(1)}
                  </div>
                  <div className="text-[11px] font-bold" style={{ color: 'var(--fg-muted)' }}>
                    {lang === 'zh' ? `客观评级 ${selectedNode.rating}` : `Fact Grade ${selectedNode.rating}`}
                  </div>
                </div>
              </div>

              <p className="mt-3 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                {selectedNode.roleDesc[lang]}
              </p>

              <div className="mt-3">
                <RadarChart node={selectedNode} lang={lang} />
              </div>
            </div>

            <div>
              <div className="grid grid-cols-2 gap-2.5 tabular-nums">
                {[
                  { k: 'PE_TTM', v: selectedNode.metrics.pe },
                  { k: 'ROE', v: selectedNode.metrics.roe },
                  { k: lang === 'zh' ? '5日主力净额' : '5D Main Flow', v: selectedNode.metrics.flow5d },
                  { k: lang === 'zh' ? '20日区间涨跌' : '20D Return', v: selectedNode.metrics.ret20d },
                ].map((m) => (
                  <div
                    key={m.k}
                    className="rounded-xl border px-3 py-2"
                    style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-subtle)' }}
                  >
                    <div className="text-[10px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                      {m.k}
                    </div>
                    <div className="mt-0.5 text-sm font-extrabold">{m.v}</div>
                  </div>
                ))}
              </div>

              <div className="mt-3 flex items-center gap-1.5 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                <Activity size={12} style={{ color: 'var(--accent)' }} />
                <span>
                  {lang === 'zh'
                    ? 'ADR-05 严守：文本传导独立展示，绝不直接加减客观量化总分'
                    : 'ADR-05 invariant: text propagation never modifies objective quant scores'}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
