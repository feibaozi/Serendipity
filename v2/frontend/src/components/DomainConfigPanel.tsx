import { useEffect, useMemo, useRef, useState } from 'react';
import { ObjectIdentityReview } from './ObjectIdentityReview';
import { ChainTreeEditor } from './ChainTreeEditor';
import { AlertTriangle, Bot, CheckCircle2, Code2, Download, Eye, GitCompare, GitFork, Info, Play, RefreshCw, Save, Send, ShieldCheck, Sparkles } from 'lucide-react';
import {
  DomainConfigDiffData,
  DomainConfigValidationResult,
  DomainCreationOriginType,
  DomainQdcCoverage,
  DomainResearchPreferences,
  DomainInitializationStatus,
  DomainWizardMessage,
  EastmoneySeedStocksData,
  LlmSlotHealthItem,
  PipelineRun,
  createDomainInitializationRun,
  diffDomainConfig,
  fetchDomainConfigRaw,
  fetchDomainInitializationStatus,
  fetchDomainQdcCoverage,
  fetchEastmoneySeedStocks,
  fetchLlmSlotHealth,
  fetchQdcSectorRotation,
  fetchSchedulerRun,
  previewDomainConfig,
  saveDomainConfig,
  sendDomainWizardChat,
} from '../api/client';
import { useBackgroundTasks } from '../features/shell/backgroundTasks';

export type DomainConfigPanelProps = {
  selectedDomain: string;
  onSaved: (domainId: string) => void;
  mode?: 'direct' | 'reverse_discovery';
  initialDomainId?: string;
  sourceCandidateId?: string;
  sourceFacts?: Record<string, unknown>;
};

const DEFAULT_PREFERENCES: DomainResearchPreferences = {
  investment_horizon: 'mixed',
  horizon_days: [5, 10, 20],
  tracking_mode: 'mixed',
  market_scope: 'a_share',
  focus_factors: ['policy', 'supply_demand', 'capital'],
  research_purpose: 'chain_analysis',
  chain_scope: 'full_chain',
  mapping_preference: 'a_share_first',
};

const HORIZON_OPTIONS = [5, 10, 20, 30, 60, 90];
const FOCUS_FACTOR_LABELS: Record<string, string> = {
  policy: '政策', supply_demand: '供需', price: '价格', technology: '技术',
  capex: '资本开支', exports: '出口', capital: '资金',
};

const metricLabels: Record<string, string> = {
  node_count: '节点数',
  subchain_count: '一级子链',
  detail_node_count: '细分环节',
  ticker_count: 'A 股代码',
  mapping_coverage_pct: '映射覆盖',
  supply_coverage_pct: '供给数据覆盖',
};

function metricValue(key: string, value: number | string): string {
  return key.endsWith('_pct') ? `${value}%` : String(value);
}

export function DomainConfigPanel({ selectedDomain, onSaved, mode = 'direct', initialDomainId = '', sourceCandidateId = '', sourceFacts = {} }: DomainConfigPanelProps) {
  const [domainId, setDomainId] = useState(initialDomainId);
  const [savedDomainId, setSavedDomainId] = useState('');
  const [domainYaml, setDomainYaml] = useState('');
  const [chainJson, setChainJson] = useState('');
  const [preferences, setPreferences] = useState<DomainResearchPreferences>(DEFAULT_PREFERENCES);
  const [overwrite, setOverwrite] = useState(false);
  const [result, setResult] = useState<DomainConfigValidationResult | null>(null);
  const [previewKey, setPreviewKey] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<'preview' | 'save' | null>(null);
  const [wizardMessages, setWizardMessages] = useState<DomainWizardMessage[]>([
    {
      role: 'assistant',
      content: mode === 'reverse_discovery'
        ? '当前异动候选已经确定研究对象和触发日。请在上方选择研究偏好，然后点击“确认偏好并生成草稿”；无需再次描述板块、领域或触发日期。'
        : '先告诉我你想研究的领域或产业方向。我会先确认研究边界、周期和重点角度，再生成领域 YAML 与产业链 JSON 草稿。',
    },
  ]);
  const [wizardInput, setWizardInput] = useState('');
  const [wizardSeedNotice, setWizardSeedNotice] = useState<string | null>(null);
  const [wizardBusy, setWizardBusy] = useState(false);

  useEffect(() => {
    try {
      const raw = window.sessionStorage.getItem('serendipity_domain_wizard_seed');
      if (!raw) return;
      window.sessionStorage.removeItem('serendipity_domain_wizard_seed');
      const parsed = JSON.parse(raw) as {
        name?: string;
        kind?: string;
        aliases?: string[];
        context_label?: string;
        sample_claims?: string[];
      };
      if (!parsed?.name) return;
      const aliasPart = parsed.aliases && parsed.aliases.length > 0 ? `（别名：${parsed.aliases.join('、')}）` : '';
      const claimPart =
        parsed.sample_claims && parsed.sample_claims.length > 0
          ? `\n参考新闻线索：${parsed.sample_claims.slice(0, 2).join('；')}`
          : '';
      setWizardInput(
        `请围绕高频未入图实体「${parsed.name}」${aliasPart}（建议类型：${parsed.kind || 'organization'}，语境：${parsed.context_label || '综合产业'}）规划或补充相关产业链领域与标准对象节点。${claimPart}`,
      );
      setWizardSeedNotice(`已从新闻情报中心预填未入图实体线索「${parsed.name}」（仅预填输入框，需您确认后手动发送）。`);
    } catch {
      // Ignore malformed seed
    }
  }, []);
  const [wizardError, setWizardError] = useState<string | null>(null);
  const [wizardCaption, setWizardCaption] = useState('');
  const [wizardDraftNotice, setWizardDraftNotice] = useState('');
  const [chainDraftNeedsRepair, setChainDraftNeedsRepair] = useState(false);
  const [initializationStatus, setInitializationStatus] = useState<DomainInitializationStatus | null>(null);
  const [initializationLoading, setInitializationLoading] = useState(false);
  const [initializationError, setInitializationError] = useState<string | null>(null);
  const bgTasks = useBackgroundTasks();
  const [initializationRun, setInitializationRun] = useState<PipelineRun | null>(null);
  const [initializationRunLoading, setInitializationRunLoading] = useState(false);
  const [editorMode, setEditorMode] = useState<'tree' | 'source'>('tree');
  const [loadingRawConfig, setLoadingRawConfig] = useState(false);
  const [confirmPaidLlm, setConfirmPaidLlm] = useState(false);
  const [deepseekSlots, setDeepseekSlots] = useState<LlmSlotHealthItem[]>([]);
  const [diffResult, setDiffResult] = useState<DomainConfigDiffData | null>(null);
  const [eastmoneyBoards, setEastmoneyBoards] = useState<Array<{ board_code: string; name: string }>>([]);
  const [boardSearch, setBoardSearch] = useState('');
  const [selectedBoardCodes, setSelectedBoardCodes] = useState<string[]>([]);
  const [seedStocksData, setSeedStocksData] = useState<EastmoneySeedStocksData | null>(null);
  const [seedStocksLoading, setSeedStocksLoading] = useState(false);
  const [seedStocksError, setSeedStocksError] = useState<string | null>(null);
  const initializationScope = useRef(0);
  const initializationStatusRequest = useRef(0);

  useEffect(() => {
    let active = true;
    fetchLlmSlotHealth()
      .then((res) => {
        if (!active) return;
        const ds = (res.slots ?? []).filter((s) => s.configured);
        setDeepseekSlots(ds);
      })
      .catch(() => undefined);
    fetchQdcSectorRotation({ limit: 60 })
      .then((res) => {
        if (!active) return;
        const rows = res.data?.items ?? [];
        setEastmoneyBoards(
          rows
            .filter((b) => Boolean(b.board_code))
            .map((b) => ({ board_code: String(b.board_code), name: String(b.name || b.board_code) })),
        );
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  async function loadCurrentDomainConfig() {
    if (!selectedDomain || loadingRawConfig) return;
    setLoadingRawConfig(true);
    setError(null);
    try {
      const res = await fetchDomainConfigRaw(selectedDomain);
      if (!res.ok || !res.data) {
        setError(res.error || '加载磁盘领域配置失败');
        return;
      }
      setDomainId(res.data.domain_id);
      setDomainYaml(res.data.domain_yaml);
      setChainJson(res.data.chain_json);
      setOverwrite(true);
      setEditorMode('tree');
      setResult(null);
      setDiffResult(null);
      setPreviewKey('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载磁盘领域配置失败');
    } finally {
      setLoadingRawConfig(false);
    }
  }

  function resetToNewDomain() {
    setDomainId(initialDomainId);
    setDomainYaml('');
    setChainJson('');
    setOverwrite(false);
    setResult(null);
    setDiffResult(null);
    setPreviewKey('');
    setError(null);
  }

  async function loadEastmoneySeeds(codes: string[]) {
    if (!codes.length) {
      setSeedStocksData(null);
      return;
    }
    setSeedStocksLoading(true);
    setSeedStocksError(null);
    try {
      const res = await fetchEastmoneySeedStocks(codes);
      if (!res.ok || !res.data) {
        setSeedStocksError(res.error || '读取东财板块成分池失败');
        setSeedStocksData(null);
        return;
      }
      setSeedStocksData(res.data);
    } catch (err) {
      setSeedStocksError(err instanceof Error ? err.message : '读取东财板块成分池失败');
      setSeedStocksData(null);
    } finally {
      setSeedStocksLoading(false);
    }
  }

  function toggleBoardCode(code: string) {
    setSelectedBoardCodes((prev) => {
      const next = prev.includes(code)
        ? prev.filter((c) => c !== code)
        : prev.length < 3
          ? [...prev, code]
          : prev;
      void loadEastmoneySeeds(next);
      return next;
    });
  }

  function injectSeedsIntoWizard() {
    if (!seedStocksData || !seedStocksData.stocks.length) return;
    const summary = seedStocksData.stocks
      .slice(0, 20)
      .map((s) => `${s.stock_name}(${s.code6})`)
      .join('、');
    const boardNames = seedStocksData.boards.map((b) => `${b.name || b.board_code}(${b.board_code})`).join('、');
    const snippet = `参考东财板块成分池（${boardNames}，已核验 ${seedStocksData.stock_count} 只，仅作部分已观测参考池）：${summary}`;
    setWizardInput((prev) => (prev.trim() ? `${prev.trim()}\n${snippet}` : snippet));
  }

  const effectiveDomainId = savedDomainId || selectedDomain;
  const originType: DomainCreationOriginType = mode === 'reverse_discovery' ? 'reverse_discovery' : 'direct_creation';

  const draftKey = useMemo(() => `${domainId}\n${domainYaml}\n${chainJson}`, [domainId, domainYaml, chainJson]);
  const previewIsCurrent = previewKey === draftKey;
  const chainIssueCodes = result?.issues.map((issue) => issue.code) || [];
  const chainRepairRequired = Boolean(
    domainYaml && (chainDraftNeedsRepair || !chainJson || chainIssueCodes.some((code) => code === 'CHAIN_JSON_EMPTY' || code === 'CHAIN_LAYERS_EMPTY' || code === 'CHAIN_REFERENCE_INVALID' || code === 'CHAIN_ID_MISMATCH' || code === 'CHAIN_SCHEMA_INVALID')),
  );
  const chainReferenceNeedsRepair = chainIssueCodes.includes('CHAIN_REFERENCE_INVALID');

  useEffect(() => {
    initializationScope.current += 1;
    setInitializationStatus(null);
    setInitializationRunLoading(false);
    if (!effectiveDomainId) {
      setInitializationRun(null);
      setInitializationStatus(null);
      setInitializationError(null);
      setInitializationLoading(false);
      return;
    }
    setInitializationRun(null);
    refreshInitializationStatus();
    return () => {
      initializationScope.current += 1;
      initializationStatusRequest.current += 1;
    };
  }, [effectiveDomainId]);

  useEffect(() => {
    const runId = result?.matching_network_initialization?.run_id;
    if (!runId || result?.domain_id !== effectiveDomainId) return;
    let cancelled = false;
    fetchSchedulerRun(runId)
      .then((response) => {
        if (cancelled) return;
        if (!response.ok || !response.data) {
          setInitializationError(response.error || '新闻匹配网络初始化任务读取失败');
          return;
        }
        setInitializationRun(response.data);
        if (!['queued', 'running'].includes(response.data.status)) refreshInitializationStatus();
      })
      .catch(() => { if (!cancelled) setInitializationError('配置已保存，新闻匹配网络初始化任务状态暂时无法读取'); });
    return () => { cancelled = true; };
  }, [result?.matching_network_initialization?.run_id, result?.domain_id, effectiveDomainId]);

  function refreshInitializationStatus() {
    if (!effectiveDomainId) return;
    const scope = initializationScope.current;
    const request = ++initializationStatusRequest.current;
    const isCurrent = () => scope === initializationScope.current && request === initializationStatusRequest.current;
    setInitializationLoading(true);
    setInitializationError(null);
    fetchDomainInitializationStatus(effectiveDomainId)
      .then((response) => {
        if (!isCurrent()) return;
        if (!response.ok || !response.data) {
          setInitializationError(response.error || '初始化状态读取失败');
          return;
        }
        setInitializationStatus(response.data);
      })
      .catch((requestError) => { if (isCurrent()) setInitializationError(requestError instanceof Error ? requestError.message : '初始化状态读取失败'); })
      .finally(() => { if (isCurrent()) setInitializationLoading(false); });
  }

  function startInitialization() {
    if (!confirmPaidLlm) {
      setInitializationError('请先勾选「确认触发付费 LLM 调用（DeepSeek 官方槽位）」后再执行初始化。');
      return;
    }
    if (!effectiveDomainId || initializationRunLoading || ['queued', 'running'].includes(initializationRun?.status ?? '')) return;
    const scope = initializationScope.current;
    setInitializationRunLoading(true);
    setInitializationError(null);
    createDomainInitializationRun({ domainId: effectiveDomainId, confirmPaidLlm })
      .then((response) => {
        if (scope !== initializationScope.current) return;
        if (!response.ok || !response.data) {
          setInitializationError(response.error || '领域初始化任务创建失败');
          return;
        }
        setInitializationRun(response.data);
        bgTasks.registerTask({
          id: `domain_init:${response.data.run_id}`,
          kind: 'domain_init',
          title: `领域建图初始化 · ${effectiveDomainId}`,
          stageText: `运行 ID ${response.data.run_id.slice(0, 8)}`,
          targetView: 'domain',
          targetSection: 'config',
          targetDomainId: effectiveDomainId,
          backendRunId: response.data.run_id,
        });
      })
      .catch((requestError) => { if (scope === initializationScope.current) setInitializationError(requestError instanceof Error ? requestError.message : '领域初始化任务创建失败'); })
      .finally(() => { if (scope === initializationScope.current) setInitializationRunLoading(false); });
  }

  // Resume active domain initialization run after F5 from sessionStorage task record
  useEffect(() => {
    if (!effectiveDomainId || initializationRun) return;
    const resumable = bgTasks.tasks.find(
      (t) =>
        t.kind === 'domain_init' &&
        t.status === 'running' &&
        t.targetDomainId === effectiveDomainId &&
        t.backendRunId,
    );
    if (!resumable?.backendRunId) return;
    const scope = initializationScope.current;
    fetchSchedulerRun(resumable.backendRunId)
      .then((res) => {
        if (scope === initializationScope.current && res.ok && res.data) {
          setInitializationRun(res.data);
        }
      })
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [effectiveDomainId]);

  useEffect(() => {
    const runId = initializationRun?.run_id;
    if (!runId || !['queued', 'running'].includes(initializationRun?.status ?? '')) return undefined;
    const taskId = `domain_init:${runId}`;
    let cancelled = false;
    let timer: number;
    let terminal = false;
    const poll = () => {
      fetchSchedulerRun(runId)
        .then((response) => {
          if (cancelled) return;
          if (!response.ok || !response.data) {
            setInitializationError(response.error || '初始化任务状态读取失败');
            return;
          }
          setInitializationRun(response.data);
          const rawProg = response.data.summary?.pipeline_progress as Record<string, unknown> | undefined;
          const total = Number(rawProg?.total_tasks) || response.data.task_names?.length || 0;
          const completed = Math.min(total, Number(rawProg?.completed_count) || 0);
          const pct = total > 0 ? Math.round((completed / total) * 100) : undefined;
          const stage = typeof rawProg?.current_task === 'string' ? rawProg.current_task : response.data.status;
          terminal = !['queued', 'running'].includes(response.data.status);
          if (!terminal) {
            bgTasks.updateTask(taskId, { progressPct: pct, stageText: stage });
          } else {
            if (response.data.status === 'failed') {
              bgTasks.failTask(taskId, response.data.error_message || '领域初始化失败');
            } else {
              bgTasks.completeTask(taskId, {
                progressPct: 100,
                stageText: response.data.status === 'partial' ? '部分完成' : '建图初始化完成',
              });
            }
            refreshInitializationStatus();
          }
        })
        .catch((requestError) => { if (!cancelled) setInitializationError(requestError instanceof Error ? requestError.message : '初始化任务状态读取失败'); })
        .finally(() => { if (!cancelled && !terminal) timer = window.setTimeout(poll, 2500); });
    };
    timer = window.setTimeout(poll, 2500);
    return () => { cancelled = true; window.clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initializationRun?.run_id, initializationRun?.status, effectiveDomainId]);

  function initializationRunProgress() {
    const raw = initializationRun?.summary?.pipeline_progress;
    if (!raw || typeof raw !== 'object') return null;
    const progress = raw as Record<string, unknown>;
    const total = Number(progress.total_tasks) || initializationRun?.task_names.length || 0;
    const completed = Math.min(total, Number(progress.completed_count) || 0);
    return {
      total,
      completed,
      current: progress.current_task === 'domain_object_identity_initialize' ? '标准对象身份初始化' : progress.current_task === 'domain_object_profile_build' ? '标准对象画像构建' : progress.current_task === 'domain_object_graph_complete' ? '新闻匹配网络发布与索引' : typeof progress.current_task === 'string' ? progress.current_task : '',
      percent: total ? Math.round(completed / total * 100) : 0,
    };
  }

  const [qdcCoverage, setQdcCoverage] = useState<DomainQdcCoverage | null>(null);
  const [qdcCoverageLoading, setQdcCoverageLoading] = useState(false);

  function refreshQdcCoverage(targetId: string) {
    if (!targetId) return;
    setQdcCoverageLoading(true);
    fetchDomainQdcCoverage(targetId)
      .then((res) => {
        if (res.ok && res.data) setQdcCoverage(res.data);
      })
      .catch(() => undefined)
      .finally(() => setQdcCoverageLoading(false));
  }

  useEffect(() => {
    if (effectiveDomainId) refreshQdcCoverage(effectiveDomainId);
  }, [effectiveDomainId]);

  async function sendWizardMessage(rawMessage: string) {
    const content = rawMessage.trim();
    if (!content || wizardBusy) return;
    if (!confirmPaidLlm) {
      setWizardError('付费 LLM 确认闸门未开启：请先勾选「确认触发付费 LLM 调用」后再发送向导请求（当前 llm_calls=0）。');
      return;
    }
    const userEntry: DomainWizardMessage = { role: 'user', content };
    setWizardMessages((current) => [...current, userEntry]);
    setWizardInput('');
    setWizardBusy(true);
    setWizardError(null);
    const chatTaskId = bgTasks.registerTask({
      id: `domain_chat:${Date.now()}`,
      kind: 'domain_chat',
      title: `领域向导对话 · ${effectiveDomainId || '新领域'}`,
      stageText: '等待模型生成产业链草案…',
      targetView: 'domain',
      targetSection: 'config',
      targetDomainId: effectiveDomainId || undefined,
    });
    try {
      const response = await sendDomainWizardChat(content, wizardMessages, domainId, {
        preferences,
        originType,
        sourceCandidateId,
        domainYaml,
        chainJson,
        confirmPaidLlm,
      });
      const data = response.data;
      if (!response.ok || !data || data.status === 'error') {
        const message = response.error || data?.message || '领域设计向导暂时不可用。';
        bgTasks.failTask(chatTaskId, message);
        setWizardError(message);
        setWizardMessages((current) => [...current, { role: 'assistant', content: `本轮未完成：${message}` }]);
        return;
      }
      const assistantContent = (data.content || '').trim();
      if (!assistantContent) {
        const message = data.message || '本轮模型没有返回可见内容，请稍后重试。';
        bgTasks.failTask(chatTaskId, message);
        setWizardError(message);
        setWizardMessages((current) => [...current, { role: 'assistant', content: `本轮未返回可见内容：${message}` }]);
        return;
      }
      bgTasks.completeTask(chatTaskId, { stageText: '向导回复已生成' });
      setWizardMessages((current) => [...current, { role: 'assistant', content: assistantContent }]);
      const extracted: string[] = [];
      if (data.domain_yaml) {
        setDomainYaml(data.domain_yaml);
        extracted.push('领域 YAML');
      }
      if (data.chain_json) {
        setChainJson(data.chain_json);
        setChainDraftNeedsRepair(Boolean(data.chain_draft_error));
        extracted.push('产业链 JSON');
      } else if (data.chain_draft_error) {
        setChainJson('');
        setChainDraftNeedsRepair(true);
      }
      if (data.detected_domain_id && !domainId.trim()) setDomainId(data.detected_domain_id);
      setWizardCaption(data.caption || '');
      const notices: string[] = [];
      if (extracted.length) notices.push(`已自动回填：${extracted.join('、')}，请先校验草稿。`);
      if (data.chain_draft_error) notices.push(
        data.chain_json
          ? `产业链 JSON 已回填，但仍有待修复项：${data.chain_draft_error}`
          : `产业链 JSON 未自动回填：${data.chain_draft_error}`,
      );
      if (data.chain_generation_stage_used && data.chain_json) notices.push('产业链 JSON 已通过分步生成自动补齐。');
      if (extracted.length || data.chain_draft_error) {
        setResult(null);
        setPreviewKey('');
        setError(null);
      }
      setWizardDraftNotice(notices.join(' ') || '本轮仍在澄清需求，尚未生成配置草稿。');
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : '领域设计向导请求失败';
      setWizardError(message);
      setWizardMessages((current) => [...current, { role: 'assistant', content: `本轮未完成：${message}` }]);
    } finally {
      setWizardBusy(false);
    }
  }

  function confirmReversePreferences() {
    if (mode !== 'reverse_discovery') return;
    void sendWizardMessage('已确认当前异动候选作为研究对象。不要再次询问或要求我重复描述板块、领域和触发日期，请依据服务端提供的候选来源事实与当前结构化研究偏好，直接生成完整的领域 YAML 和标准产业链 JSON 草稿。');
  }

  function clearResult() {
    setResult(null);
    setPreviewKey('');
    setError(null);
  }

  async function handlePreview() {
    setBusy('preview');
    setError(null);
    try {
      const [response, diffRes] = await Promise.all([
        previewDomainConfig({ domainId, domainYaml, chainJson, preferences, originType, sourceCandidateId }),
        domainId.trim() && domainYaml.trim() && chainJson.trim()
          ? diffDomainConfig({ domainId, domainYaml, chainJson }).catch(() => null)
          : Promise.resolve(null),
      ]);
      if (diffRes?.ok && diffRes.data) {
        setDiffResult(diffRes.data);
      } else {
        setDiffResult(null);
      }
      if (!response.data) {
        setError(response.error || '校验接口没有返回结果');
        setResult(null);
        setPreviewKey('');
        return;
      }
      const previewResult = response.data;
      setResult(previewResult);
      setPreviewKey(draftKey);
      setChainDraftNeedsRepair(previewResult.issues.some((issue) => issue.code === 'CHAIN_JSON_EMPTY' || issue.code === 'CHAIN_LAYERS_EMPTY' || issue.code === 'CHAIN_REFERENCE_INVALID' || issue.code === 'CHAIN_ID_MISMATCH' || issue.code === 'CHAIN_SCHEMA_INVALID'));
      if (response.error) setError(response.error);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '校验请求失败');
      setResult(null);
      setPreviewKey('');
    } finally {
      setBusy(null);
    }
  }

  async function handleSave() {
    if (!result?.passed || !previewIsCurrent) return;
    setBusy('save');
    setError(null);
    try {
      const response = await saveDomainConfig({ domainId, domainYaml, chainJson, overwrite, preferences, originType, sourceCandidateId });
      setResult(response.data);
      setPreviewKey(draftKey);
      if (response.error) setError(response.error);
      if (response.data?.saved) {
        const nextDomainId = response.data.domain_id || domainId;
        setSavedDomainId(nextDomainId);
        onSaved(nextDomainId);
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '保存请求失败');
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="panel domain-config-panel" aria-label="领域配置">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="panel-title !mb-0">
          <ShieldCheck size={18} />
          <h2>领域配置与可视化树形编辑工坊</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {selectedDomain && (
            <button
              type="button"
              className="quiet-button inline-flex items-center gap-1 text-xs"
              data-action="load-current-domain-raw"
              disabled={loadingRawConfig}
              onClick={loadCurrentDomainConfig}
            >
              <Download size={13} />
              <span>{loadingRawConfig ? '加载中…' : `编辑当前领域（${selectedDomain}）`}</span>
            </button>
          )}
          <button
            type="button"
            className="quiet-button text-xs"
            data-action="new-domain-mode"
            onClick={resetToNewDomain}
          >
            新建领域草稿
          </button>
          {deepseekSlots.length > 0 && (
            <span className="pill text-[11px]" data-testid="deepseek-slot-health-pill">
              DeepSeek 官方槽位：{deepseekSlots.map((s) => `#${s.slot_index} ${s.configured ? s.health_status : '未配置'}`).join(' / ')}
            </span>
          )}
        </div>
      </div>
      <div className="domain-config-context">
        <span>{mode === 'reverse_discovery' ? '来源：异动雷达候选' : '来源：主动创建'}</span>
        <small>先确认研究偏好，再生成统一 YAML 与产业链 JSON；通过质量闸门后才会写入正式领域。</small>
      </div>
      {mode === 'reverse_discovery' && (
        <section className="domain-creation-source-facts" aria-label="反向发现来源事实">
          <strong>反向发现来源事实</strong>
          <span>候选 {String(sourceFacts.candidate_id || sourceCandidateId || '-')}</span>
          <span>触发日 {String(sourceFacts.trigger_date || '-')}</span>
          <span>来源快照 {Array.isArray(sourceFacts.source_snapshot_ids) ? sourceFacts.source_snapshot_ids.length : 0} 条</span>
          <span>异动分 {String(sourceFacts.candidate_score ?? '-')} · 扩散分 {String(sourceFacts.diffusion_score ?? '-')}</span>
          <small>以上内容由服务端按候选 ID读取，不能在本页面修改。</small>
        </section>
      )}
      {/* L5: 5:7 Bento — Left 5 cols ChainTreeEditor & Draft Controls, Right 7 cols Identity Review, Preferences & Wizard */}
      <div className="sp-bento-12" data-testid="domain-config-bento">
        <div className="sp-col-5 domain-config-tree-col" data-testid="domain-config-tree-col">
          <div className="domain-config-fields">
            <label>
              <span>领域 ID</span>
              <input
                value={domainId}
                onChange={(event) => { setDomainId(event.target.value); clearResult(); }}
                placeholder="例如 domestic_energy_storage"
                spellCheck={false}
              />
            </label>
            <label className="domain-config-overwrite">
              <span>保存策略</span>
              <span className="checkbox-line">
                <input type="checkbox" checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)} />
                允许覆盖同 ID 配置
              </span>
            </label>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-[var(--text)]">产业链结构与节点树</span>
            <div className="inline-flex rounded-md border border-[var(--border)] overflow-hidden">
              <button
                type="button"
                data-editor-mode="tree"
                onClick={() => setEditorMode('tree')}
                className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs ${
                  editorMode === 'tree' ? 'bg-[var(--accent)] text-white' : 'bg-[var(--surface-2)] text-[var(--muted)]'
                }`}
              >
                <GitFork size={13} />
                <span>可视化树形编辑</span>
              </button>
              <button
                type="button"
                data-editor-mode="source"
                onClick={() => setEditorMode('source')}
                className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs ${
                  editorMode === 'source' ? 'bg-[var(--accent)] text-white' : 'bg-[var(--surface-2)] text-[var(--muted)]'
                }`}
              >
                <Code2 size={13} />
                <span>YAML / JSON 源码</span>
              </button>
            </div>
          </div>
          {editorMode === 'tree' ? (
            <div className="space-y-3">
              <ChainTreeEditor
                stacked
                chainJson={chainJson}
                onChangeChainJson={(next) => {
                  setChainJson(next);
                  clearResult();
                }}
              />
            </div>
          ) : (
            <div className="flex flex-col gap-3">
              <label className="domain-config-editor">
                <span>领域 YAML</span>
                <textarea
                  value={domainYaml}
                  onChange={(event) => { setDomainYaml(event.target.value); clearResult(); }}
                  placeholder="粘贴 domain、history、data_sources、keywords、chains 等配置"
                  spellCheck={false}
                />
              </label>
              <label className="domain-config-editor">
                <span>产业链 JSON</span>
                <textarea
                  value={chainJson}
                  onChange={(event) => { setChainJson(event.target.value); clearResult(); }}
                  placeholder="粘贴标准 layers 产业链 JSON"
                  spellCheck={false}
                />
              </label>
            </div>
          )}
          <div className="domain-config-actions" style={{ marginTop: 0 }}>
            <button type="button" className="quiet-button" data-action="preview-domain-draft" onClick={handlePreview} disabled={busy !== null}>
              <Eye size={15} />
              {busy === 'preview' ? '校验与对比中' : '校验草稿 & 结构化 Diff'}
            </button>
            <button type="button" className="primary-button" onClick={handleSave} disabled={busy !== null || !result?.passed || !previewIsCurrent}>
              <Save size={15} />
              {busy === 'save' ? '保存中' : '保存配置'}
            </button>
            {!previewIsCurrent && (domainId || domainYaml || chainJson) && <small className="domain-config-stale">草稿已变化，请重新校验</small>}
          </div>
          {diffResult && (
            <div className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/40 p-3 space-y-2" data-testid="domain-config-diff-card">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--text)]">
                  <GitCompare size={14} />
                  <span>结构化变更 Diff 预览（0 LLM）</span>
                </span>
                <span className="text-[var(--muted)]">
                  {diffResult.is_new_domain ? '新建领域' : `现行配置 #${(diffResult.current_config_hash || '').slice(0, 8)}`} → 草稿 #{diffResult.draft_config_hash.slice(0, 8)}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2 rounded bg-[var(--surface)] border border-[var(--border)]">
                  <div className="text-[11px] text-[var(--muted)]">节点增 / 删 / 改</div>
                  <strong className="tabular-nums">
                    +{diffResult.summary.nodes_added_count} / -{diffResult.summary.nodes_removed_count} / ~{diffResult.summary.nodes_modified_count}
                  </strong>
                </div>
                <div className="p-2 rounded bg-[var(--surface)] border border-[var(--border)]">
                  <div className="text-[11px] text-[var(--muted)]">个股映射增 / 删 · 纯度变更</div>
                  <strong className="tabular-nums">
                    +{diffResult.summary.stocks_added_count} / -{diffResult.summary.stocks_removed_count}
                    {typeof diffResult.summary.weight_changes_count === 'number'
                      ? ` · 权重 ${diffResult.summary.weight_changes_count}`
                      : ''}
                  </strong>
                </div>
                <div className="p-2 rounded bg-[var(--surface)] border border-emerald-500/40">
                  <div className="text-[11px] text-[var(--muted)]">可零 LLM 复用绑定</div>
                  <strong className="text-emerald-600 dark:text-emerald-400 tabular-nums">
                    {diffResult.summary.reusable_bindings_count} 个
                  </strong>
                </div>
                <div className="p-2 rounded bg-[var(--surface)] border border-amber-500/40">
                  <div className="text-[11px] text-[var(--muted)]">需增量补建对象</div>
                  <strong className="text-amber-600 dark:text-amber-300 tabular-nums">
                    {diffResult.summary.incremental_objects_needed_count} 个
                  </strong>
                </div>
              </div>
            </div>
          )}
          {error && <p className="quality-error"><AlertTriangle size={14} />{error}</p>}
          {result && (
            <div className={'domain-config-result ' + (result.passed ? 'domain-config-result-passed' : 'domain-config-result-blocked')}>
              <div className="domain-config-result-head">
                {result.passed ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
                <strong>{result.passed ? (result.saved ? '配置已保存' : '草稿校验通过') : '创建质量闸门未通过'}</strong>
                {result.saved && <span>{result.domain_id}</span>}
                {result.saved && result.matching_network_initialization?.status === 'failed' && <small className="quality-error">配置已保存，但新闻匹配网络初始化任务未能创建。</small>}
              </div>
              <div className="domain-config-metrics">
                {Object.entries(result.metrics ?? {}).filter(([key]) => metricLabels[key]).map(([key, value]) => (
                  <span key={key}><strong>{metricLabels[key]}</strong>{metricValue(key, value)}</span>
                ))}
              </div>
              {result.issues.length > 0 && (
                <div className="domain-config-issues">
                  {result.issues.map((issue, index) => (
                    <div key={`${issue.code}-${index}`}>
                      <strong>{issue.code}</strong>
                      <span>{issue.message}</span>
                      {issue.detail && <small>{issue.detail}</small>}
                    </div>
                  ))}
                </div>
              )}
              {result.passed && (
                <details className="domain-config-normalized">
                  <summary>查看规范化配置</summary>
                  <div className="domain-config-normalized-grid">
                    <pre>{result.normalized_domain_yaml}</pre>
                    <pre>{result.normalized_chain_json}</pre>
                  </div>
                </details>
              )}
            </div>
          )}
        </div>

        <div className="sp-col-7 domain-config-review-col" data-testid="domain-config-review-col">
          {effectiveDomainId && (
            <section className="domain-initialization-panel" aria-label="领域初始化验收进度">
              <div className="domain-initialization-head">
                <div>
                  <span className="domain-initialization-kicker">创建后流程</span>
                  <h3>初始化验收进度与身份审阅</h3>
                  <small>保存配置后需完成标准对象建图、数据覆盖、评分与匹配网络初始化。</small>
                </div>
                <button
                  type="button"
                  className="quiet-button"
                  onClick={refreshInitializationStatus}
                  disabled={initializationLoading}
                  title="刷新初始化验收进度"
                >
                  <RefreshCw size={14} />
                  {initializationLoading ? '读取中' : '刷新进度'}
                </button>
                <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text)] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    data-confirm-paid-llm="init"
                    checked={confirmPaidLlm}
                    onChange={(e) => setConfirmPaidLlm(e.target.checked)}
                  />
                  <span>确认付费 LLM</span>
                </label>
                <button
                  type="button"
                  className="primary-button"
                  onClick={startInitialization}
                  disabled={!confirmPaidLlm || initializationRunLoading || initializationLoading || ['queued', 'running'].includes(initializationRun?.status ?? '')}
                  title="执行当前领域的题材、评分、催化和信号初始化（需勾选确认付费 LLM）"
                >
                  <Play size={14} />
                  {initializationRunLoading ? '创建中' : '执行分析初始化'}
                </button>
              </div>
              {initializationError && <p className="quality-error"><AlertTriangle size={14} />{initializationError}</p>}
              {initializationStatus && (
                <>
                  <div className="domain-initialization-summary">
                    <strong>{initializationStatus.progress_pct}%</strong>
                    <span>{initializationStatus.completed_count} / {initializationStatus.total_count} 项已完成</span>
                    <span className={`domain-initialization-status domain-initialization-status-${initializationStatus.status}`}>
                      {initializationStatus.status === 'ready' ? '已就绪' : initializationStatus.status === 'blocked' ? '配置阻断' : '进行中'}
                    </span>
                  </div>
                  {initializationStatus.object_identity && (() => {
                    const oi = initializationStatus.object_identity;
                    const structural = oi.structural_nodes ?? 0;
                    const businessExpected = Math.max(0, oi.expected_nodes - structural);
                    return (
                      <small role="status">
                        标准对象身份：{oi.bound_nodes} / {businessExpected} 个业务节点已绑定
                        {structural > 0 ? `（另含 ${structural} 个结构分组无需绑定）` : ''}
                        {oi.pending_nodes > 0 ? ` · ${oi.pending_nodes} 个待处理` : ''}
                      </small>
                    );
                  })()}
                  <ObjectIdentityReview domainId={effectiveDomainId} onSubmitted={runId=>{
                    const scope=initializationScope.current;
                    refreshInitializationStatus();
                    if(runId)fetchSchedulerRun(runId).then(response=>{if(scope===initializationScope.current&&response.data)setInitializationRun(response.data);});
                  }}/>
                  <small role="status">新闻匹配网络：{initializationStatus.matching_network.status === 'ready' ? `已发布 · ${initializationStatus.matching_network.network_id}` : `未就绪 · ${initializationStatus.matching_network.error_code}`}</small>
                  <div className="domain-initialization-progress-track" aria-label="领域初始化验收进度">
                    <span style={{ width: `${Math.max(0, Math.min(100, initializationStatus.progress_pct))}%` }} />
                  </div>
                  <div className="domain-initialization-steps">
                    {initializationStatus.steps.map((step) => (
                      <div className={`domain-initialization-step domain-initialization-step-${step.status}`} key={step.key}>
                        {step.status === 'completed' ? <CheckCircle2 size={14} /> : step.status === 'partial' ? <Info size={14} /> : <AlertTriangle size={14} />}
                        <div>
                          <strong>{step.label}</strong>
                          <small>{step.detail}</small>
                        </div>
                      </div>
                    ))}
                  </div>
                  {initializationStatus.pending_steps.length > 0 && (
                    <p className="domain-initialization-pending">待完成：{initializationStatus.pending_steps.join('、')}</p>
                  )}
                  {(initializationStatus.deferred_steps?.length ?? 0) > 0 && (
                    <p className="domain-initialization-deferred"><Info size={14} />后置待办：{initializationStatus.deferred_steps?.join('、')}</p>
                  )}
                  <div className="domain-initialization-data-actions" data-panel="domain-qdc-coverage-card">
                    <div>
                      <strong>QDC 双库成分覆盖核验卡（只读）</strong>
                      <small>
                        {qdcCoverage
                          ? `日线覆盖 ${qdcCoverage.daily_covered_count}/${qdcCoverage.total_stocks}（${qdcCoverage.daily_coverage_pct.toFixed(1)}%，最新日 ${qdcCoverage.latest_trade_day || '-'}） · 财报覆盖 ${qdcCoverage.financial_covered_count}/${qdcCoverage.total_stocks}（${qdcCoverage.financial_coverage_pct.toFixed(1)}%，最新报告期 ${qdcCoverage.latest_report_period || '-'}）`
                          : '只读核验本地 qdc_market.sqlite 成分股日线与财报覆盖（0 写库、0 外部抓取）。'}
                      </small>
                      {qdcCoverage && (qdcCoverage.missing_daily.length > 0 || qdcCoverage.missing_financial.length > 0) && (
                        <small className="block mt-1" style={{ color: 'var(--gold)' }}>
                          {qdcCoverage.missing_daily.length > 0 ? `缺日线：${qdcCoverage.missing_daily.slice(0, 8).join('、')} ` : ''}
                          {qdcCoverage.missing_financial.length > 0 ? `缺财报：${qdcCoverage.missing_financial.slice(0, 8).join('、')}` : ''}
                        </small>
                      )}
                    </div>
                    <div className="domain-initialization-data-buttons">
                      <button
                        type="button"
                        className="quiet-button"
                        onClick={() => refreshQdcCoverage(effectiveDomainId)}
                        disabled={qdcCoverageLoading || !effectiveDomainId}
                      >
                        <RefreshCw size={14} className={qdcCoverageLoading ? 'animate-spin' : ''} />
                        {qdcCoverageLoading ? '核验中…' : '只读核验 QDC 覆盖'}
                      </button>
                    </div>
                  </div>
                </>
              )}
              {initializationRun && (() => {
                const progress = initializationRunProgress();
                return (
                  <div className="domain-initialization-run" aria-label="领域初始化任务进度">
                    <div>
                      <strong>初始化任务 {initializationRun.run_id.slice(0, 8)}</strong>
                      <span>{initializationRun.status === 'queued' ? '排队中' : initializationRun.status === 'running' ? '运行中' : initializationRun.status === 'succeeded' ? '已完成' : initializationRun.status === 'partial' ? '部分完成' : '失败'}</span>
                    </div>
                    {progress && <><small>{progress.percent}% · {progress.completed} / {progress.total} 个阶段{progress.current ? ` · 当前：${progress.current}` : ''}</small><div className="domain-initialization-progress-track"><span style={{ width: `${progress.percent}%` }} /></div></>}
                    {initializationRun.error_message && <small className="quality-error">{initializationRun.error_message}</small>}
                  </div>
                );
              })()}
            </section>
          )}
          <section className="domain-research-preferences" aria-label="结构化研究偏好">
            <div className="domain-wizard-chat-head">
              <div><span className="domain-wizard-chat-kicker">结构化配置</span><h3>先选择研究偏好</h3></div>
              <span className="domain-wizard-chat-hint">已选择内容会直接传给 LLM，不重复追问</span>
            </div>
            <div className="domain-preference-grid">
              <label><span>投资周期</span><select value={preferences.investment_horizon} onChange={(event) => { setPreferences((current) => ({ ...current, investment_horizon: event.target.value as DomainResearchPreferences['investment_horizon'] })); clearResult(); }}><option value="short">短期</option><option value="medium">中期</option><option value="long">长期</option><option value="mixed">混合</option></select></label>
              <label><span>跟踪模式</span><select value={preferences.tracking_mode} onChange={(event) => { setPreferences((current) => ({ ...current, tracking_mode: event.target.value as DomainResearchPreferences['tracking_mode'] })); clearResult(); }}><option value="event_driven">事件驱动</option><option value="trend">趋势跟踪</option><option value="mixed">混合</option></select></label>
              <label><span>市场范围</span><select value={preferences.market_scope} onChange={(event) => { setPreferences((current) => ({ ...current, market_scope: event.target.value as DomainResearchPreferences['market_scope'] })); clearResult(); }}><option value="a_share">A 股</option><option value="a_share_overseas">A 股 + 海外</option><option value="a_share_overseas_commodity_macro">A 股 + 海外 + 商品/宏观</option></select></label>
              <label><span>研究目的</span><select value={preferences.research_purpose} onChange={(event) => { setPreferences((current) => ({ ...current, research_purpose: event.target.value as DomainResearchPreferences['research_purpose'] })); clearResult(); }}><option value="theme_discovery">题材发现</option><option value="project_tracking">项目跟踪</option><option value="chain_analysis">产业链分析</option></select></label>
              <label><span>产业链范围</span><select value={preferences.chain_scope} onChange={(event) => { setPreferences((current) => ({ ...current, chain_scope: event.target.value as DomainResearchPreferences['chain_scope'] })); clearResult(); }}><option value="full_chain">完整产业链</option><option value="focus_chain">重点子链</option><option value="reverse_expansion">从异动向上下游扩展</option></select></label>
              <label><span>映射偏好</span><select value={preferences.mapping_preference} onChange={(event) => { setPreferences((current) => ({ ...current, mapping_preference: event.target.value as DomainResearchPreferences['mapping_preference'] })); clearResult(); }}><option value="a_share_first">A 股优先</option><option value="include_reference">保留海外/非 A 股参考</option></select></label>
            </div>
            <div className="domain-preference-checks"><span>关注因素</span>{Object.entries(FOCUS_FACTOR_LABELS).map(([key, label]) => <label key={key}><input type="checkbox" checked={preferences.focus_factors.includes(key)} onChange={(event) => { setPreferences((current) => ({ ...current, focus_factors: event.target.checked ? [...current.focus_factors, key] : current.focus_factors.filter((item) => item !== key) })); clearResult(); }} />{label}</label>)}</div>
            <div className="domain-preference-days"><span>关注周期</span>{HORIZON_OPTIONS.map((day) => <label key={day}><input type="checkbox" checked={preferences.horizon_days.includes(day)} onChange={(event) => { setPreferences((current) => ({ ...current, horizon_days: event.target.checked ? [...current.horizon_days, day].sort((a, b) => a - b) : current.horizon_days.filter((item) => item !== day) })); clearResult(); }} />T+{day}</label>)}</div>
            {mode === 'reverse_discovery' && (
              <div className="domain-preference-confirm">
                <div><strong>偏好已配置，下一步生成领域草稿</strong><small>当前候选已经确定研究对象，点击后直接生成，不需要再次描述板块或领域。</small></div>
                <button type="button" className="primary-button" onClick={confirmReversePreferences} disabled={wizardBusy || !domainId.trim()}>
                  <Sparkles size={15} />
                  {wizardBusy ? '生成中' : domainYaml ? '按当前偏好重新生成' : '确认偏好并生成草稿'}
                </button>
              </div>
            )}
          </section>
          <section className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/30 p-3 space-y-2" data-testid="eastmoney-seed-stocks-panel">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <strong className="text-xs text-[var(--text)]">参考东财板块成分池（选 1–3 个板块辅助建域）</strong>
                <div className="text-[11px] text-[var(--muted)]">
                  ADR-02 声明：东财板块成分为部分已观测集合（expected_member_count=NULL, member_ranking_ready=False），仅作建域参考池。
                </div>
              </div>
              {seedStocksData && seedStocksData.stocks.length > 0 && (
                <button
                  type="button"
                  className="quiet-button text-xs"
                  data-action="inject-eastmoney-seeds"
                  onClick={injectSeedsIntoWizard}
                >
                  一键注入向导约束上下文（{seedStocksData.stock_count} 只）
                </button>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={boardSearch}
                onChange={(e) => setBoardSearch(e.target.value)}
                placeholder="筛选东财板块代码或名称（如 算力 / BK0）…"
                className="px-2.5 py-1 text-xs rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--text)] min-w-[200px]"
              />
              <span className="text-[11px] text-[var(--muted)]">
                已选 {selectedBoardCodes.length}/3：{selectedBoardCodes.join('、') || '未选择'}
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto">
              {eastmoneyBoards
                .filter((b) => {
                  const q = boardSearch.trim().toLowerCase();
                  return !q || b.board_code.toLowerCase().includes(q) || b.name.toLowerCase().includes(q);
                })
                .slice(0, 30)
                .map((b) => {
                  const active = selectedBoardCodes.includes(b.board_code);
                  return (
                    <button
                      key={b.board_code}
                      type="button"
                      data-eastmoney-board={b.board_code}
                      onClick={() => toggleBoardCode(b.board_code)}
                      className={`px-2 py-0.5 rounded-full text-[11px] border transition-colors ${
                        active
                          ? 'border-[var(--accent)] bg-[var(--accent)] text-white'
                          : 'border-[var(--border)] bg-[var(--surface)] text-[var(--text)] hover:border-[var(--accent)]'
                      }`}
                    >
                      {b.name} ({b.board_code})
                    </button>
                  );
                })}
            </div>
            {seedStocksLoading && <div className="text-xs text-[var(--muted)]">读取东财成分股并经 QDC 核验中…</div>}
            {seedStocksError && <div className="text-xs text-rose-500">{seedStocksError}</div>}
            {seedStocksData && seedStocksData.stocks.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1 border-t border-[var(--border)]/60">
                {seedStocksData.stocks.slice(0, 18).map((s) => (
                  <span
                    key={s.code6}
                    className="px-2 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] text-[11px]"
                  >
                    {s.stock_name || s.code6} ({s.code6})
                    {s.pct_1d !== null ? ` ${s.pct_1d > 0 ? '+' : ''}${s.pct_1d.toFixed(1)}%` : ''}
                  </span>
                ))}
              </div>
            )}
          </section>
          <section className="domain-wizard-chat" aria-labelledby="domain-wizard-chat-title">
            <div className="domain-wizard-chat-head">
              <div>
                <span className="domain-wizard-chat-kicker">配置向导</span>
                <h3 id="domain-wizard-chat-title"><Bot size={16} /> {mode === 'reverse_discovery' ? '候选领域生成协同' : '与 LLM 讨论领域边界'}</h3>
              </div>
              <span className="domain-wizard-chat-hint">多轮上下文保留在当前页面</span>
            </div>
            <div className="domain-wizard-messages" aria-live="polite">
              {wizardMessages.map((message, index) => (
                <div className={`domain-wizard-message ${message.role}`} key={`${message.role}-${index}`}>
                  <span className="domain-wizard-message-role">{message.role === 'assistant' ? 'LLM' : '你'}</span>
                  <div>{message.content}</div>
                </div>
              ))}
              {wizardBusy && <div className="domain-wizard-message assistant"><span className="domain-wizard-message-role">LLM</span><div>正在整理当前对话…</div></div>}
            </div>
            {wizardSeedNotice && (
              <div
                data-banner="wizard-seed-prefill"
                className="rounded-lg border px-3 py-2 text-xs mb-2"
                style={{
                  background: 'var(--accent-soft)',
                  borderColor: 'var(--accent)',
                  color: 'var(--accent)',
                }}
              >
                {wizardSeedNotice}
              </div>
            )}
            <form className="domain-wizard-chat-form" onSubmit={(event) => { event.preventDefault(); void sendWizardMessage(wizardInput); }}>
              <textarea
                value={wizardInput}
                onChange={(event) => setWizardInput(event.target.value)}
                onKeyDown={(event) => {
                  if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                    event.preventDefault();
                    void sendWizardMessage(wizardInput);
                  }
                }}
                placeholder={mode === 'reverse_discovery'
                  ? '可选补充：例如希望扩大上下游范围，或优先核验某个产业链环节。'
                  : '例如：我想研究电网设备，重点关注海外投资、设备景气和政策催化。'}
                disabled={wizardBusy}
              />
              <div className="domain-wizard-chat-actions">
                <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text)] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    data-confirm-paid-llm="wizard"
                    checked={confirmPaidLlm}
                    onChange={(e) => setConfirmPaidLlm(e.target.checked)}
                  />
                  <span>确认触发付费 LLM（DeepSeek 官方槽位）</span>
                </label>
                <button type="submit" className="primary-button" data-action="wizard-send" disabled={!confirmPaidLlm || wizardBusy || !wizardInput.trim()}>
                  <Send size={15} />
                  {wizardBusy ? '处理中' : '发送给 LLM'}
                </button>
                {mode === 'direct' && <button
                  type="button"
                  className="quiet-button"
                  onClick={() => void sendWizardMessage('基于当前对话，信息已经足够，请直接生成完整的领域 YAML 和产业链 JSON 草稿。')}
                  disabled={!confirmPaidLlm || wizardBusy || wizardMessages.length < 2}
                >
                  <Sparkles size={15} />
                  生成配置草稿
                </button>}
                {chainRepairRequired && (
                  <button
                    type="button"
                    className="quiet-button domain-wizard-chain-repair"
                    onClick={() => void sendWizardMessage(chainReferenceNeedsRepair
                      ? `当前领域草稿的产业链引用不正确。请从当前 YAML 读取准确的领域 ID（当前输入为 ${domainId || '未填写'}），然后同时输出一份完整、合法的领域 YAML 和一份标准产业链 JSON。YAML 的 chains 必须且只能引用 chains/{领域ID}.json；JSON 的 chain_id 必须与 domain.id 完全一致。产业链 JSON 的 layers 必须是层级对象数组，每项包含整数 layer、name、nodes，节点只能放在对应 nodes 数组中，禁止扁平节点数组、顶层 nodes、tool_call、Python 或解释；layer 0 一个根节点，layer 1 至少 5 个子产业链，layer 2 及更深至少 20 个细分环节。mapping_scope 为 a_share 的节点使用嵌套 stocks.a_share 公司名数组与 a_share_tickers 六位代码数组，参考节点使用标准参考证据字段。只输出两个代码块。`
                      : `当前领域 YAML 已生成，但产业链 JSON 未通过正式质量闸门。请从当前 YAML 读取准确的领域 ID（当前输入为 ${domainId || '未填写'}），只输出一份完整、合法的标准产业链 JSON，不要输出 YAML、解释、注释、tool_call 或 Python。必须使用 chain_id 与领域 ID 完全一致；layers 必须是包含 layer、name、nodes 的层级对象数组，节点只能放在 nodes 中；layer 0 一个根节点，layer 1 至少 5 个子产业链，layer 2 及更深节点至少 20 个；至少 15 个唯一六位 A 股代码；至少 70% 的 layer 2 及更深节点提供数值型 supply_data.supply_gap_pct、expansion_cycle_months、price_change_6m。mapping_scope 为 a_share 的节点必须提供等长公司名与代码数组；overseas_reference 必须提供 international_mapping 或 stocks.overseas；non_a_share_reference 必须提供 key_suppliers 或 stocks.non_a_share，参考节点不得填写 A 股映射。只输出一个 JSON 代码块。`
                    )}
                    disabled={wizardBusy}
                  >
                    <Sparkles size={15} />
                    {chainJson ? '重新生成标准产业链 JSON' : '补全标准产业链 JSON'}
                  </button>
                )}
                {wizardCaption && <small>{wizardCaption}</small>}
              </div>
            </form>
            {wizardError && <p className="quality-error"><AlertTriangle size={14} />{wizardError}</p>}
            {wizardDraftNotice && <p className="domain-wizard-draft-notice">{wizardDraftNotice}</p>}
          </section>
        </div>
      </div>
    </section>
  );
}
