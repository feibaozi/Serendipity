import React, { useMemo, useState } from 'react';
import { motion } from 'motion/react';
import { Activity, Calculator, GitBranch, Lock, ShieldCheck, Sliders, TrendingUp } from 'lucide-react';
import { SpotlightCard } from '@/components/SpotlightCard';
import type { Lang } from '@/data/siteData';

interface InteractiveLabPageProps {
  lang: Lang;
}

type LabTab = 'graph' | 'regime' | 'glassbox';

/* ============================================================================
 * SANDBOX 1 DATA: rev=4 Industry-Chain Propagation & ADR-05 Proof
 * ============================================================================ */
interface ChainCatalyst {
  id: string;
  headline: Record<Lang, string>;
  source: string;
  activeEdges: string[];
  impacts: Record<string, { polarity: 1 | -1 | 0; note: Record<Lang, string> }>;
}

const CHAIN_NODES = [
  { id: 'cloud', x: 115, y: 150, kind: 'L0', label: { en: 'Hyperscale AI Capex', zh: '海外云厂商算力开支' } },
  { id: 'opt', x: 345, y: 80, kind: 'L1', label: { en: '800G / 1.6T Optical', zh: '800G / 1.6T 光模块' } },
  { id: 'hbm', x: 345, y: 220, kind: 'L1', label: { en: 'HBM3e Memory Stack', zh: 'HBM 高带宽内存' } },
  { id: 'co_a', x: 595, y: 58, kind: 'A-Share', purity: 0.88, baseScore: 79.4, label: { en: 'Optical Leader A', zh: '光模块龙头 A' } },
  { id: 'co_b', x: 595, y: 150, kind: 'A-Share', purity: 0.62, baseScore: 72.1, label: { en: 'Server OEM B', zh: '整机组装厂 B' } },
  { id: 'co_c', x: 595, y: 242, kind: 'A-Share', purity: 0.91, baseScore: 76.8, label: { en: 'Packaging Equip C', zh: '先进封装设备 C' } },
];

const CHAIN_EDGES = [
  { id: 'e1', from: 'cloud', to: 'opt', role: 'demand_pull', polarity: 1 as const, label: { en: 'demand_pull +1', zh: '需求拉动 +1' } },
  { id: 'e2', from: 'cloud', to: 'hbm', role: 'bottleneck', polarity: 1 as const, label: { en: 'bottleneck +1', zh: '供应瓶颈 +1' } },
  { id: 'e3', from: 'opt', to: 'co_a', role: 'company_exposure', polarity: 1 as const, label: { en: 'purity 88%', zh: '纯度 88%' } },
  { id: 'e4', from: 'opt', to: 'co_b', role: 'cost_input', polarity: -1 as const, label: { en: 'cost_input -1', zh: '成本挤压 -1' } },
  { id: 'e5', from: 'hbm', to: 'co_c', role: 'demand_pull', polarity: 1 as const, label: { en: 'demand_pull +1', zh: '需求拉动 +1' } },
  { id: 'e6', from: 'hbm', to: 'co_b', role: 'cost_input', polarity: -1 as const, label: { en: 'cost_input -1', zh: '成本挤压 -1' } },
];

const CATALYSTS: ChainCatalyst[] = [
  {
    id: 'capex',
    headline: {
      en: 'Top-4 US Cloud Vendors Raise 2026 AI Server & 800G Optical Capex Guidance by +28%',
      zh: '北美四大云厂商上修 2026 年 AI 服务器与 800G 光模块资本开支指引 +28%',
    },
    source: 'EOD Frozen Navigation · rev=4 · intraday_usable=False',
    activeEdges: ['e1', 'e3', 'e2', 'e5'],
    impacts: {
      co_a: {
        polarity: 1,
        note: { en: 'Direct +1 demand pull via 800G Optical (88% purity); high order elasticity.', zh: '经 800G 光模块一跳正向需求拉动（业务纯度 88%），订单弹性显著。' },
      },
      co_b: {
        polarity: 0,
        note: { en: 'Volume tailwind offset by upstream optical/HBM component pricing.', zh: '出货放量与上游关键器件涨价部分对冲，呈中性观察。' },
      },
      co_c: {
        polarity: 1,
        note: { en: 'Secondary +1 bottleneck pull via HBM stacking capacity expansion (91% purity).', zh: '经 HBM 封装瓶颈传导至先进封装设备需求拉动（纯度 91%）。' },
      },
    },
  },
  {
    id: 'hbm_shortage',
    headline: {
      en: 'HBM3e CoWoS Packaging Tightens; Spot Module Quotes Jump +18% QoQ',
      zh: 'HBM3e 先进封装产能持续紧缺，模组现货报价环比跳涨 +18%',
    },
    source: 'EOD Frozen Navigation · rev=4 · intraday_usable=False',
    activeEdges: ['e2', 'e5', 'e6'],
    impacts: {
      co_a: {
        polarity: 0,
        note: { en: 'Indirectly linked; watch server shipment pacing if HBM delays rack delivery.', zh: '无直接成本冲击，仅需跟踪整机交付节奏是否受 HBM 缺货扰动。' },
      },
      co_b: {
        polarity: -1,
        note: { en: 'Direct -1 cost_input squeeze on server OEM gross margins unless passed through.', zh: '命中 cost_input/-1 成本挤压边：若无法顺价，整机毛利率短期承压。' },
      },
      co_c: {
        polarity: 1,
        note: { en: 'Strong +1 bottleneck beneficiary — wafer/packaging equipment CapEx accelerates.', zh: '核心供应瓶颈受益环节（纯度 91%），封测设备扩产订单加速兑现。' },
      },
    },
  },
];

/* ============================================================================
 * SANDBOX 2 DATA: 10-Year A-Share Regime Archive & Adaptive Verdict v2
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
  oosDecay: number;
}

const REGIME_SCENARIOS: RegimeScenario[] = [
  {
    id: 'full10y',
    label: { en: 'Full 10Y (2017–2026)', zh: '全周期 10 年 (2017–2026)' },
    span: '2017-01 → 2026-12',
    days: 2424,
    navCurve: [1.0, 1.08, 0.94, 1.15, 1.42, 1.58, 1.39, 1.48, 1.72, 1.96, 2.18],
    benchCurve: [1.0, 1.06, 0.78, 0.98, 1.24, 1.29, 1.02, 0.95, 1.08, 1.18, 1.22],
    annExcess: 7.23,
    sharpeRf: 0.64,
    benchSharpe: 0.14,
    maxDd: -17.1,
    dsr: 86.4,
    pbo: 18.2,
    oosDecay: 0.84,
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
    oosDecay: 0.78,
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
    oosDecay: 0.89,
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
    oosDecay: 0.91,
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
  const [regimeId, setRegimeId] = useState<string>('full10y');
  const [profile, setProfile] = useState<'index_enhancement' | 'absolute_return'>('index_enhancement');
  const [showOos, setShowOos] = useState<boolean>(true);
  const regime = useMemo(() => REGIME_SCENARIOS.find((r) => r.id === regimeId) ?? REGIME_SCENARIOS[0], [regimeId]);

  const verdict = useMemo(() => {
    if (regime.days < 250) {
      return {
        level: 'watch',
        color: '#b45309',
        title: lang === 'en' ? 'ADR-19 Short-Sample Cap (<250d · Watch)' : 'ADR-19 短样本黄牌封顶（<250 交易日 · 观察）',
        reason:
          lang === 'en'
            ? `Sample has ${regime.days} trading days (<250). Even strong returns cannot be promoted to cross-cycle PASS.`
            : `当前切片仅 ${regime.days} 个交易日（<250），即便收益亮眼也严格封顶观察，严禁拿短窗宣称跨牛熊显著。`,
      };
    }
    if (profile === 'index_enhancement') {
      const pass = regime.annExcess >= 4 && regime.sharpeRf - regime.benchSharpe >= 0.35 && regime.pbo <= 25;
      return {
        level: pass ? 'pass' : 'watch',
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
            ? `Evaluated on Excess (+${regime.annExcess.toFixed(1)}%) & Relative Sharpe Lift (+${(regime.sharpeRf - regime.benchSharpe).toFixed(2)} vs benchmark) — avoiding false bear-market rejection.`
            : `按年化超额（+${regime.annExcess.toFixed(1)}%）与相对基准夏普增量（+${(regime.sharpeRf - regime.benchSharpe).toFixed(2)}）评测，避免熊市被绝对夏普错杀。`,
      };
    }
    const passAbs = regime.sharpeRf >= 0.6 && regime.maxDd >= -20 && regime.pbo <= 25;
    return {
      level: passAbs ? 'pass' : 'fail',
      color: passAbs ? '#0d7a72' : '#dc2626',
      title: passAbs
        ? lang === 'en'
          ? 'PASS · Absolute Return Ruler'
          : '达标 · 绝对收益型标尺'
        : lang === 'en'
          ? 'WATCH / BLOCK · Bear Absolute Sharpe Negative'
          : '谨慎/拦截 · 绝对收益口径下夏普未达标',
      reason:
        lang === 'en'
          ? `Absolute Return ruler requires standalone Sharpe (rf=2%) ≥ 0.60 and MaxDD ≥ -20%; current Sharpe is ${regime.sharpeRf.toFixed(2)}.`
          : `绝对收益标尺要求独立扣无风险利率夏普 ≥ 0.60 且最大回撤 ≥ -20%（当前夏普 ${regime.sharpeRf.toFixed(2)}）。`,
    };
  }, [regime, profile, lang]);

  // Sandbox 3 state (Glass-Box Calculator)
  const [peTtm, setPeTtm] = useState<number>(12.8);
  const [yield10y, setYield10y] = useState<number>(1.85);
  const [netSharesM, setNetSharesM] = useState<number>(90);
  const [cuSizeM, setCuSizeM] = useState<number>(0.9);
  const [stockQtyPerCu, setStockQtyPerCu] = useState<number>(200);
  const [stockClose, setStockClose] = useState<number>(1500);
  const [dims, setDims] = useState([
    { key: 'liq', label: { en: 'Liquidity (0.30)', zh: '量价流动 (0.30)' }, w: 0.3, score: 82, missing: false },
    { key: 'val', label: { en: 'Valuation (0.25)', zh: '估值水位 (0.25)' }, w: 0.25, score: 68, missing: false },
    { key: 'flow', label: { en: 'Mainflow (0.20)', zh: '主力资金 (0.20)' }, w: 0.2, score: 74, missing: false },
    { key: 'fin', label: { en: 'Financials (0.25)', zh: '财务质量 (0.25)' }, w: 0.25, score: 60, missing: true },
  ]);

  const erpPct = useMemo(() => (100 / Math.max(peTtm, 1)) - yield10y, [peTtm, yield10y]);
  const deltaCu = useMemo(() => netSharesM / Math.max(cuSizeM, 0.1), [netSharesM, cuSizeM]);
  const passiveFlowM = useMemo(() => (deltaCu * stockQtyPerCu * stockClose) / 1_000_000, [deltaCu, stockQtyPerCu, stockClose]);
  const adr02Result = useMemo(() => {
    const active = dims.filter((d) => !d.missing);
    const wEff = active.reduce((acc, d) => acc + d.w, 0);
    if (wEff <= 0) return { score: null as number | null, wEff: 0, naiveZeroFill: 0 };
    const score = active.reduce((acc, d) => acc + (d.w / wEff) * d.score, 0);
    const naiveZeroFill = active.reduce((acc, d) => acc + d.w * d.score, 0);
    return { score, wEff, naiveZeroFill };
  }, [dims]);

  // SVG chart polyline helper for Sandbox 2
  const chartSvg = useMemo(() => {
    const W = 620;
    const H = 220;
    const padX = 36;
    const padY = 22;
    const allVals = [...regime.navCurve, ...regime.benchCurve];
    const minV = Math.min(...allVals) * 0.96;
    const maxV = Math.max(...allVals) * 1.03;
    const toPts = (arr: number[]) =>
      arr
        .map((v, i) => {
          const x = padX + (i / (arr.length - 1)) * (W - padX * 2);
          const y = H - padY - ((v - minV) / Math.max(maxV - minV, 0.01)) * (H - padY * 2);
          return `${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(' ');
    const oosX = padX + 0.72 * (W - padX * 2);
    return { W, H, padX, padY, minV, maxV, navPts: toPts(regime.navCurve), benchPts: toPts(regime.benchCurve), oosX };
  }, [regime]);

  return (
    <div className="mx-auto max-w-7xl px-5 py-12 sm:px-8">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-6 border-b pb-8" style={{ borderColor: 'var(--border-hairline)' }}>
        <div className="max-w-3xl">
          <div className="font-mono-tech text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--accent)' }}>
            {lang === 'en' ? 'INTERACTIVE LAB · ZERO-BACKEND SANDBOXES' : '交互实验室 · 三大零后端可把玩沙箱'}
          </div>
          <h1 className="font-editorial mt-2 text-4xl sm:text-5xl" style={{ color: 'var(--fg-primary)' }}>
            {lang === 'en'
              ? 'Feel the engineering rigor before cloning a single line.'
              : '无需部署，亲手把玩系统的三项核心底层引擎。'}
          </h1>
          <p className="mt-3 text-sm leading-relaxed sm:text-base" style={{ color: 'var(--fg-secondary)' }}>
            {lang === 'en'
              ? 'Every simulator below executes deterministic browser-side math mirroring Serendipity OS production contracts (ADR-02, ADR-05, ADR-19, ADR-22).'
              : '以下三个沙箱在浏览器端实时运行与 Serendipity OS 生产契约一致的确定性算法（ADR-02 / 05 / 19 / 22），零外部接口、零模型费用。'}
          </p>
        </div>

        {/* 3-Tab Switcher */}
        <div
          className="inline-flex flex-wrap items-center gap-1 rounded-2xl border p-1.5"
          style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
        >
          {(
            [
              { id: 'graph', icon: GitBranch, label: { en: '1. rev=4 Graph × ADR-05', zh: '1. rev=4 图谱传导' } },
              { id: 'regime', icon: TrendingUp, label: { en: '2. 10Y Regime × Verdict', zh: '2. 10 年剧本与体检' } },
              { id: 'glassbox', icon: Calculator, label: { en: '3. ADR-22 Glass-Box Math', zh: '3. ADR-22 玻璃箱验算' } },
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
      {/* SANDBOX 1: rev=4 Graph Propagation × ADR-05 Proof                     */}
      {/* ===================================================================== */}
      {activeLab === 'graph' && (
        <div className="mt-10 grid gap-6 lg:grid-cols-12">
          <div className="paper-card min-w-0 rounded-2xl p-5 sm:p-6 lg:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
                  {lang === 'en' ? 'SELECT POST-CLOSE NEWS CATALYST' : '切换盘后新闻催化事件'}
                </div>
                <p className="mt-1 text-xs" style={{ color: 'var(--fg-muted)' }}>
                  {catalyst.source}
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

            {/* Interactive SVG Directed Graph */}
            <div className="mt-5 overflow-hidden rounded-xl border p-2" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-page)' }}>
              <svg viewBox="0 0 720 300" className="block h-auto w-full" role="img" aria-label="rev=4 Graph Propagation">
                {CHAIN_EDGES.map((edge) => {
                  const s = nodeMap[edge.from];
                  const t = nodeMap[edge.to];
                  const isActive = catalyst.activeEdges.includes(edge.id);
                  const strokeCol = !isActive
                    ? 'rgba(100,116,139,0.22)'
                    : edge.polarity > 0
                      ? '#0d7a72'
                      : '#dc2626';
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
                      <rect
                        x={midX - 42}
                        y={midY - 10}
                        width={84}
                        height={20}
                        rx={6}
                        fill="var(--bg-paper)"
                        stroke={strokeCol}
                        strokeWidth={1}
                      />
                      <text
                        x={midX}
                        y={midY + 3.5}
                        textAnchor="middle"
                        fontSize="9.5"
                        fontWeight="700"
                        fill={isActive ? strokeCol : '#64748b'}
                      >
                        {edge.label[lang]}
                      </text>
                    </g>
                  );
                })}

                {CHAIN_NODES.map((node) => {
                  const isCompany = node.kind === 'A-Share';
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
                    <g
                      key={node.id}
                      onClick={() => isCompany && setSelectedCoId(node.id)}
                      style={{ cursor: isCompany ? 'pointer' : 'default' }}
                    >
                      <rect
                        x={node.x - 66}
                        y={node.y - 24}
                        width={132}
                        height={48}
                        rx={10}
                        fill="var(--bg-paper)"
                        stroke={borderCol}
                        strokeWidth={isSelected ? 2.6 : 1.4}
                      />
                      <text
                        x={node.x}
                        y={node.y - 5}
                        textAnchor="middle"
                        fontSize="9.5"
                        fontWeight="700"
                        fill={borderCol}
                      >
                        {node.kind}
                        {'purity' in node && node.purity ? ` · ${Math.round(node.purity * 100)}%` : ''}
                      </text>
                      <text
                        x={node.x}
                        y={node.y + 12}
                        textAnchor="middle"
                        fontSize="11"
                        fontWeight="700"
                        fill="var(--fg-primary)"
                      >
                        {node.label[lang]}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
            <p className="mt-2.5 text-xs" style={{ color: 'var(--fg-muted)' }}>
              {lang === 'en'
                ? 'Click any right-hand A-Share node to inspect its propagation note and verify ADR-05 score isolation.'
                : '点击右侧任意 A 股终点节点，查看该股传导依据并验证 ADR-05 客观评分零污染锁。'}
            </p>
          </div>

          {/* Right Inspector Panel */}
          <SpotlightCard className="flex flex-col justify-between p-6 lg:col-span-4" hoverLift={false}>
            <div>
              <div className="flex items-center justify-between">
                <span className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
                  {lang === 'en' ? 'NODE INSPECTOR' : '终点个股检视'}
                </span>
                <span
                  className="font-mono-tech inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold"
                  style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                >
                  <Lock size={10} /> ADR-05 LOCKED
                </span>
              </div>

              <h3 className="mt-3 text-xl font-bold" style={{ color: 'var(--fg-primary)' }}>
                {selectedCo.label[lang]}
              </h3>

              <div className="mt-4 grid grid-cols-2 gap-3">
                <div className="rounded-xl border p-3" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}>
                  <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    {lang === 'en' ? 'Objective Fact Score' : '客观五维事实分'}
                  </div>
                  <div className="font-mono-tech mt-1 text-2xl font-extrabold" style={{ color: 'var(--fg-primary)' }}>
                    {'baseScore' in selectedCo ? selectedCo.baseScore : 75.0}
                  </div>
                  <div className="font-mono-tech text-[10px] font-semibold text-emerald-600">
                    {lang === 'en' ? '+0.00 LLM mutation' : '文本加减分 +0.00'}
                  </div>
                </div>
                <div className="rounded-xl border p-3" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}>
                  <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    {lang === 'en' ? 'Revenue Purity' : 'M2 业务纯度'}
                  </div>
                  <div className="font-mono-tech mt-1 text-2xl font-extrabold" style={{ color: 'var(--accent)' }}>
                    {'purity' in selectedCo && selectedCo.purity ? `${Math.round(selectedCo.purity * 100)}%` : '—'}
                  </div>
                  <div className="font-mono-tech text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                    stock_weights
                  </div>
                </div>
              </div>

              <div className="mt-4 rounded-xl border p-4" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-page)' }}>
                <div className="font-mono-tech text-[11px] font-bold" style={{ color: 'var(--fg-muted)' }}>
                  {lang === 'en' ? 'FROZEN PROPAGATION READOUT (SEPARATE CHANNEL)' : '冻结传导解读（独立并列通道）'}
                </div>
                <p className="mt-2 text-xs leading-relaxed sm:text-sm" style={{ color: 'var(--fg-secondary)' }}>
                  {catalyst.impacts[selectedCo.id]?.note[lang]}
                </p>
              </div>
            </div>

            <div
              className="mt-5 flex items-center gap-2 rounded-xl border px-3.5 py-2.5 text-xs font-medium"
              style={{ borderColor: 'var(--border-hairline)', background: 'var(--accent-soft)', color: 'var(--accent)' }}
            >
              <ShieldCheck size={15} className="shrink-0" />
              <span>
                {lang === 'en'
                  ? 'formal_score_impact = False · Narrative never corrupts quantitative rankings.'
                  : 'formal_score_impact = False · 新闻解读永不暗箱改写客观量化总分。'}
              </span>
            </div>
          </SpotlightCard>
        </div>
      )}

      {/* ===================================================================== */}
      {/* SANDBOX 2: 10-Year A-Share Regime Archive × Adaptive Verdict v2       */}
      {/* ===================================================================== */}
      {activeLab === 'regime' && (
        <div className="mt-10 grid gap-6 lg:grid-cols-12">
          <div className="paper-card rounded-2xl p-6 lg:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
                  {lang === 'en' ? 'A-SHARE 10-YEAR REGIME ARCHIVE' : 'A 股 10 年历史剧本档案馆切片'}
                </div>
                <div className="font-mono-tech mt-0.5 text-xs" style={{ color: 'var(--fg-muted)' }}>
                  {regime.span} · {regime.days} {lang === 'en' ? 'trading days' : '个交易日'}
                </div>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {REGIME_SCENARIOS.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => setRegimeId(r.id)}
                    className="rounded-full border px-3 py-1 text-xs font-semibold transition"
                    style={{
                      background: regime.id === r.id ? 'var(--ink-badge)' : 'var(--bg-subtle)',
                      color: regime.id === r.id ? 'var(--ink-badge-fg)' : 'var(--fg-secondary)',
                      borderColor: 'var(--border-strong)',
                    }}
                  >
                    {r.label[lang]}
                  </button>
                ))}
              </div>
            </div>

            {/* Strategy Profile Ruler & IS/OOS Toggle */}
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-2.5" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-bold" style={{ color: 'var(--fg-primary)' }}>
                  {lang === 'en' ? 'Strategy Ruler:' : '策略定位标尺：'}
                </span>
                {(
                  [
                    { id: 'index_enhancement', label: { en: 'Index Enhancement', zh: '指数增强型' } },
                    { id: 'absolute_return', label: { en: 'Absolute Return', zh: '绝对收益型' } },
                  ] as const
                ).map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setProfile(p.id)}
                    className="rounded-lg px-2.5 py-1 text-xs font-semibold transition"
                    style={{
                      background: profile === p.id ? 'var(--accent)' : 'var(--bg-paper)',
                      color: profile === p.id ? '#ffffff' : 'var(--fg-secondary)',
                    }}
                  >
                    {p.label[lang]}
                  </button>
                ))}
              </div>

              <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-semibold" style={{ color: 'var(--fg-secondary)' }}>
                <input
                  type="checkbox"
                  checked={showOos}
                  onChange={(e) => setShowOos(e.target.checked)}
                  className="accent-teal-700"
                />
                <span>{lang === 'en' ? 'Show IS | OOS Split' : '显示 IS | OOS 切割线'}</span>
              </label>
            </div>

            {/* Pure SVG Equity vs Benchmark Chart */}
            <div className="mt-5 rounded-xl border p-3" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-page)' }}>
              <svg viewBox={`0 0 ${chartSvg.W} ${chartSvg.H}`} className="w-full" role="img" aria-label="Regime NAV Curve">
                {[0.25, 0.5, 0.75].map((ratio) => {
                  const y = chartSvg.padY + ratio * (chartSvg.H - chartSvg.padY * 2);
                  return (
                    <line
                      key={ratio}
                      x1={chartSvg.padX}
                      y1={y}
                      x2={chartSvg.W - chartSvg.padX}
                      y2={y}
                      stroke="var(--border-hairline)"
                      strokeDasharray="3 4"
                    />
                  );
                })}

                {showOos && (
                  <g>
                    <line
                      x1={chartSvg.oosX}
                      y1={chartSvg.padY}
                      x2={chartSvg.oosX}
                      y2={chartSvg.H - chartSvg.padY}
                      stroke="#b45309"
                      strokeWidth="1.6"
                      strokeDasharray="5 4"
                    />
                    <text x={chartSvg.oosX + 6} y={chartSvg.padY + 12} fontSize="10" fontWeight="700" fill="#b45309">
                      IS | OOS
                    </text>
                  </g>
                )}

                <polyline
                  fill="none"
                  stroke="#94a3b8"
                  strokeWidth="2"
                  strokeDasharray="5 4"
                  points={chartSvg.benchPts}
                />
                <motion.polyline
                  key={`${regime.id}-nav`}
                  initial={{ pathLength: 0.2, opacity: 0.4 }}
                  animate={{ pathLength: 1, opacity: 1 }}
                  transition={{ duration: 0.55 }}
                  fill="none"
                  stroke="#0d7a72"
                  strokeWidth="3"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  points={chartSvg.navPts}
                />
              </svg>

              <div className="mt-2 flex items-center justify-center gap-6 text-xs font-semibold">
                <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--accent)' }}>
                  <span className="h-0.5 w-4 bg-teal-700" />
                  {lang === 'en' ? 'Strategy NAV (After Friction)' : '策略净值（含真实摩擦）'}
                </span>
                <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--fg-muted)' }}>
                  <span className="h-0.5 w-4 border-t-2 border-dashed border-slate-400" />
                  {lang === 'en' ? 'CSI 500 Benchmark' : '中证 500 基准'}
                </span>
              </div>
            </div>
          </div>

          {/* Right Verdict & Rigor KPIs */}
          <SpotlightCard className="flex flex-col justify-between p-6 lg:col-span-4" hoverLift={false}>
            <div>
              <div className="font-mono-tech text-xs font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
                ADAPTIVE VERDICT v2 · 0 LLM
              </div>

              <div
                className="mt-3 rounded-xl border-l-4 p-4"
                style={{
                  borderColor: verdict.color,
                  background: `${verdict.color}12`,
                }}
              >
                <div className="text-sm font-extrabold" style={{ color: verdict.color }}>
                  {verdict.title}
                </div>
                <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {verdict.reason}
                </p>
              </div>

              <div className="mt-5 grid grid-cols-2 gap-3">
                {[
                  { label: lang === 'en' ? 'Ann. Excess' : '年化超额', val: `+${regime.annExcess.toFixed(1)}%` },
                  { label: lang === 'en' ? 'Sharpe (rf=2%)' : '扣无风险夏普', val: regime.sharpeRf.toFixed(2) },
                  { label: lang === 'en' ? 'Max Drawdown' : '最大回撤', val: `${regime.maxDd.toFixed(1)}%` },
                  { label: lang === 'en' ? 'OOS Decay Ratio' : 'OOS 夏普保留', val: `${Math.round(regime.oosDecay * 100)}%` },
                  { label: lang === 'en' ? 'Immutable DSR' : '不可删 DSR', val: `${regime.dsr.toFixed(1)}%` },
                  { label: lang === 'en' ? 'CPCV PBO' : '过拟合概率 PBO', val: `${regime.pbo.toFixed(1)}%` },
                ].map((k) => (
                  <div
                    key={k.label}
                    className="rounded-xl border p-3"
                    style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-subtle)' }}
                  >
                    <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                      {k.label}
                    </div>
                    <div className="font-mono-tech mt-0.5 text-lg font-extrabold" style={{ color: 'var(--fg-primary)' }}>
                      {k.val}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="font-mono-tech mt-5 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              {lang === 'en'
                ? 'Try switching 2018 Bear between Index Enhancement vs Absolute Return.'
                : '试试在「2018 去杠杆熊市」下切换「指数增强」与「绝对收益」标尺，感受防错杀设计。'}
            </div>
          </SpotlightCard>
        </div>
      )}

      {/* ===================================================================== */}
      {/* SANDBOX 3: ADR-22 Glass-Box Live Formula Calculator                   */}
      {/* ===================================================================== */}
      {activeLab === 'glassbox' && (
        <div className="mt-10 grid gap-6 lg:grid-cols-3">
          {/* Card 1: Macro Equity-Bond ERP */}
          <SpotlightCard className="p-6" hoverLift={false}>
            <div className="flex items-center justify-between">
              <span className="font-mono-tech text-xs font-bold" style={{ color: 'var(--accent)' }}>
                E1 · MACRO ERP ANCHOR
              </span>
              <Sliders size={15} style={{ color: 'var(--accent)' }} />
            </div>
            <h3 className="mt-2 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'CSI 300 Equity-Bond ERP' : '沪深 300 宏观股债 ERP 定价锚'}
            </h3>
            <div className="font-mono-tech mt-2 rounded-lg px-3 py-2 text-xs" style={{ background: 'var(--bg-subtle)', color: 'var(--fg-secondary)' }}>
              ERP = (1 / PE_TTM) − Yield_10Y
            </div>

            <div className="mt-4 space-y-3 text-xs">
              <div>
                <div className="flex justify-between font-semibold">
                  <span>CSI 300 PE-TTM</span>
                  <span className="font-mono-tech">{peTtm.toFixed(1)}x</span>
                </div>
                <input
                  type="range"
                  min={8}
                  max={22}
                  step={0.2}
                  value={peTtm}
                  onChange={(e) => setPeTtm(Number(e.target.value))}
                  className="mt-1 w-full accent-teal-700"
                />
              </div>
              <div>
                <div className="flex justify-between font-semibold">
                  <span>{lang === 'en' ? 'China 10Y Treasury Yield' : '中债 10Y 国债收益率'}</span>
                  <span className="font-mono-tech">{yield10y.toFixed(2)}%</span>
                </div>
                <input
                  type="range"
                  min={1.2}
                  max={3.8}
                  step={0.05}
                  value={yield10y}
                  onChange={(e) => setYield10y(Number(e.target.value))}
                  className="mt-1 w-full accent-teal-700"
                />
              </div>
            </div>

            <div className="mt-5 rounded-xl border p-4 text-center" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-page)' }}>
              <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                (100 / {peTtm.toFixed(1)})% − {yield10y.toFixed(2)}% =
              </div>
              <div className="font-mono-tech mt-1 text-3xl font-extrabold" style={{ color: erpPct >= 5.5 ? '#0d7a72' : '#b45309' }}>
                {erpPct.toFixed(2)}%
              </div>
              <div className="mt-1 text-xs font-semibold" style={{ color: 'var(--fg-secondary)' }}>
                {erpPct >= 5.5
                  ? lang === 'en'
                    ? 'High Equity Odds Zone (Historically Attractive)'
                    : '高权益赔率区间（股债性价比占优）'
                  : lang === 'en'
                    ? 'Neutral / Balanced Equity-Bond Valuation'
                    : '中性均衡区间（需精选结构 Alpha）'}
              </div>
            </div>
          </SpotlightCard>

          {/* Card 2: ETF PCF Passive Flow Penetration */}
          <SpotlightCard className="p-6" hoverLift={false}>
            <div className="flex items-center justify-between">
              <span className="font-mono-tech text-xs font-bold" style={{ color: '#0284c7' }}>
                E3 · ETF PCF PASSIVE FLOW
              </span>
              <Activity size={15} style={{ color: '#0284c7' }} />
            </div>
            <h3 className="mt-2 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'ETF Creation-Unit Penetration' : 'ETF 每日 PCF 被动买盘穿透'}
            </h3>
            <div className="font-mono-tech mt-2 rounded-lg px-3 py-2 text-xs" style={{ background: 'var(--bg-subtle)', color: 'var(--fg-secondary)' }}>
              Flow = (ΔShares / CU) × Qty_i × Close_i
            </div>

            <div className="mt-4 space-y-3 text-xs">
              <div>
                <div className="flex justify-between font-semibold">
                  <span>{lang === 'en' ? 'Net ETF Share Change (M)' : 'ETF 当日净申购份额（百万份）'}</span>
                  <span className="font-mono-tech">+{netSharesM}M</span>
                </div>
                <input
                  type="range"
                  min={10}
                  max={300}
                  step={10}
                  value={netSharesM}
                  onChange={(e) => setNetSharesM(Number(e.target.value))}
                  className="mt-1 w-full accent-sky-600"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <label className="block">
                  <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    {lang === 'en' ? 'CU Size (M)' : '最小篮子(百万)'}
                  </span>
                  <input
                    type="number"
                    step={0.1}
                    min={0.1}
                    value={cuSizeM}
                    onChange={(e) => setCuSizeM(Math.max(0.1, Number(e.target.value) || 0.9))}
                    className="font-mono-tech mt-1 w-full rounded-lg border px-2 py-1 text-xs"
                    style={{ borderColor: 'var(--border-strong)', background: 'var(--bg-page)', color: 'var(--fg-primary)' }}
                  />
                </label>
                <label className="block">
                  <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    {lang === 'en' ? 'Qty / Basket' : '单篮子股数'}
                  </span>
                  <input
                    type="number"
                    step={50}
                    min={10}
                    value={stockQtyPerCu}
                    onChange={(e) => setStockQtyPerCu(Math.max(10, Number(e.target.value) || 200))}
                    className="font-mono-tech mt-1 w-full rounded-lg border px-2 py-1 text-xs"
                    style={{ borderColor: 'var(--border-strong)', background: 'var(--bg-page)', color: 'var(--fg-primary)' }}
                  />
                </label>
              </div>
              <div>
                <div className="flex justify-between font-semibold">
                  <span>{lang === 'en' ? 'Stock Close Price (RMB)' : '成分股收盘价（元）'}</span>
                  <span className="font-mono-tech">¥{stockClose}</span>
                </div>
                <input
                  type="range"
                  min={20}
                  max={2000}
                  step={20}
                  value={stockClose}
                  onChange={(e) => setStockClose(Number(e.target.value))}
                  className="mt-1 w-full accent-sky-600"
                />
              </div>
            </div>

            <div className="mt-4 rounded-xl border p-4 text-center" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-page)' }}>
              <div className="font-mono-tech text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                ΔCU = +{deltaCu.toFixed(0)} baskets
              </div>
              <div className="font-mono-tech mt-1 text-3xl font-extrabold" style={{ color: '#0284c7' }}>
                +¥{passiveFlowM.toFixed(1)}M
              </div>
              <div className="mt-1 text-xs" style={{ color: 'var(--fg-secondary)' }}>
                {lang === 'en' ? 'Implied single-ETF passive inflow (excl. split days)' : '单只 ETF 隐含被动买盘（已剔除拆分与现金替代）'}
              </div>
            </div>
          </SpotlightCard>

          {/* Card 3: ADR-02 Partial-Missing Weight Renormalization */}
          <SpotlightCard className="p-6" hoverLift={false}>
            <div className="flex items-center justify-between">
              <span className="font-mono-tech text-xs font-bold" style={{ color: '#b45309' }}>
                ADR-02 · ZERO FAKE ZEROS
              </span>
              <ShieldCheck size={15} style={{ color: '#b45309' }} />
            </div>
            <h3 className="mt-2 text-lg font-bold" style={{ color: 'var(--fg-primary)' }}>
              {lang === 'en' ? 'Honest Partial Renormalization' : '局部缺值权重重归一化'}
            </h3>
            <p className="mt-1 text-xs" style={{ color: 'var(--fg-muted)' }}>
              {lang === 'en'
                ? 'Toggle any dimension to NULL (missing) and compare ADR-02 vs naive zero-fill:'
                : '勾选任意维度为 NULL（缺数），对比 ADR-02 重归一化与错误填零的分数偏差：'}
            </p>

            <div className="mt-3 space-y-2">
              {dims.map((d, idx) => (
                <div
                  key={d.key}
                  className="flex items-center justify-between rounded-lg border px-3 py-2 text-xs"
                  style={{
                    borderColor: 'var(--border-hairline)',
                    background: d.missing ? 'var(--amber-soft)' : 'var(--bg-subtle)',
                  }}
                >
                  <div>
                    <span className="font-semibold" style={{ color: 'var(--fg-primary)' }}>
                      {d.label[lang]}
                    </span>
                    <span className="font-mono-tech ml-2" style={{ color: 'var(--fg-muted)' }}>
                      {d.missing ? 'NULL' : `${d.score} pts`}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      setDims((prev) => prev.map((item, i) => (i === idx ? { ...item, missing: !item.missing } : item)))
                    }
                    className="font-mono-tech rounded px-2 py-0.5 text-[10px] font-bold"
                    style={{
                      background: d.missing ? '#b45309' : 'var(--bg-paper)',
                      color: d.missing ? '#ffffff' : 'var(--fg-secondary)',
                    }}
                  >
                    {d.missing ? 'NULL' : 'OK'}
                  </button>
                </div>
              ))}
            </div>

            <div className="mt-4 grid grid-cols-2 gap-3">
              <div className="rounded-xl border p-3 text-center" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-page)' }}>
                <div className="text-[10px] font-bold" style={{ color: 'var(--accent)' }}>
                  ADR-02 (W={adr02Result.wEff.toFixed(2)})
                </div>
                <div className="font-mono-tech mt-1 text-2xl font-extrabold" style={{ color: 'var(--accent)' }}>
                  {adr02Result.score === null ? 'NULL' : adr02Result.score.toFixed(1)}
                </div>
              </div>
              <div className="rounded-xl border p-3 text-center" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-page)' }}>
                <div className="text-[10px] font-bold text-rose-600">
                  {lang === 'en' ? 'Naive Zero-Fill' : '错误补零（冤枉扣分）'}
                </div>
                <div className="font-mono-tech mt-1 text-2xl font-extrabold text-rose-600">
                  {adr02Result.naiveZeroFill.toFixed(1)}
                </div>
              </div>
            </div>
          </SpotlightCard>
        </div>
      )}
    </div>
  );
}
