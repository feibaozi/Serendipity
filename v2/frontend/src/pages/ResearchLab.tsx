import { useEffect, useState } from 'react';
import { ArrowLeft, Database, Download, ExternalLink, FileCode2, FileText, RefreshCw, ShieldCheck } from 'lucide-react';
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

export default function ResearchLab() {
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

  return (
    <main className="rl-page" data-page="single-agent-lab">
      <header className="rl-header">
        <a href="/" aria-label="返回平台" title="返回平台">
          <ArrowLeft size={19} />
        </a>
        <h1>单 Agent 量化研究实验室</h1>
        <span className="rl-readonly">
          {view === 'sessions' ? '单 Agent 只读/审批门控' : view === 'catalogue' ? 'QDC 已发布日线目录' : '封存历史资产'}
        </span>
        <button onClick={() => setRevision((v) => v + 1)} title="刷新记录" aria-label="刷新记录">
          <RefreshCw size={17} />
        </button>
      </header>

      <nav className="rl-nav" aria-label="实验室视图">
        <button aria-pressed={view === 'sessions'} onClick={() => setView('sessions')}>
          单 Agent 会话{sessions?.length ? ` · ${sessions.length}` : ''}
        </button>
        <button aria-pressed={view === 'catalogue'} onClick={() => setView('catalogue')}>
          QDC 发布数据目录
        </button>
        <button aria-pressed={view === 'legacy_history'} onClick={() => setView('legacy_history')}>
          历史封存资产（旧多 Agent）
        </button>
      </nav>

      {view === 'catalogue' && (
        <section style={{ padding: '16px 24px' }}>
          {catalogueError ? (
            <p className="rl-message" role="alert">{catalogueError}</p>
          ) : !catalogue ? (
            <p className="rl-message" role="status">读取已发布数据目录…</p>
          ) : (
            <div>
              <h2>
                <Database size={18} style={{ verticalAlign: 'text-bottom', marginRight: '6px' }} />
                已发布日线与参考数据产品（{catalogue.store_kind || 'daily_facts'} · {catalogue.status}）
              </h2>
              <p style={{ opacity: 0.8, fontSize: '13px' }}>{catalogue.detail}</p>
              {catalogue.products.length === 0 ? (
                <p className="rl-empty">当前未发现已发布产品</p>
              ) : (
                <div style={{ display: 'grid', gap: '12px', marginTop: '12px' }}>
                  {catalogue.products.map((prod) => (
                    <article
                      key={prod.product_id}
                      style={{
                        border: '1px solid rgba(148,163,184,0.3)',
                        borderRadius: '10px',
                        padding: '14px',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <strong>
                          <code>{prod.product_id}</code> · publication_id={prod.publication_id}
                        </strong>
                        <span>{prod.pause_reason ? `已暂停: ${prod.pause_reason}` : '可用（只读冻结）'}</span>
                      </div>
                      <p style={{ margin: '8px 0', fontSize: '13px' }}>
                        事实区间：<strong>{prod.start} ~ {prod.end}</strong> · 覆盖标的数：<strong>{prod.symbol_count}</strong>
                        {prod.platform_updated_at ? ` · 平台更新：${prod.platform_updated_at}` : ''}
                      </p>
                      <p style={{ margin: '6px 0', fontSize: '13px' }}>
                        标准列与单位：
                        {Object.entries(prod.columns).map(([col, unit]) => (
                          <code key={col} style={{ marginLeft: '8px' }}>
                            {col}({unit})
                          </code>
                        ))}
                      </p>
                      {prod.limitations && prod.limitations.length > 0 && (
                        <ul style={{ margin: '8px 0 0 18px', fontSize: '12px', opacity: 0.85 }}>
                          {prod.limitations.map((lim) => (
                            <li key={lim}>{lim}</li>
                          ))}
                        </ul>
                      )}
                    </article>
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
              <h2>单 Agent 会话 <span>{sessions.length}</span></h2>
              {sessions.length ? (
                sessions.map((item) => (
                  <button
                    key={item.session_id}
                    onClick={() => chooseSession(item.session_id)}
                    aria-pressed={selectedSession === item.session_id}
                  >
                    <span className="rl-asset-title">
                      <FileText size={16} />
                      {item.session_id}
                    </span>
                    <span>{phaseLabels[item.phase] || item.phase}</span>
                    <span>
                      {item.artifact_count > 0 ? `成果 ${item.artifact_count} 项` : item.plan_id ? '已提交计划' : '探索记录'}
                    </span>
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
                <div>
                  <div className="rl-title-row">
                    <div>
                      <h2>{sessionDetail.summary.session_id}</h2>
                      <p>
                        阶段：<strong>{phaseLabels[sessionDetail.summary.phase] || sessionDetail.summary.phase}</strong>
                        {sessionDetail.summary.plan_id ? ` · plan_id: ${sessionDetail.summary.plan_id.slice(0, 12)}…` : ''}
                        {' · '}
                        {sessionDetail.summary.closed ? '已结项' : '开放中（保留用户结项权）'}
                      </p>
                    </div>
                  </div>

                  {sessionDetail.plan && (
                    <article style={{ marginTop: '14px', padding: '14px', border: '1px solid rgba(148,163,184,0.3)', borderRadius: '10px' }}>
                      <h3>
                        <ShieldCheck size={16} style={{ verticalAlign: 'text-bottom', marginRight: '6px' }} />
                        可执行研究计划
                      </h3>
                      <p>{sessionDetail.plan.research_purpose}</p>
                      <p style={{ fontSize: '12px', opacity: 0.8 }}>
                        完整 <code>plan_id</code>：<code>{sessionDetail.plan.plan_id}</code>
                      </p>
                      {sessionDetail.plan.facts && (
                        <details>
                          <summary style={{ cursor: 'pointer' }}>查看输入定义与资源预算（JSON）</summary>
                          <pre style={{ fontSize: '12px', overflowX: 'auto' }}>
                            {JSON.stringify(sessionDetail.plan.facts, null, 2)}
                          </pre>
                        </details>
                      )}
                      {sessionDetail.plan.code_files && Object.keys(sessionDetail.plan.code_files).length > 0 && (
                        <details style={{ marginTop: '8px' }}>
                          <summary style={{ cursor: 'pointer' }}>
                            <FileCode2 size={14} style={{ verticalAlign: 'text-bottom', marginRight: '4px' }} />
                            查看方法源码快照（{Object.keys(sessionDetail.plan.code_files).length} 个文件）
                          </summary>
                          {Object.entries(sessionDetail.plan.code_files).map(([name, src]) => (
                            <div key={name} style={{ marginTop: '8px' }}>
                              <strong><code>{name}</code></strong>
                              <pre style={{ fontSize: '12px', overflowX: 'auto' }}>{src}</pre>
                            </div>
                          ))}
                        </details>
                      )}
                    </article>
                  )}

                  {sessionDetail.execution && (
                    <article style={{ marginTop: '14px', padding: '14px', border: '1px solid rgba(148,163,184,0.3)', borderRadius: '10px' }}>
                      <h3>正式容器执行与成果下载</h3>
                      <p style={{ fontSize: '13px' }}>
                        执行状态：<strong>{sessionDetail.execution.state}</strong> · 审批授权：
                        <strong>{sessionDetail.execution.approved ? '已明确批准' : '未批准'}</strong>
                      </p>
                      {sessionDetail.execution.artifacts && sessionDetail.execution.artifacts.length > 0 ? (
                        <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: '8px' }}>
                          {sessionDetail.execution.artifacts.map((art) => (
                            <li
                              key={art.path}
                              style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '13px' }}
                            >
                              <span>
                                <code>{art.path}</code> ({art.bytes.toLocaleString('zh-CN')} B)
                              </span>
                              <a
                                href={singleAgentArtifactUrl(sessionDetail.summary.session_id, art.path)}
                                download={art.path}
                              >
                                <Download size={14} style={{ verticalAlign: 'text-bottom', marginRight: '4px' }} />
                                下载成果
                              </a>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="rl-empty">暂无已保存成果文件</p>
                      )}
                    </article>
                  )}

                  {sessionDetail.answer && (
                    <article style={{ marginTop: '14px', padding: '14px', border: '1px solid rgba(148,163,184,0.3)', borderRadius: '10px' }}>
                      <h3>最新研究交付正文</h3>
                      <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: '13px' }}>
                        {sessionDetail.answer}
                      </pre>
                    </article>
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
                  <button key={a.asset_id} onClick={() => chooseAsset(a.asset_id)} aria-pressed={selectedAsset === a.asset_id}>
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
                    <a href={labArtifactUrl(selectedAsset, 'report.html')} target="_blank" rel="noreferrer" title="独立打开原报告" aria-label="独立打开原报告">
                      <ExternalLink size={18} />
                    </a>
                  </div>
                  <div className="rl-summary">
                    <strong>{conclusions[assetDetail.bundle.conclusion_type] || assetDetail.bundle.conclusion_type}</strong>
                    <span>{assetDetail.bundle.sample_count} 个有效股票日</span>
                    {finding && <span>等权差异 {finding.value > 0 ? '+' : ''}{finding.value.toFixed(4)} 个百分点</span>}
                  </div>
                  <div className="rl-tabs" role="tablist" aria-label="历史资产内容">
                    <button role="tab" aria-selected={assetTab === 'report'} onClick={() => setAssetTab('report')}>原报告</button>
                    <button role="tab" aria-selected={assetTab === 'source'} onClick={() => setAssetTab('source')}>来源链</button>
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
