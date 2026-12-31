import React, { useMemo, useState } from 'react';
import { motion } from 'motion/react';
import { Calculator, GitBranch, Lock, ShieldCheck, Sliders, TrendingUp } from 'lucide-react';
import { SpotlightCard } from '@/components/SpotlightCard';
import type { Lang } from '@/data/siteData';

interface InteractiveLabPageProps {
  lang: Lang;
}

type LabTab = 'graph' | 'regime' | 'glassbox';

/* ============================================================================
 * SANDBOX 1: Industry-Chain Causal Propagation (Objective Score Decoupled)
 * ============================================================================ */
interface ChainCatalyst {
  id: string;
  headline: Record<Lang, string>;
  contextNote: Record<Lang, string>;
  activeEdges: string[];
  impacts: Record<string, { polarity: 1 | -1 | 0; note: Record<Lang, string> }>;
}

const CHAIN_NODES = [
  { id: 'cloud', x: 115, y: 150, kind: 'L0', label: { en: 'Hyperscale AI Capex', zh: '海外云厂商算力开支' } },
  { id: 'opt', x: 345, y: 80, kind: 'L1', label: { en: '800G / 1.6T Optical', zh: '800G / 1.6T 光模块' } },
  { id: 'hbm', x: 345, y: 220, kind: 'L1', label: { en: 'HBM3e Memory Stack', zh: 'HBM 高带宽内存' } },
  { id: 'co_a', x: 595, y: 58, kind: 'Company', purity: 0.88, baseScore: 79.4, label: { en: 'Optical Leader A', zh: '光模块龙头 A' } },
  { id: 'co_b', x: 595, y: 150, kind: 'Company', purity: 0.62, baseScore: 72.1, label: { en: 'Server OEM B', zh: '整机组装厂 B' } },
  { id: 'co_c', x: 595, y: 242, kind: 'Company', purity: 0.91, baseScore: 76.8, label: { en: 'Packaging Equip C', zh: '先进封装设备 C' } },
];

const CHAIN_EDGES = [
  { id: 'e1', from: 'cloud', to: 'opt', polarity: 1 as const, label: { en: 'Demand Pull +', zh: '需求拉动 +' } },
  { id: 'e2', from: 'cloud', to: 'hbm', polarity: 1 as const, label: { en: 'Bottleneck +', zh: '供应瓶颈 +' } },
  { id: 'e3', from: 'opt', to: 'co_a', polarity: 1 as const, label: { en: 'Purity 88%', zh: '业务纯度 88%' } },
  { id: 'e4', from: 'opt', to: 'co_b', polarity: -1 as const, label: { en: 'Cost Squeeze -', zh: '成本挤压 -' } },
  { id: 'e5', from: 'hbm', to: 'co_c', polarity: 1 as const, label: { en: 'Demand Pull +', zh: '需求拉动 +' } },
  { id: 'e6', from: 'hbm', to: 'co_b', polarity: -1 as const, label: { en: 'Cost Squeeze -', zh: '成本挤压 -' } },
];

const CATALYSTS: ChainCatalyst[] = [
  {
    id: 'capex',
    headline: {
      en: 'Top-4 US Cloud Vendors Raise 2026 AI Server & 800G Optical Capex Guidance by +28%',
      zh: '北美四大云厂商上修 2026 年 AI 服务器与 800G 光模块资本开支指引 +28%',
    },
    contextNote: {
      en: 'Post-close causal propagation · Read-only insight alongside objective scores',
      zh: '盘后因果传导推演 · 与客观量化评分物理隔离，仅供研究参考',
    },
    activeEdges: ['e1', 'e3', 'e2', 'e5'],
    impacts: {
      co_a: {
        polarity: 1,
        note: { en: 'Direct positive demand pull via 800G Optical (88% business purity); high order elasticity.', zh: '经 800G 光模块一跳正向需求拉动（业务纯度 88%），订单弹性显著。' },
      },
      co_b: {
        polarity: 0,
        note: { en: 'Volume tailwind offset by upstream optical/HBM component pricing — neutral watch.', zh: '出货放量与上游关键器件涨价部分对冲，呈中性观察。' },
      },
      co_c: {
        polarity: 1,
        note: { en: 'Secondary bottleneck pull via HBM stacking capacity expansion (91% purity).', zh: '经 HBM 封装瓶颈传导至先进封装设备需求拉动（纯度 91%）。' },
      },
    },
  },
  {
    id: 'hbm_shortage',
    headline: {
      en: 'HBM3e CoWoS Packaging Tightens; Spot Module Quotes Jump +18% QoQ',
      zh: 'HBM3e 先进封装产能持续紧缺，模组现货报价环比跳涨 +18%',
    },
    contextNote: {
      en: 'Post-close causal propagation · Read-only insight alongside objective scores',
      zh: '盘后因果传导推演 · 与客观量化评分物理隔离，仅供研究参考',
    },
    activeEdges: ['e2', 'e5', 'e6'],
    impacts: {
      co_a: {
        polarity: 0,
        note: { en: 'Indirectly linked; watch server shipment pacing if HBM delays rack delivery.', zh: '无直接成本冲击，仅需跟踪整机交付节奏是否受 HBM 缺货扰动。' },
      },
      co_b: {
        polarity: -1,
        note: { en: 'Direct cost squeeze on server OEM gross margins unless passed through to buyers.', zh: '命中上游成本挤压路径：若无法向下游顺价，整机毛利率短期承压。' },
      },
      co_c: {
        polarity: 1,
        note: { en: 'Strong bottleneck beneficiary — wafer/packaging equipment CapEx accelerates.', zh: '核心供应瓶颈受益环节（纯度 91%），封测设备扩产订单加速兑现。' },
      },
    },
  },
];

/* ============================================================================
 * SANDBOX 2: Historical Market Regime Slicing & Adaptive Evaluation
 * ============================================================================ */
interface RegimeScenario {
  id: string;
  label: Record<Lang, string>;
  span: string;
  days: number;
  navCurve: number[];
  benchCurve: number[];
  annExcess: number;
  sharpeRf: number;
  benchSharpe: number;
  maxDd: number;
  dsr: number;
  pbo: number;
}

const REGIME_SCENARIOS: RegimeScenario[] = [
  {
    id: 'full_cycle',
    label: { en: 'Full Multi-Year Sample', zh: '全周期多轮牛熊样例' },
    span: 'Full Connected Window',
    days: 2424,
    navCurve: [1.0, 1.08, 0.94, 1.15, 1.42, 1.58, 1.39, 1.48, 1.72, 1.96, 2.18],
    benchCurve: [1.0, 1.06, 0.78, 0.98, 1.24, 1.29, 1.02, 0.95, 1.08, 1.18, 1.22],
    annExcess: 7.23,
    sharpeRf: 0.64,
    benchSharpe: 0.14,
    maxDd: -17.1,
    dsr: 86.4,
    pbo: 18.2,
  },
  {
    id: 'bear2018',
    label: { en: '2018 De-Leveraging Bear', zh: '2018 去杠杆单边熊市' },
    span: '2018-01 → 2018-12',
    days: 243,
    navCurve: [1.0, 0.97, 0.95, 0.91, 0.88, 0.86, 0.84, 0.85, 0.82, 0.84, 0.86],
    benchCurve: [1.0, 0.95, 0.91, 0.86, 0.82, 0.76, 0.74, 0.72, 0.69, 0.68, 0.67],
    annExcess: 18.9,
    sharpeRf: -0.42,
    benchSharpe: -1.35,
    maxDd: -18.2,
    dsr: 79.1,
    pbo: 22.0,
  },
  {
    id: 'unwind2021',
    label: { en: '2021 Core-Asset Unwind', zh: '2021 抱团瓦解与风格切换' },
    span: '2021-02 → 2022-04',
    days: 286,
    navCurve: [1.0, 0.98, 1.04, 1.09, 1.12, 1.16, 1.14, 1.18, 1.11, 1.07, 1.13],
    benchCurve: [1.0, 0.92, 0.94, 0.95, 0.91, 0.9, 0.89, 0.85, 0.79, 0.74, 0.72],
    annExcess: 31.4,
    sharpeRf: 0.71,
    benchSharpe: -0.88,
    maxDd: -11.4,
    dsr: 88.2,
    pbo: 15.5,
  },
  {
    id: 'rev924',
    label: { en: '2024.09 Policy Reversal', zh: '924 政策反转急拉窗' },
    span: '2024-09 → 2025-03',
    days: 124,
    navCurve: [1.0, 1.14, 1.21, 1.18, 1.24, 1.27, 1.22, 1.29, 1.33, 1.36, 1.39],
    benchCurve: [1.0, 1.22, 1.26, 1.2, 1.23, 1.25, 1.19, 1.24, 1.26, 1.28, 1.3],
    annExcess: 9.0,
    sharpeRf: 1.18,
    benchSharpe: 0.95,
    maxDd: -6.8,
    dsr: 82.0,
    pbo: 21.0,
  },
];

export function InteractiveLabPage({ lang }: InteractiveLabPageProps) {
  const [activeLab, setActiveLab] = useState<LabTab>('graph');

  // Sandbox 1 state
  const [catalystId, setCatalystId] = useState<string>(CATALYSTS[0].id);
  const [selectedCoId, setSelectedCoId] = useState<string>('co_a');
  const catalyst = useMemo(() => CATALYSTS.find((c) => c.id === catalystId) ?? CATALYSTS[0], [catalystId]);
  const selectedCo = useMemo(() => CHAIN_NODES.find((n) => n.id === selectedCoId) ?? CHAIN_NODES[3], [selectedCoId]);
  const nodeMap = useMemo(() => Object.fromEntries(CHAIN_NODES.map((n) => [n.id, n])), []);

  // Sandbox 2 state
  const [regimeId, setRegimeId] = useState<string>('full_cycle');
  const [profile, setProfile] = useState<'index_enhancement' | 'absolute_return'>('index_enhancement');
  const [showOos, setShowOos] = useState<boolean>(true);
  const regime = useMemo(() => REGIME_SCENARIOS.find((r) => r.id === regimeId) ?? REGIME_SCENARIOS[0], [regimeId]);

  const verdict = useMemo(() => {
    if (regime.days < 250) {
      return {
        color: '#b45309',
        title: lang === 'en' ? 'Short-Sample Watch Cap (<250 Trading Days)' : '短样本观察封顶（<250 交易日）',
        reason:
          lang === 'en'
            ? `This slice covers ${regime.days} trading days (<250). Strong short-window gains are tagged for regime insight but never promoted to cross-cycle approval.`
            : `当前切片仅 ${regime.days} 个交易日（不足一年）。即便短期表现亮眼，也仅记录为该场景适配特征，绝不拿短窗宣称跨牛熊显著。`,
      };
    }
    if (profile === 'index_enhancement') {
      const pass = regime.annExcess >= 4 && regime.sharpeRf - regime.benchSharpe >= 0.35 && regime.pbo <= 25;
      return {
        color: pass ? '#0d7a72' : '#b45309',
        title: pass
          ? lang === 'en'
            ? 'PASS · Index Enhancement Ruler'
            : '达标 · 指数增强型标尺'
          : lang === 'en'
            ? 'WATCH · Index Enhancement Ruler'
            : '观察 · 指数增强型标尺',
        reason:
          lang === 'en'
            ? `Evaluated on Annual Excess (+${regime.annExcess.toFixed(1)}%) & Relative Sharpe Lift (+${(regime.sharpeRf - regime.benchSharpe).toFixed(2)} vs benchmark) — avoiding false bear-market rejection.`
            : `按年化超额（+${regime.annExcess.toFixed(1)}%）与相对基准夏普增量（+${(regime.sharpeRf - regime.benchSharpe).toFixed(2)}）评测，避免在熊市被绝对收益门槛错杀。`,
      };
    }
    const passAbs = regime.sharpeRf >= 0.6 && regime.maxDd >= -20 && regime.pbo <= 25;
    return {
      color: passAbs ? '#0d7a72' : '#dc2626',
      title: passAbs
        ? lang === 'en'
          ? 'PASS · Absolute Return Ruler'
          : '达标 · 绝对收益型标尺'
        : lang === 'en'
          ? 'CAUTION · Absolute Return Drawdown / Sharpe Unmet'
          : '谨慎 · 绝对收益口径下风险收益比未达标',
      reason:
        lang === 'en'
          ? `Absolute Return requires positive risk-adjusted returns (Sharpe ${regime.sharpeRf.toFixed(2)} vs ≥0.60) and tight drawdown control (${regime.maxDd.toFixed(1)}%).`
          : `绝对收益定位要求严格控制绝对回撤与正夏普（当前夏普 ${regime.sharpeRf.toFixed(2)}，最大回撤 ${regime.maxDd.toFixed(1)}%）。`,
    };
  }, [lang, profile, regime]);

  // Sandbox 3 state
  const [peTtm, setPeTtm] = useState<number>(13.2);
  const [cgb10y, setCgb10y] = useState<number>(1.85);
  const [etfSharesBn, setEtfSharesBn] = useState<number>(12.5);
  const [stockFloatBn, setStockFloatBn] = useState<number>(180);
  const [missingDims, setMissingDims] = useState<{ chip: boolean; liquidity: boolean }>({
    chip: true,
    liquidity: false,
  });

  const erp = useMemo(() => (100 / peTtm) - cgb10y, [peTtm, cgb10y]);
  const etfPenetration = useMemo(() => ((etfSharesBn * 0.085) / stockFloatBn) * 100, [etfSharesBn, stockFloatBn]);

  const missingEval = useMemo(() => {
    const dims = [
      { key: 'momentum', label: lang === 'en' ? 'Trend & Momentum' : '趋势动量', weight: 0.3, score: 82, missing: false },
      { key: 'valuation', label: lang === 'en' ? 'Valuation Percentile' : '估值分位', weight: 0.25, score: 74, missing: false },
      { key: 'liquidity', label: lang === 'en' ? 'Capital & Liquidity' : '资金流动性', weight: 0.2, score: 68, missing: missingDims.liquidity },
      { key: 'chip', label: lang === 'en' ? 'Chip Concentration' : '筹码集中度', weight: 0.25, score: 78, missing: missingDims.chip },
    ];
    const validWeight = dims.reduce((acc, d) => acc + (d.missing ? 0 : d.weight), 0);
    const honestScore = validWeight > 0 ? dims.reduce((acc, d) => acc + (d.missing ? 0 : d.score * d.weight), 0) / validWeight : 0;
    const naiveZeroFill = dims.reduce((acc, d) => acc + (d.missing ? 0 : d.score * d.weight), 0);
    return { dims, validWeight, honestScore, naiveZeroFill };
  }, [lang, missingDims]);

  const curvePoints = (vals: number[]) => {
    const min = Math.min(...regime.navCurve, ...regime.benchCurve) * 0.96;
    const max = Math.max(...regime.navCurve, ...regime.benchCurve) * 1.04;
    const span = Math.max(0.01, max - min);
    return vals
      .map((v, i) => {
        const x = 36 + (i / (vals.length - 1)) * 548;
        const y = 200 - ((v - min) / span) * 170;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');
  };

  return (
    <div className="mx-auto max-w-7xl px-5 py-12 sm:px-8 sm:py-16">
      <div className="flex flex-wrap items-end justify-between gap-6">
        <div className="max-w-3xl">
          <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
            {lang === 'en' ? 'INTERACTIVE RESEARCH SANDBOXES' : '浏览器端实时交互沙盒'}
          </div>
          <h1 className="font-editorial mt-2 text-4xl sm:text-5xl" style={{ color: 'var(--fg-primary)' }}>
            {lang === 'en' ? 'Experience glass-box logic firsthand.' : '亲手验算 Serendipity 的核心投研逻辑。'}
          </h1>
          <p className="mt-3 text-base leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
            {lang === 'en'
              ? 'These three interactive sandboxes demonstrate how Serendipity maps industry catalysts, evaluates strategies across market regimes, and preserves mathematical honesty — running 100% locally in your browser.'
              : '无需部署后端，直接在浏览器中体验三个核心投研机制：产业链因果传导、多市场剧本策略评估、以及玻璃箱透明公式验算。'}
          </p>
        </div>

        {/* 3-Tab Switcher */}
        <div
          className="inline-flex flex-wrap items-center gap-1 rounded-2xl border p-1.5"
          style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
        >
          {(
            [
              { id: 'graph', icon: GitBranch, label: { en: '1. Industry Propagation', zh: '1. 产业链因果传导' } },
              { id: 'regime', icon: TrendingUp, label: { en: '2. Multi-Regime Evaluator', zh: '2. 多剧本策略体检' } },
              { id: 'glassbox', icon: Calculator, label: { en: '3. Glass-Box Formula Lab', zh: '3. 玻璃箱公式验算' } },
            ] as const
          ).map((t) => {
            const Icon = t.icon;
            const active = activeLab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveLab(t.id)}
                className="relative inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold transition"
                style={{ color: active ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)' }}
              >
                {active && (
                  <motion.span
                    layoutId="lab-active-tab"
                    transition={{ type: 'spring', stiffness: 360, damping: 30 }}
                    className="absolute inset-0 rounded-xl"
                    style={{ background: 'var(--ink-badge)' }}
                  />
                )}
                <Icon size={14} className="relative z-10" />
                <span className="relative z-10">{t.label[lang]}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* ===================================================================== */}
      {/* SANDBOX 1: INDUSTRY-CHAIN CAUSAL PROPAGATION                          */}
      {/* ===================================================================== */}
      {activeLab === 'graph' && (
        <div className="mt-10 grid gap-6 lg:grid-cols-12">
          <div className="paper-card min-w-0 rounded-2xl p-5 sm:p-6 lg:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
                  {lang === 'en' ? 'SELECT POST-CLOSE CATALYST' : '切换盘后新闻催化事件'}
                </div>
                <p className="mt-1 text-xs" style={{ color: 'var(--fg-muted)' }}>
                  {catalyst.contextNote[lang]}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                {CATALYSTS.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setCatalystId(c.id)}
                    className="rounded-full border px-3.5 py-1.5 text-xs font-semibold transition"
                    style={{
                      background: catalyst.id === c.id ? 'var(--ink-badge)' : 'var(--bg-subtle)',
                      color: catalyst.id === c.id ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                      borderColor: 'var(--border-strong)',
                    }}
                  >
                    {c.id === 'capex'
                      ? lang === 'en'
                        ? '800G Cloud Capex +28%'
                        : '北美云厂商开支 +28%'
                      : lang === 'en'
                        ? 'HBM3e Bottleneck +18%'
                        : 'HBM3e 封测紧缺涨价'}
                  </button>
                ))}
              </div>
            </div>

            <div
              className="mt-4 rounded-xl border px-4 py-3 text-sm font-semibold"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)', color: 'var(--fg-primary)' }}
            >
              “{catalyst.headline[lang]}”
            </div>

            <div className="mt-5 overflow-hidden rounded-xl border p-2" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-page)' }}>
              <svg viewBox="0 0 720 300" className="block h-auto w-full" role="img" aria-label="Industry Chain Causal Propagation">
                {CHAIN_EDGES.map((edge) => {
                  const s = nodeMap[edge.from];
                  const t = nodeMap[edge.to];
                  const isActive = catalyst.activeEdges.includes(edge.id);
                  const strokeCol = !isActive ? 'rgba(100,116,139,0.22)' : edge.polarity > 0 ? '#0d7a72' : '#dc2626';
                  const midX = (s.x + t.x) / 2;
                  const midY = (s.y + t.y) / 2;
                  return (
                    <g key={edge.id}>
                      <line
                        x1={s.x + 62}
                        y1={s.y}
                        x2={t.x - 66}
                        y2={t.y}
                        stroke={strokeCol}
                        strokeWidth={isActive ? 2.6 : 1.2}
                        strokeDasharray={isActive ? '8 6' : undefined}
                        className={isActive ? 'animate-signal-beam' : undefined}
                      />
                      <rect x={midX - 44} y={midY - 10} width={88} height={20} rx={6} fill="var(--bg-paper)" stroke={strokeCol} strokeWidth={1} />
                      <text x={midX} y={midY + 3.5} textAnchor="middle" fontSize="9.5" fontWeight="700" fill={isActive ? strokeCol : '#64748b'}>
                        {edge.label[lang]}
                      </text>
                    </g>
                  );
                })}

                {CHAIN_NODES.map((node) => {
                  const isCompany = node.kind === 'Company';
                  const isSelected = node.id === selectedCoId;
                  const imp = catalyst.impacts[node.id];
                  const borderCol = isSelected
                    ? '#0d7a72'
                    : imp?.polarity === 1
                      ? '#0d7a72'
                      : imp?.polarity === -1
                        ? '#dc2626'
                        : '#64748b';
                  return (
                    <g key={node.id} onClick={() => isCompany && setSelectedCoId(node.id)} style={{ cursor: isCompany ? 'pointer' : 'default' }}>
                      <rect
                        x={node.x - 66}
                        y={node.y - 24}
                        width={132}
                        height={48}
                        rx={12}
                        fill="var(--bg-paper)"
                        stroke={borderCol}
                        strokeWidth={isSelected ? 2.5 : 1.4}
                      />
                      <text x={node.x} y={node.y - 4} textAnchor="middle" fontSize="10.5" fontWeight="700" fill="var(--fg-primary)">
                        {node.label[lang]}
                      </text>
                      <text x={node.x} y={node.y + 13} textAnchor="middle" fontSize="9.5" fill="var(--fg-muted)">
                        {isCompany
                          ? lang === 'en'
                            ? `Click · Purity ${Math.round((node.purity ?? 0) * 100)}%`
                            : `点击核验 · 纯度 ${Math.round((node.purity ?? 0) * 100)}%`
                          : node.kind}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          </div>

          <SpotlightCard className="flex min-w-0 flex-col justify-between p-6 lg:col-span-4">
            <div>
              <div className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold" style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}>
                <Lock size={12} />
                <span>{lang === 'en' ? 'Facts ≠ Narrative Guard' : '事实与叙事物理隔离'}</span>
              </div>
              <h3 className="mt-3 text-xl font-bold" style={{ color: 'var(--fg-primary)' }}>
                {selectedCo.label[lang]}
              </h3>
              <p className="mt-1 text-xs" style={{ color: 'var(--fg-muted)' }}>
                {lang === 'en' ? 'Click any company node on the right to inspect.' : '点击图谱右侧任意公司节点切换核验。'}
              </p>

              <div className="mt-5 space-y-3">
                <div className="rounded-xl border p-3.5" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}>
                  <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                    {lang === 'en' ? 'Objective Fact Score (Unchanged)' : '客观量化事实分（零变动）'}
                  </div>
                  <div className="mt-1 flex items-baseline gap-2">
                    <span className="font-mono-tech text-2xl font-bold" style={{ color: 'var(--fg-primary)' }}>
                      {selectedCo.baseScore?.toFixed(1)}
                    </span>
                    <span className="font-mono-tech text-xs font-semibold text-emerald-600">
                      {lang === 'en' ? '+0.00 AI mutation' : '+0.00 AI 篡改'}
                    </span>
                  </div>
                </div>

                <div className="rounded-xl border p-3.5" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}>
                  <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                    {lang === 'en' ? 'Business Purity Weight' : '产业链业务纯度权重'}
                  </div>
                  <div className="font-mono-tech mt-1 text-lg font-bold" style={{ color: 'var(--accent)' }}>
                    {Math.round((selectedCo.purity ?? 0) * 100)}%
                  </div>
                </div>

                <div className="rounded-xl border p-3.5" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-paper)' }}>
                  <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                    {lang === 'en' ? 'Causal Mechanism Readout' : '只读因果机制解读'}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                    {catalyst.impacts[selectedCo.id]?.note[lang]}
                  </p>
                </div>
              </div>
            </div>

            <div className="mt-5 rounded-xl border px-3.5 py-2.5 text-xs font-medium" style={{ borderColor: 'var(--border-strong)', color: 'var(--accent)' }}>
              {lang === 'en'
                ? '✓ News analysis stays strictly read-only beside objective scores.'
                : '✓ 新闻传导结论与客观量化分并列呈现，绝不自动加减分数。'}
            </div>
          </SpotlightCard>
        </div>
      )}

      {/* ===================================================================== */}
      {/* SANDBOX 2: MULTI-REGIME STRATEGY EVALUATOR                            */}
      {/* ===================================================================== */}
      {activeLab === 'regime' && (
        <div className="mt-10 grid gap-6 lg:grid-cols-12">
          <div className="paper-card min-w-0 rounded-2xl p-6 lg:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
                  {lang === 'en' ? 'HISTORICAL MARKET REGIME SLICES' : '切换历史市场剧本切片'}
                </div>
                <p className="mt-1 text-xs" style={{ color: 'var(--fg-muted)' }}>
                  {lang === 'en'
                    ? 'Illustrative multi-regime test — actual span scales with your connected local history'
                    : '多剧本切片演示 — 实际可测时间区间随你本地接入的历史数据自动扩展'}
                </p>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setProfile(profile === 'index_enhancement' ? 'absolute_return' : 'index_enhancement')}
                  className="rounded-full border px-3.5 py-1.5 text-xs font-semibold transition"
                  style={{ borderColor: 'var(--border-strong)', background: 'var(--bg-subtle)', color: 'var(--fg-primary)' }}
                >
                  {lang === 'en' ? 'Ruler: ' : '评测标尺：'}
                  <span style={{ color: 'var(--accent)' }}>
                    {profile === 'index_enhancement'
                      ? lang === 'en'
                        ? 'Index Enhancement'
                        : '指数增强型'
                      : lang === 'en'
                        ? 'Absolute Return'
                        : '绝对收益型'}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setShowOos((v) => !v)}
                  className="rounded-full border px-3 py-1.5 text-xs font-semibold transition"
                  style={{
                    borderColor: 'var(--border-strong)',
                    background: showOos ? 'var(--ink-badge)' : 'var(--bg-paper)',
                    color: showOos ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                  }}
                >
                  {showOos ? (lang === 'en' ? 'IS | OOS Split' : '样本内外切分') : lang === 'en' ? 'Full Curve' : '完整曲线'}
                </button>
              </div>
            </div>

            <div className="mt-4 flex flex-wrap gap-2">
              {REGIME_SCENARIOS.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setRegimeId(r.id)}
                  className="rounded-full border px-3.5 py-1.5 text-xs font-semibold transition"
                  style={{
                    background: regime.id === r.id ? 'var(--ink-badge)' : 'var(--bg-paper)',
                    color: regime.id === r.id ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                    borderColor: 'var(--border-strong)',
                  }}
                >
                  {r.label[lang]}
                </button>
              ))}
            </div>

            <div className="mt-5 rounded-xl border p-3" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-page)' }}>
              <svg viewBox="0 0 620 225" className="block h-auto w-full" role="img" aria-label="Strategy vs Benchmark Curve">
                {[40, 90, 140, 190].map((y) => (
                  <line key={y} x1="36" y1={y} x2="584" y2={y} stroke="rgba(100,116,139,0.16)" strokeDasharray="3 4" />
                ))}
                {showOos && (
                  <>
                    <rect x="420" y="20" width="164" height="186" fill="rgba(13,122,114,0.08)" />
                    <line x1="420" y1="20" x2="420" y2="206" stroke="#0d7a72" strokeDasharray="5 4" strokeWidth="1.3" />
                    <text x="502" y="34" textAnchor="middle" fontSize="10" fontWeight="700" fill="#0d7a72">
                      {lang === 'en' ? 'Out-of-Sample (OOS)' : '样本外验证区 (OOS)'}
                    </text>
                  </>
                )}
                <polyline fill="none" stroke="#94a3b8" strokeWidth="2" strokeDasharray="5 4" points={curvePoints(regime.benchCurve)} />
                <polyline fill="none" stroke="#0d7a72" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" points={curvePoints(regime.navCurve)} />
                <text x="42" y="216" fontSize="10" fill="var(--fg-muted)">
                  {regime.span} · {regime.days} {lang === 'en' ? 'trading days' : '交易日'}
                </text>
                <text x="580" y="216" textAnchor="end" fontSize="10" fontWeight="700" fill="#0d7a72">
                  {lang === 'en' ? 'Strategy (Teal) vs Benchmark (Dashed)' : '策略净值（青绿）vs 基准（灰虚线）'}
                </text>
              </svg>
            </div>
          </div>

          <SpotlightCard className="flex min-w-0 flex-col justify-between p-6 lg:col-span-4">
            <div>
              <div className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold text-white" style={{ background: verdict.color }}>
                <ShieldCheck size={13} />
                <span>{verdict.title}</span>
              </div>
              <p className="mt-3 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                {verdict.reason}
              </p>

              <div className="mt-5 grid grid-cols-2 gap-3">
                {[
                  { k: lang === 'en' ? 'Ann. Excess' : '年化超额', v: `+${regime.annExcess.toFixed(1)}%` },
                  { k: lang === 'en' ? 'Sharpe Ratio' : '夏普比率', v: regime.sharpeRf.toFixed(2) },
                  { k: lang === 'en' ? 'Max Drawdown' : '最大回撤', v: `${regime.maxDd.toFixed(1)}%` },
                  { k: lang === 'en' ? 'Overfit Prob.' : '过拟合概率', v: `${regime.pbo.toFixed(1)}%` },
                ].map((m) => (
                  <div key={m.k} className="rounded-xl border p-3" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}>
                    <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                      {m.k}
                    </div>
                    <div className="font-mono-tech mt-1 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
                      {m.v}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-5 rounded-xl border px-3.5 py-2.5 text-xs" style={{ borderColor: 'var(--border-hairline)', color: 'var(--fg-muted)' }}>
              {lang === 'en'
                ? 'Switch between "2018 Bear" & "924 Reversal" to see how regime slicing prevents both false rejections and short-sample hype.'
                : '试着切换「2018 熊市」与「924 急拉窗」，体验如何既不错杀熊市超额策略、又不被短窗暴涨误导。'}
            </div>
          </SpotlightCard>
        </div>
      )}

      {/* ===================================================================== */}
      {/* SANDBOX 3: GLASS-BOX FORMULA LAB                                      */}
      {/* ===================================================================== */}
      {activeLab === 'glassbox' && (
        <div className="mt-10 grid gap-6 lg:grid-cols-3">
          {/* Card 1: Macro ERP */}
          <SpotlightCard className="p-6">
            <div className="flex items-center justify-between">
              <span className="font-mono-tech text-xs font-bold" style={{ color: 'var(--accent)' }}>
                01 · {lang === 'en' ? 'MACRO VALUATION ANCHOR' : '宏观股债定价锚'}
              </span>
              <Sliders size={14} style={{ color: 'var(--fg-muted)' }} />
            </div>
            <h3 className="mt-2 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'Equity Risk Premium (ERP)' : '股债风险溢价透明公式'}
            </h3>
            <p className="font-mono-tech mt-1 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              ERP = (1 / PE_TTM) × 100% − 10Y Bond Yield
            </p>

            <div className="mt-5 space-y-4">
              <div>
                <div className="flex justify-between text-xs font-semibold">
                  <span>{lang === 'en' ? 'Index PE-TTM' : '宽基指数 PE-TTM'}</span>
                  <span className="font-mono-tech">{peTtm.toFixed(1)}x</span>
                </div>
                <input
                  type="range"
                  min={9}
                  max={22}
                  step={0.2}
                  value={peTtm}
                  onChange={(e) => setPeTtm(Number(e.target.value))}
                  className="mt-1.5 w-full accent-[#0d7a72]"
                />
              </div>
              <div>
                <div className="flex justify-between text-xs font-semibold">
                  <span>{lang === 'en' ? '10Y Gov Bond Yield' : '10 年期国债收益率'}</span>
                  <span className="font-mono-tech">{cgb10y.toFixed(2)}%</span>
                </div>
                <input
                  type="range"
                  min={1.2}
                  max={4.0}
                  step={0.05}
                  value={cgb10y}
                  onChange={(e) => setCgb10y(Number(e.target.value))}
                  className="mt-1.5 w-full accent-[#0d7a72]"
                />
              </div>
            </div>

            <div className="mt-6 rounded-xl border p-4 text-center" style={{ borderColor: 'var(--border-strong)', background: 'var(--bg-subtle)' }}>
              <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                {lang === 'en' ? 'Live Equity Risk Premium' : '实时股债风险溢价'}
              </div>
              <div className="font-mono-tech mt-1 text-3xl font-bold" style={{ color: erp >= 5.5 ? '#0d7a72' : '#b45309' }}>
                {erp.toFixed(2)}%
              </div>
              <div className="mt-1 text-xs" style={{ color: 'var(--fg-secondary)' }}>
                {erp >= 5.5
                  ? lang === 'en'
                    ? 'Historically attractive equity risk-reward zone'
                    : '权益资产处于历史高赔率区间'
                  : lang === 'en'
                    ? 'Balanced valuation zone — be selective'
                    : '股债性价比趋于均衡，重结构精选'}
              </div>
            </div>
          </SpotlightCard>

          {/* Card 2: ETF Passive Flow Penetration */}
          <SpotlightCard className="p-6">
            <div className="flex items-center justify-between">
              <span className="font-mono-tech text-xs font-bold" style={{ color: 'var(--accent)' }}>
                02 · {lang === 'en' ? 'PASSIVE FLOW LOOK-THROUGH' : '被动资金穿透'}
              </span>
              <Sliders size={14} style={{ color: 'var(--fg-muted)' }} />
            </div>
            <h3 className="mt-2 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'ETF Creation/Redemption Impact' : 'ETF 申赎篮子个股渗透率'}
            </h3>
            <p className="font-mono-tech mt-1 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              Impact = (ETF Net Flow × Basket Weight) / Free Float
            </p>

            <div className="mt-5 space-y-4">
              <div>
                <div className="flex justify-between text-xs font-semibold">
                  <span>{lang === 'en' ? 'ETF Net Creation (Bn CNY)' : '相关 ETF 净申购额（亿元）'}</span>
                  <span className="font-mono-tech">{etfSharesBn.toFixed(1)}</span>
                </div>
                <input
                  type="range"
                  min={1}
                  max={40}
                  step={0.5}
                  value={etfSharesBn}
                  onChange={(e) => setEtfSharesBn(Number(e.target.value))}
                  className="mt-1.5 w-full accent-[#0d7a72]"
                />
              </div>
              <div>
                <div className="flex justify-between text-xs font-semibold">
                  <span>{lang === 'en' ? 'Stock Free Float (Bn CNY)' : '个股自由流通市值（亿元）'}</span>
                  <span className="font-mono-tech">{stockFloatBn}</span>
                </div>
                <input
                  type="range"
                  min={30}
                  max={500}
                  step={10}
                  value={stockFloatBn}
                  onChange={(e) => setStockFloatBn(Number(e.target.value))}
                  className="mt-1.5 w-full accent-[#0d7a72]"
                />
              </div>
            </div>

            <div className="mt-6 rounded-xl border p-4 text-center" style={{ borderColor: 'var(--border-strong)', background: 'var(--bg-subtle)' }}>
              <div className="text-[11px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                {lang === 'en' ? 'Estimated Passive Float Impact' : '被动资金单日自由流通冲击'}
              </div>
              <div className="font-mono-tech mt-1 text-3xl font-bold" style={{ color: 'var(--accent)' }}>
                {etfPenetration.toFixed(2)}%
              </div>
              <div className="mt-1 text-xs" style={{ color: 'var(--fg-secondary)' }}>
                {lang === 'en'
                  ? 'Traces ETF basket flows directly down to individual stocks'
                  : '把宽基与行业 ETF 资金流精准穿透至单只成分股'}
              </div>
            </div>
          </SpotlightCard>

          {/* Card 3: Honest Missing-Data Renormalization */}
          <SpotlightCard className="p-6">
            <div className="flex items-center justify-between">
              <span className="font-mono-tech text-xs font-bold" style={{ color: 'var(--accent)' }}>
                03 · {lang === 'en' ? 'HONEST MISSING-DATA MATH' : '缺失留空不补零'}
              </span>
              <ShieldCheck size={14} style={{ color: 'var(--accent)' }} />
            </div>
            <h3 className="mt-2 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'Weight Renormalization vs. Zero-Fill' : '有效权重重归一 vs 朴素补零失真'}
            </h3>
            <p className="mt-1 text-xs" style={{ color: 'var(--fg-muted)' }}>
              {lang === 'en' ? 'Toggle missing dimensions to compare honest vs distorted scores.' : '点击切换某维度缺失，对比两种口径的分差：'}
            </p>

            <div className="mt-4 space-y-2">
              {missingEval.dims.map((d) => {
                const toggleable = d.key === 'chip' || d.key === 'liquidity';
                return (
                  <div
                    key={d.key}
                    className="flex items-center justify-between rounded-xl border px-3 py-2 text-xs"
                    style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}
                  >
                    <span className="font-semibold" style={{ color: d.missing ? 'var(--fg-muted)' : 'var(--fg-primary)' }}>
                      {d.label} ({Math.round(d.weight * 100)}%)
                    </span>
                    {toggleable ? (
                      <button
                        type="button"
                        onClick={() =>
                          setMissingDims((prev) => ({
                            ...prev,
                            [d.key]: !prev[d.key as 'chip' | 'liquidity'],
                          }))
                        }
                        className="font-mono-tech rounded-full px-2.5 py-0.5 text-[11px] font-bold"
                        style={{
                          background: d.missing ? 'rgba(220,38,38,0.12)' : 'var(--accent-soft)',
                          color: d.missing ? '#dc2626' : 'var(--accent)',
                        }}
                      >
                        {d.missing ? (lang === 'en' ? 'MISSING' : '缺失留空') : `${d.score} · OK`}
                      </button>
                    ) : (
                      <span className="font-mono-tech font-bold" style={{ color: 'var(--accent)' }}>
                        {d.score}
                      </span>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="mt-5 grid grid-cols-2 gap-3">
              <div className="rounded-xl border p-3 text-center" style={{ borderColor: 'var(--accent)', background: 'var(--accent-soft)' }}>
                <div className="text-[10px] font-bold" style={{ color: 'var(--accent)' }}>
                  {lang === 'en' ? 'Honest Renorm' : '诚实重归一'}
                </div>
                <div className="font-mono-tech mt-1 text-2xl font-bold" style={{ color: 'var(--fg-primary)' }}>
                  {missingEval.honestScore.toFixed(1)}
                </div>
                <div className="font-mono-tech text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                  {lang === 'en' ? `Cov ${Math.round(missingEval.validWeight * 100)}%` : `覆盖率 ${Math.round(missingEval.validWeight * 100)}%`}
                </div>
              </div>
              <div className="rounded-xl border p-3 text-center" style={{ borderColor: 'rgba(220,38,38,0.3)', background: 'rgba(220,38,38,0.06)' }}>
                <div className="text-[10px] font-bold text-rose-600">
                  {lang === 'en' ? 'Naive Zero-Fill' : '朴素补零（失真）'}
                </div>
                <div className="font-mono-tech mt-1 text-2xl font-bold text-rose-600">
                  {missingEval.naiveZeroFill.toFixed(1)}
                </div>
                <div className="font-mono-tech text-[10px] text-rose-500">
                  {lang === 'en' ? 'Artificially penalized' : '人为拉低评分'}
                </div>
              </div>
            </div>
          </SpotlightCard>
        </div>
      )}
    </div>
  );
}
