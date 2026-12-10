import { useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  Download,
  ExternalLink,
  FileCode2,
  FileText,
  Lock,
  Moon,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Sun,
} from 'lucide-react';
import { labArtifactUrl, readLab, type HistoryAsset, type HistoryDetail } from '../api/researchLab';
import {
  fetchSingleAgentCatalogue,
  fetchSingleAgentSession,
  fetchSingleAgentSessions,
  singleAgentArtifactUrl,
  type SingleAgentCatalogue,
  type SingleAgentSessionDetail,
  type SingleAgentSessionSummary,
} from '../api/singleAgent';
import {
  BorderBeam,
  FluidTabs,
  MagicCard,
  NumberTicker,
  ThinkingOrbs,
  cn,
} from '../components/ui';
import { useTheme } from '../features/theme/ThemeProvider';
import './researchLab.css';

const conclusions: Record<string, string> = {
  no_stable_pattern: '未发现稳定规律',
  supporting_evidence: '存在支持证据',
  insufficient_conditions: '研究条件不足',
};

const phaseLabels: Record<string, string> = {
  research: '探索中',
  awaiting_approval: '待审计划',
  plan_outdated: '计划已过时',
  running: '容器执行中',
  succeeded: '执行完成',
  awaiting_review: '待复核',
  awaiting_delivery: '待交付',
  delivered: '已交付（未结项）',
  failed: '执行失败',
};

type LabView = 'sessions' | 'catalogue' | 'legacy_history';

function ContextMeter({
  completedSteps,
  totalSteps,
  artifactCount,
  codeFileCount,
}: {
  completedSteps: number;
  totalSteps: number;
  artifactCount: number;
  codeFileCount: number;
}) {
  const pct = Math.max(0, Math.min(100, Math.round((completedSteps / Math.max(1, totalSteps)) * 100)));
  const radius = 26;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference * (1 - pct / 100);

  return (
    <div className="rl-context-meter" data-panel="context-meter" aria-label="研究阶段与证据完备度">
      <svg width="68" height="68" viewBox="0 0 68 68" className="shrink-0">
        <circle
          cx="34"
          cy="34"
          r={radius}
          fill="none"
          stroke="var(--border-subtle)"
          strokeWidth="6"
        />
        <circle
          cx="34"
          cy="34"
          r={radius}
          fill="none"
          stroke={pct >= 80 ? 'var(--accent)' : pct >= 40 ? 'var(--accent-2)' : 'var(--gold)'}
          strokeWidth="6"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={strokeDashoffset}
          transform="rotate(-90 34 34)"
          style={{ transition: 'stroke-dashoffset 0.45s ease' }}
        />
        <text
          x="34"
          y="37"
          textAnchor="middle"
          fontSize="13"
          fontWeight="700"
          fill="var(--fg-primary)"
          className="tabular"
        >
          {pct}%
        </text>
      </svg>
      <div className="rl-context-meter-meta tabular">
        <span className="rl-context-meter-label">Context Meter · 证据完备度</span>
        <strong>{completedSteps} / {totalSteps} 治理节点</strong>
        <small>代码快照 {codeFileCount} 份 · 不可变成果 {artifactCount} 项</small>
      </div>
    </div>
  );
}

interface AgentLogNode {
  id: string;
  title: string;
  status: 'done' | 'active' | 'pending' | 'failed';
  badge: string;
  detail: string;
  meta?: string;
}

function buildAgentLogNodes(detail: SingleAgentSessionDetail): AgentLogNode[] {
  const s = detail.summary;
  const hasPlan = Boolean(detail.plan?.plan_id || s.plan_id);
  const approved = Boolean(detail.execution?.approved);
  const execState = detail.execution?.state || s.execution_state || '';
  const isRunning = s.phase === 'running' || execState === 'running';
  const isFailed = s.phase === 'failed' || execState === 'failed';
  const codeCount = detail.plan?.code_files ? Object.keys(detail.plan.code_files).length : 0;
  const artifactCount = detail.execution?.artifacts?.length ?? s.artifact_count ?? 0;

  return [
    {
      id: 'init',
      title: '1. 研究问题界定与数据只读探索',
      status: 'done',
      badge: '已完成',
      detail: detail.plan?.research_purpose || s.research_purpose || '已建立单 Agent 独立研究会话并绑定 QDC 只读目录。',
      meta: `会话 ${s.session_id} · 更新 ${s.updated_at.replace('T', ' ').slice(0, 19)}`,
    },
    {
      id: 'plan',
      title: '2. 方法冻结与 submit_plan 提交',
      status: hasPlan ? 'done' : 'active',
      badge: hasPlan ? '已冻结计划' : '探索中',
      detail: hasPlan
        ? `已生成不可变计划指纹 ${(detail.plan?.plan_id || s.plan_id || '').slice(0, 16)}…，包含 ${codeCount} 个方法源码文件${detail.plan?.synthetic_trial ? '与合成试跑校验' : ''}。`
        : '尚未提交正式可执行计划（submit_plan）。',
      meta: detail.plan?.limitations?.length ? `已声明限制条件 ${detail.plan.limitations.length} 条` : undefined,
    },
    {
      id: 'approval',
      title: '3. 人工审批门控（Human-in-the-Loop）',
      status: approved ? 'done' : s.phase === 'awaiting_approval' ? 'active' : 'pending',
      badge: approved ? '已明确批准' : s.phase === 'awaiting_approval' ? '等待人工审批' : '未批准',
      detail: approved
        ? '用户已显式批准该 plan_id 的执行范围与计算资源预算，严守零越权原则。'
        : '默认阻断自动容器执行；需由研究负责人审阅输入定义与源码快照后显式授权。',
    },
    {
      id: 'execution',
      title: '4. 隔离容器执行与不可变成果沉淀',
      status: isFailed
        ? 'failed'
        : isRunning
          ? 'active'
          : execState === 'succeeded' || artifactCount > 0
            ? 'done'
            : 'pending',
      badge: execState || (artifactCount > 0 ? '已产出成果' : '未执行'),
      detail: detail.execution
        ? `方法版本 ${detail.execution.method_version || 'default'} · 绑定输入 ${detail.execution.inputs?.length ?? 0} 项 · 产出成果 ${artifactCount} 份。`
        : '尚未启动隔离容器计算。',
    },
    {
      id: 'delivery',
      title: '5. 复核、研究正文交付与结项权',
      status: s.delivered || Boolean(detail.answer) ? 'done' : s.reviewed ? 'active' : 'pending',
      badge: s.closed ? '已结项' : s.delivered ? '已交付（保留用户结项权）' : s.reviewed ? '已复核' : '待交付',
      detail: detail.answer
        ? `已产出研究交付正文（${detail.answer.length.toLocaleString('zh-CN')} 字符），等待用户审阅或归档。`
        : '尚无最终交付正文；结项权限永久归属研究负责人。',
    },
  ];
}

export default function ResearchLab() {
  const { theme, toggleTheme, reducedMotion } = useTheme();
  const initialParams = new URLSearchParams(location.search);
  const [view, setView] = useState<LabView>(initialParams.has('asset') ? 'legacy_history' : 'sessions');
  const [sessions, setSessions] = useState<SingleAgentSessionSummary[] | null>(null);
  const [selectedSession, setSelectedSession] = useState(initialParams.get('session') || '');
  const [sessionDetail, setSessionDetail] = useState<SingleAgentSessionDetail | null>(null);
  const [sessionError, setSessionError] = useState('');
  const [detailError, setDetailError] = useState('');
  const [catalogue, setCatalogue] = useState<SingleAgentCatalogue | null>(null);
  const [catalogueError, setCatalogueError] = useState('');

  // Optional legacy sealed multi-agent history (never fetched unless user switches to legacy_history tab)
  const [assets, setAssets] = useState<HistoryAsset[] | null>(null);
  const [selectedAsset, setSelectedAsset] = useState(initialParams.get('asset') || '');
  const [assetDetail, setAssetDetail] = useState<HistoryDetail | null>(null);
  const [assetTab, setAssetTab] = useState('report');
  const [historyError, setHistoryError] = useState('');
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (view !== 'sessions') return;
    const c = new AbortController();
    setSessionError('');
    fetchSingleAgentSessions(c.signal)
      .then((res) => {
        if (c.signal.aborted) return;
        setSessions(res.items);
        setSelectedSession((prev) => prev || res.items[0]?.session_id || '');
      })
      .catch((err) => {
        if (!c.signal.aborted) setSessionError(String(err));
      });
    return () => c.abort();
  }, [view, revision]);

  useEffect(() => {
    if (view !== 'sessions' || !selectedSession) return;
    const c = new AbortController();
    setDetailError('');
    setSessionDetail(null);
    fetchSingleAgentSession(selectedSession, c.signal)
      .then((res) => {
        if (!c.signal.aborted) setSessionDetail(res);
      })
      .catch((err) => {
        if (!c.signal.aborted) setDetailError(String(err));
      });
    return () => c.abort();
  }, [view, selectedSession, revision]);

  useEffect(() => {
    if (view !== 'catalogue') return;
    const c = new AbortController();
    setCatalogueError('');
    fetchSingleAgentCatalogue(c.signal)
      .then((res) => {
        if (!c.signal.aborted) setCatalogue(res);
      })
      .catch((err) => {
        if (!c.signal.aborted) setCatalogueError(String(err));
      });
    return () => c.abort();
  }, [view, revision]);

  useEffect(() => {
    if (view !== 'legacy_history') return;
    const c = new AbortController();
    setHistoryError('');
    readLab<{ items: HistoryAsset[] }>('assets', c.signal)
      .then((a) => {
        if (c.signal.aborted) return;
        setAssets(a.items);
        setSelectedAsset((old) => old || a.items[0]?.asset_id || '');
      })
      .catch(() => {
        if (!c.signal.aborted) {
          setHistoryError('旧多 Agent 历史路由已默认封存（SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0），当前主入口为单 Agent 研究会话。');
        }
      });
    return () => c.abort();
  }, [view, revision]);

  useEffect(() => {
    if (view !== 'legacy_history' || !selectedAsset) return;
    const c = new AbortController();
    setAssetDetail(null);
    readLab<HistoryDetail>(`assets/${encodeURIComponent(selectedAsset)}`, c.signal)
      .then((res) => {
        if (!c.signal.aborted) setAssetDetail(res);
      })
      .catch(() => undefined);
    return () => c.abort();
  }, [view, selectedAsset, revision]);

  function chooseSession(id: string) {
    setSelectedSession(id);
    history.pushState(null, '', `?${new URLSearchParams({ tool: 'research-lab', session: id })}`);
  }

  function chooseAsset(id: string) {
    setSelectedAsset(id);
    setAssetTab('report');
    history.pushState(null, '', `?${new URLSearchParams({ tool: 'research-lab', asset: id })}`);
  }

  const finding = assetDetail?.bundle.findings[0];

  const agentLogNodes = useMemo(
    () => (sessionDetail ? buildAgentLogNodes(sessionDetail) : []),
    [sessionDetail],
  );

  const completedNodesCount = useMemo(
    () => agentLogNodes.filter((node) => node.status === 'done').length,
    [agentLogNodes],
  );

  const isRunningSession =
    sessionDetail?.summary.phase === 'running' || sessionDetail?.execution?.state === 'running';
  const isAwaitingApproval =
    sessionDetail?.summary.phase === 'awaiting_approval'
    || Boolean(sessionDetail?.plan && !sessionDetail?.execution?.approved);

  return (
    <main className="rl-page" data-page="single-agent-lab">
      <header className="rl-header">
        <a href="/" aria-label="返回平台" title="返回平台" className="rl-icon-btn">
          <ArrowLeft size={19} />
        </a>
        <div className="rl-header-title-group">
          <h1>单 Agent 量化研究实验室</h1>
          <span className="rl-readonly">
            {view === 'sessions'
              ? '单 Agent 只读 / 人工审批门控'
              : view === 'catalogue'
                ? 'QDC 已发布日线目录'
                : '封存历史资产（ADR-15）'}
          </span>
        </div>
        <div className="rl-header-actions">
          <button
            type="button"
            className="rl-theme-btn"
            onClick={toggleTheme}
            title={theme === 'dark' ? '切换浅色研报主题' : '切换暗夜终端主题'}
            aria-label="切换主题"
          >
            {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
            <span>{theme === 'dark' ? '浅色研报' : '暗夜终端'}</span>
          </button>
          <button
            type="button"
            className="rl-icon-btn"
            onClick={() => setRevision((v) => v + 1)}
            title="刷新记录"
            aria-label="刷新记录"
          >
            <RefreshCw size={17} />
          </button>
        </div>
      </header>

      <nav className="rl-nav" aria-label="实验室视图">
        <FluidTabs
          layoutId="research-lab-view-tabs"
          ariaLabel="实验室视图"
          size="sm"
          value={view}
          onChange={(next) => setView(next as LabView)}
          options={[
            {
              id: 'sessions',
              label: `单 Agent 会话${sessions?.length ? ` · ${sessions.length}` : ''}`,
            },
            { id: 'catalogue', label: 'QDC 发布数据目录' },
            { id: 'legacy_history', label: '历史封存资产（旧多 Agent）' },
          ]}
        />
      </nav>

      {view === 'catalogue' && (
        <section className="rl-catalogue-section" data-panel="single-agent-catalogue">
          {catalogueError ? (
            <p className="rl-message" role="alert">{catalogueError}</p>
          ) : !catalogue ? (
            <p className="rl-message" role="status">读取已发布数据目录…</p>
          ) : (
            <div className="max-w-6xl mx-auto">
              <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
                <div>
                  <h2 className="text-lg font-semibold m-0 flex items-center gap-2" style={{ color: 'var(--fg-primary)' }}>
                    <Database size={18} style={{ color: 'var(--accent)' }} />
                    已发布日线与参考数据产品（{catalogue.store_kind || 'daily_facts'} · {catalogue.status}）
                  </h2>
                  {catalogue.detail && (
                    <p className="text-xs mt-1 mb-0" style={{ color: 'var(--fg-muted)' }}>
                      {catalogue.detail}
                    </p>
                  )}
                </div>
                <span className="rl-badge-accent tabular">
                  产品数 {catalogue.products.length}
                </span>
              </div>

              {catalogue.products.length === 0 ? (
                <p className="rl-empty">当前未发现已发布产品</p>
              ) : (
                <div className="grid gap-3.5">
                  {catalogue.products.map((prod) => (
                    <MagicCard key={prod.product_id} className="rounded-2xl p-4 sm:p-5">
                      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                        <div className="flex items-center gap-2">
                          <code className="rl-code-chip">{prod.product_id}</code>
                          <span className="text-xs tabular" style={{ color: 'var(--fg-muted)' }}>
                            publication_id={prod.publication_id}
                          </span>
                        </div>
                        <span className={prod.pause_reason ? 'rl-badge-warn' : 'rl-badge-ok'}>
                          {prod.pause_reason ? `已暂停: ${prod.pause_reason}` : '可用（只读冻结）'}
                        </span>
                      </div>
                      <p className="text-xs my-2 tabular" style={{ color: 'var(--fg-secondary)' }}>
                        事实区间：<strong style={{ color: 'var(--fg-primary)' }}>{prod.start} ~ {prod.end}</strong>
                        {' · '}覆盖标的数：<strong style={{ color: 'var(--fg-primary)' }}>{prod.symbol_count.toLocaleString('zh-CN')}</strong>
                        {prod.platform_updated_at ? ` · 平台更新：${prod.platform_updated_at}` : ''}
                      </p>
                      <div className="flex flex-wrap items-center gap-1.5 mt-2">
                        <span className="text-xs mr-1" style={{ color: 'var(--fg-muted)' }}>标准列与单位：</span>
                        {Object.entries(prod.columns).map(([col, unit]) => (
                          <code key={col} className="rl-col-pill">
                            {col} ({unit})
                          </code>
                        ))}
                      </div>
                      {prod.limitations && prod.limitations.length > 0 && (
                        <ul className="mt-3 mb-0 pl-4 text-xs space-y-1" style={{ color: 'var(--fg-muted)' }}>
                          {prod.limitations.map((lim) => (
                            <li key={lim}>{lim}</li>
                          ))}
                        </ul>
                      )}
                    </MagicCard>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {view === 'sessions' && (
        sessionError ? (
          <p className="rl-message" role="alert">{sessionError}</p>
        ) : sessions === null ? (
          <p className="rl-message" role="status">加载单 Agent 研究会话…</p>
        ) : (
          <div className="rl-layout">
            <aside className="rl-assets" aria-label="单 Agent 会话列表">
              <h2>
                <span>单 Agent 会话</span>
                <span className="tabular">{sessions.length}</span>
              </h2>
              {sessions.length ? (
                sessions.map((item) => (
                  <button
                    key={item.session_id}
                    type="button"
                    onClick={() => chooseSession(item.session_id)}
                    aria-pressed={selectedSession === item.session_id}
                  >
                    <span className="rl-asset-title">
                      <FileText size={15} className="shrink-0" />
                      <span className="truncate">{item.session_id}</span>
                    </span>
                    <div className="flex items-center justify-between gap-2 w-full">
                      <span>{phaseLabels[item.phase] || item.phase}</span>
                      <span className="tabular">
                        {item.artifact_count > 0 ? `成果 ${item.artifact_count}` : item.plan_id ? '有计划' : '探索'}
                      </span>
                    </div>
                  </button>
                ))
              ) : (
                <p className="rl-empty">暂无单 Agent 研究会话</p>
              )}
            </aside>

            <section className="rl-detail">
              {detailError ? (
                <p role="alert" className="rl-message">{detailError}</p>
              ) : !selectedSession ? (
                <p className="rl-empty">请从左侧选择一个单 Agent 研究会话</p>
              ) : !sessionDetail ? (
                <p className="rl-message" role="status">加载会话详情…</p>
              ) : (
                <div className="space-y-4 max-w-5xl">
                  {/* Top Hero: ThinkingOrbs + Session Summary + Context Meter */}
                  <MagicCard className="rounded-2xl p-4 sm:p-5">
                    <div className="flex flex-wrap items-center justify-between gap-4">
                      <div className="flex items-center gap-3.5 min-w-0">
                        <ThinkingOrbs
                          mode={isRunningSession ? 'orbit' : isAwaitingApproval ? 'pulse' : 'wave'}
                          size={48}
                          boost={isRunningSession ? 1.85 : 0.75}
                        />
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <h2 className="text-lg font-semibold m-0 truncate" style={{ color: 'var(--fg-primary)' }}>
                              {sessionDetail.summary.session_id}
                            </h2>
                            <span className={isAwaitingApproval ? 'rl-badge-warn' : 'rl-badge-accent'}>
                              {phaseLabels[sessionDetail.summary.phase] || sessionDetail.summary.phase}
                            </span>
                            <span className="rl-badge-muted">
                              {sessionDetail.summary.closed ? '已结项' : '开放中（保留用户结项权）'}
                            </span>
                          </div>
                          <p className="text-xs mt-1.5 mb-0 tabular" style={{ color: 'var(--fg-muted)' }}>
                            {sessionDetail.summary.plan_id
                              ? `plan_id: ${sessionDetail.summary.plan_id.slice(0, 16)}… · `
                              : '尚未冻结 plan_id · '}
                            最近更新：{sessionDetail.summary.updated_at.replace('T', ' ').slice(0, 19)}
                          </p>
                        </div>
                      </div>

                      <ContextMeter
                        completedSteps={completedNodesCount}
                        totalSteps={agentLogNodes.length}
                        artifactCount={sessionDetail.execution?.artifacts?.length ?? sessionDetail.summary.artifact_count}
                        codeFileCount={sessionDetail.plan?.code_files ? Object.keys(sessionDetail.plan.code_files).length : 0}
                      />
                    </div>
                  </MagicCard>

                  {/* beUI Approval Card wrapped in Libraries.dev BorderBeam */}
                  <BorderBeam active={isAwaitingApproval || isRunningSession} className="w-full">
                    <article
                      className="p-4 sm:p-5 rounded-[14.5px]"
                      data-panel="single-agent-approval-card"
                      style={{ background: 'var(--surface-1-solid)' }}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
                        <div className="flex items-center gap-2">
                          <ShieldCheck size={18} style={{ color: isAwaitingApproval ? 'var(--gold)' : 'var(--accent)' }} />
                          <h3 className="text-sm font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
                            Approval Card · 可执行研究计划与人工审批门控
                          </h3>
                        </div>
                        <span
                          className={cn(
                            'inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full font-medium',
                            sessionDetail.execution?.approved
                              ? 'rl-badge-ok'
                              : sessionDetail.plan
                                ? 'rl-badge-warn'
                                : 'rl-badge-muted',
                          )}
                        >
                          {sessionDetail.execution?.approved ? (
                            <><CheckCircle2 size={13} /> 已明确批准</>
                          ) : sessionDetail.plan ? (
                            <><Lock size={13} /> 待人工审批（绝不自动绕过）</>
                          ) : (
                            <><Clock size={13} /> 尚未提交 submit_plan</>
                          )}
                        </span>
                      </div>

                      {sessionDetail.plan ? (
                        <div className="space-y-3">
                          <p className="text-sm m-0 leading-relaxed" style={{ color: 'var(--fg-primary)' }}>
                            {sessionDetail.plan.research_purpose || '（未填写研究目标描述）'}
                          </p>

                          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs tabular">
                            <div className="rl-kv-box">
                              <span>完整 plan_id</span>
                              <code className="break-all">{sessionDetail.plan.plan_id}</code>
                            </div>
                            <div className="rl-kv-box">
                              <span>源码快照文件</span>
                              <strong>
                                <NumberTicker
                                  value={sessionDetail.plan.code_files ? Object.keys(sessionDetail.plan.code_files).length : 0}
                                  decimals={0}
                                  suffix=" 份"
                                />
                              </strong>
                            </div>
                            <div className="rl-kv-box">
                              <span>审批执行策略</span>
                              <strong>人工显式授权 · 0 封存多 Agent 调用</strong>
                            </div>
                          </div>

                          {sessionDetail.plan.limitations && sessionDetail.plan.limitations.length > 0 && (
                            <div className="rl-limitations-box">
                              <strong>声明限制与边界</strong>
                              <ul>
                                {sessionDetail.plan.limitations.map((item) => (
                                  <li key={item}>{item}</li>
                                ))}
                              </ul>
                            </div>
                          )}

                          <div className="flex flex-wrap gap-3">
                            {sessionDetail.plan.facts && (
                              <details className="rl-code-details flex-1 min-w-[240px]">
                                <summary>查看输入定义与资源预算（JSON）</summary>
                                <pre className="rl-code-block">
                                  {JSON.stringify(sessionDetail.plan.facts, null, 2)}
                                </pre>
                              </details>
                            )}
                            {sessionDetail.plan.code_files && Object.keys(sessionDetail.plan.code_files).length > 0 && (
                              <details className="rl-code-details flex-1 min-w-[240px]">
                                <summary>
                                  <FileCode2 size={14} className="inline mr-1 align-text-bottom" />
                                  查看方法源码快照（{Object.keys(sessionDetail.plan.code_files).length} 个文件）
                                </summary>
                                {Object.entries(sessionDetail.plan.code_files).map(([name, src]) => (
                                  <div key={name} className="mt-2">
                                    <strong className="text-xs block mb-1"><code>{name}</code></strong>
                                    <pre className="rl-code-block">{src}</pre>
                                  </div>
                                ))}
                              </details>
                            )}
                          </div>
                        </div>
                      ) : (
                        <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                          该会话尚处于研究探索阶段，未冻结可执行计划。提交 `submit_plan` 后，此处将锁定计划指纹、预算与源码快照供人工审批。
                        </p>
                      )}
                    </article>
                  </BorderBeam>

                  {/* BoardUI Curved-Tree Agent Log */}
                  <MagicCard className="rounded-2xl p-4 sm:p-5" data-panel="single-agent-log-tree">
                    <div className="flex items-center justify-between gap-2 mb-3">
                      <h3 className="text-sm font-semibold m-0 flex items-center gap-2" style={{ color: 'var(--fg-primary)' }}>
                        <Cpu size={16} style={{ color: 'var(--accent-2)' }} />
                        Agent Log · 会话执行与审批树
                      </h3>
                      <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                        只读回放 · 仅消费真实单 Agent 会话事实
                      </span>
                    </div>
                    <ol className={cn('rl-agent-tree', !reducedMotion && 'rl-agent-tree-animated')}>
                      {agentLogNodes.map((node) => (
                        <li key={node.id} className={cn('rl-tree-node', `is-${node.status}`)}>
                          <span className="rl-tree-dot" aria-hidden="true" />
                          <div className="rl-tree-card">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <strong>{node.title}</strong>
                              <span className="rl-tree-badge">{node.badge}</span>
                            </div>
                            <p>{node.detail}</p>
                            {node.meta && <small className="tabular">{node.meta}</small>}
                          </div>
                        </li>
                      ))}
                    </ol>
                  </MagicCard>

                  {/* Immutable Execution Artifacts Download */}
                  {sessionDetail.execution && (
                    <MagicCard className="rounded-2xl p-4 sm:p-5" data-panel="single-agent-artifacts">
                      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                        <h3 className="text-sm font-semibold m-0 flex items-center gap-2" style={{ color: 'var(--fg-primary)' }}>
                          <Sparkles size={16} style={{ color: 'var(--accent)' }} />
                          正式容器执行与不可变成果下载
                        </h3>
                        <span className="text-xs tabular" style={{ color: 'var(--fg-secondary)' }}>
                          状态：<strong>{sessionDetail.execution.state}</strong> · 审批授权：
                          <strong>{sessionDetail.execution.approved ? '已明确批准' : '未批准'}</strong>
                        </span>
                      </div>
                      {sessionDetail.execution.artifacts && sessionDetail.execution.artifacts.length > 0 ? (
                        <ul className="list-none p-0 m-0 grid gap-2">
                          {sessionDetail.execution.artifacts.map((art) => (
                            <li key={art.path} className="rl-artifact-row">
                              <div className="min-w-0">
                                <code className="text-xs font-semibold block truncate" style={{ color: 'var(--fg-primary)' }}>
                                  {art.path}
                                </code>
                                <small className="text-[11px] tabular block" style={{ color: 'var(--fg-muted)' }}>
                                  {art.bytes.toLocaleString('zh-CN')} B · sha256: {art.sha256.slice(0, 14)}…
                                </small>
                              </div>
                              <a
                                href={singleAgentArtifactUrl(sessionDetail.summary.session_id, art.path)}
                                download={art.path}
                                className="rl-download-btn"
                              >
                                <Download size={14} />
                                下载成果
                              </a>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="rl-empty">暂无已保存成果文件</p>
                      )}
                    </MagicCard>
                  )}

                  {sessionDetail.answer && (
                    <MagicCard className="rounded-2xl p-4 sm:p-5">
                      <h3 className="text-sm font-semibold mt-0 mb-2" style={{ color: 'var(--fg-primary)' }}>
                        最新研究交付正文
                      </h3>
                      <pre className="rl-answer-pre">
                        {sessionDetail.answer}
                      </pre>
                    </MagicCard>
                  )}
                </div>
              )}
            </section>
          </div>
        )
      )}

      {view === 'legacy_history' && (
        historyError ? (
          <p className="rl-message" role="status">{historyError}</p>
        ) : assets === null ? (
          <p className="rl-message" role="status">加载历史封存资产…</p>
        ) : (
          <div className="rl-layout">
            <aside className="rl-assets" aria-label="历史研究资产">
              <h2>历史资产 <span>{assets.length}</span></h2>
              {assets.length ? (
                assets.map((a) => (
                  <button key={a.asset_id} type="button" onClick={() => chooseAsset(a.asset_id)} aria-pressed={selectedAsset === a.asset_id}>
                    <span className="rl-asset-title"><FileText size={16} />{a.dataset.symbols.length}股放量与{a.dataset.horizon}日收益</span>
                    <span>{a.dataset.start} — {a.dataset.end}</span>
                    <span>{conclusions[a.conclusion_type] || a.conclusion_type}</span>
                  </button>
                ))
              ) : (
                <p className="rl-empty">暂无已发布资产</p>
              )}
            </aside>
            <section className="rl-detail">
              {!selectedAsset ? (
                <p className="rl-empty">暂无历史结果</p>
              ) : !assetDetail ? (
                <p className="rl-message" role="status">加载资产…</p>
              ) : (
                <>
                  <div className="rl-title-row">
                    <div>
                      <h2>{assetDetail.dataset.symbols.length}股放量与{assetDetail.dataset.horizon}日收益</h2>
                      <p>{assetDetail.dataset.symbols.join(' · ')}<span>历史引用 · 探索性研究</span></p>
                    </div>
                    <a href={labArtifactUrl(selectedAsset, 'report.html')} target="_blank" rel="noreferrer" title="独立打开原报告" aria-label="独立打开原报告" className="rl-icon-btn">
                      <ExternalLink size={18} />
                    </a>
                  </div>
                  <div className="rl-summary">
                    <strong>{conclusions[assetDetail.bundle.conclusion_type] || assetDetail.bundle.conclusion_type}</strong>
                    <span>{assetDetail.bundle.sample_count} 个有效股票日</span>
                    {finding && <span>等权差异 {finding.value > 0 ? '+' : ''}{finding.value.toFixed(4)} 个百分点</span>}
                  </div>
                  <div className="rl-tabs" role="tablist" aria-label="历史资产内容">
                    <button type="button" role="tab" aria-selected={assetTab === 'report'} onClick={() => setAssetTab('report')}>原报告</button>
                    <button type="button" role="tab" aria-selected={assetTab === 'source'} onClick={() => setAssetTab('source')}>来源链</button>
                  </div>
                  {assetTab === 'report' ? (
                    <iframe key={selectedAsset} className="rl-report" title="历史研究原报告" sandbox="" src={labArtifactUrl(selectedAsset, 'report.html')} />
                  ) : (
                    <div className="rl-provenance" role="tabpanel">
                      <dl>
                        <dt>资产 ID</dt><dd>{assetDetail.asset_id}</dd>
                        <dt>来源回执</dt><dd>{assetDetail.provenance.source_attempt_id}</dd>
                        <dt>原计算期间</dt><dd>{assetDetail.dataset.start} — {assetDetail.dataset.end} · {assetDetail.dataset.calendar_count} 个交易日</dd>
                        <dt>方法</dt><dd>{assetDetail.dataset.method} · {assetDetail.dataset.lookback}日均量 / 至少{assetDetail.dataset.threshold}倍 / 后{assetDetail.dataset.horizon}日收益</dd>
                        <dt>来源模式</dt><dd>{assetDetail.provenance.source_mode}</dd>
                        <dt>报告代码 SHA-256</dt><dd>{assetDetail.provenance.reporting_sha256 || '未记录'}</dd>
                      </dl>
                    </div>
                  )}
                </>
              )}
            </section>
          </div>
        )
      )}
    </main>
  );
}
