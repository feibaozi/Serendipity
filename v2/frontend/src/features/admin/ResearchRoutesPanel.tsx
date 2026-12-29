import { useCallback, useEffect, useState } from 'react';
import { ArrowRight, GitBranch, Lightbulb, RotateCcw, Save } from 'lucide-react';
import {
  fetchLlmProfiles,
  readWorkflowRoutes,
  updateLlmTaskRouting,
  type LlmProfileItem,
  type LlmProfilesPayload,
  type LlmRecommendedHint,
  type WorkflowRoutes,
} from '../../api/client';
import { LlmSlotHealthCard } from '../../components/admin/LlmSlotHealthCard';
import { toast } from '../../components/ui';
import './workflowRoutes.css';

type Node = { title: string; detail?: string; task?: string };
type Lane = { title: string; from?: string; nodes: Node[] };
type Workflow = { title: string; lanes: Lane[] };

const workflows: Workflow[] = [
  {
    title: '新闻处理',
    lanes: [
      {
        title: '每日新闻',
        nodes: [
          { title: '采集与去重', detail: '按水位拉取，合并同源重复' },
          { title: '事件解析', task: 'source' },
          { title: '多通道召回', detail: '词法、向量与图谱索引' },
          { title: '图谱筛选', detail: '入口、横向、纵向、个股终点', task: 'screening' },
          { title: '文章轻导航', task: 'navigation' },
          { title: '研究页展示', detail: '展示关联与待研究结果' },
        ],
      },
      {
        title: '宏观分支',
        from: '事件解析 → 研究页展示',
        nodes: [
          { title: '宏观资格', task: 'eligibility' },
          { title: '宏观共享解释', task: 'shared' },
        ],
      },
      {
        title: '用户主动发起',
        from: '研究页展示',
        nodes: [
          { title: '按需精读', task: 'research' },
          { title: '知识变更集', detail: '预览后由用户采纳' },
        ],
      },
    ],
  },
  {
    title: '领域与图谱建设',
    lanes: [
      {
        title: '领域与对象建设',
        nodes: [
          { title: '对话生成领域与产业链', task: 'L0a_domain_wizard' },
          { title: '身份消歧', task: 'object_identity_resolve_v1' },
          { title: '对象画像', task: 'object_profile_extract_v1' },
          { title: '对象简卡', task: 'card' },
          { title: '关系提案', task: 'object_relation_proposal_v1' },
          { title: '边角色补标 (rev=4)', task: 'object_edge_role_classify_v1' },
          { title: '发布与索引', detail: '验证绑定、出处和画像版本' },
        ],
      },
      {
        title: '按需协作与预览',
        nodes: [
          { title: '市场发现配置协作', task: 'L0a_domain_wizard' },
          { title: '题材预览问答', task: 'L0b_preview_chat' },
        ],
      },
    ],
  },
  {
    title: '研究与知识',
    lanes: [
      {
        title: '研究结果',
        nodes: [
          { title: '已保存研究事实', detail: '读取事件、归因和收益记录' },
          { title: '研究事件报告', task: 'L5_research_event_report' },
        ],
      },
      {
        title: '简报阅读',
        nodes: [
          { title: '每日简报', detail: '程序组织结构化数据' },
          { title: '简报点评', task: 'L5_daily_brief_comment' },
        ],
      },
      {
        title: '综合研究',
        nodes: [
          { title: '研究综合', task: 'research_synthesis_v1' },
          { title: '知识变更集', detail: '预览后由用户采纳' },
        ],
      },
      {
        title: '证据整理',
        nodes: [
          { title: '影响机制解释', task: 'impact_mechanism_v1' },
          { title: '知识摘要提案', task: 'knowledge_patch_v1' },
        ],
      },
      {
        title: '系统诊断',
        nodes: [{ title: '异常证据复核', task: 'L1_exception_evidence_review' }],
      },
      {
        title: '数据源探针',
        nodes: [{ title: '模型 JSON 连通测试', task: 'L0b_v2_data_source_audit_smoke' }],
      },
    ],
  },
  {
    title: '量化与实验',
    lanes: [
      {
        title: '量化工作坊 AI 副驾',
        nodes: [
          { title: '量化数据与回测事实', detail: '只读 QDC 行情与因子指标' },
          {
            title: 'AI 副驾四件套',
            detail: 'Paper-to-Factor / 投委会诊断 / Alpha-Evolve / BL 草案',
            task: 'quant_copilot',
          },
        ],
      },
      {
        title: '单 Agent 量化实验室',
        nodes: [
          { title: '研究需求与审批闸门', detail: '人工审阅计划后启动隔离沙盒' },
          {
            title: '单 Agent 规划与实验',
            detail: '.venv 隔离桥接 · 共享本机 DPAPI 凭证池',
            task: 'single_agent_lab',
          },
        ],
      },
    ],
  },
];

const modelNames: Record<string, string> = {
  'qwen3.7-flash': 'Qwen3.7-Flash',
  'deepseek-flash': 'DeepSeek Flash',
  'ark-deepseek': 'DeepSeek（方舟）',
  'glm-4.7-flash': 'GLM-4.7-Flash',
};
const modelName = (id: string) => modelNames[id] || id;

type NodeDraft = {
  profile_id: string | null;
  backup_profile_id: string | null;
};

function formatProfileOption(p: LlmProfileItem): string {
  const thinkLabel = p.thinking_enabled ? '思考开' : '思考关';
  const ctxK = Math.round((p.context_window || 65536) / 1024);
  return `${p.name} (${p.model_name} · ${thinkLabel} · 输出${p.max_tokens} · 窗口${ctxK}K)`;
}

export function ResearchRoutesPanel() {
  const [data, setData] = useState<WorkflowRoutes | null>(null);
  const [store, setStore] = useState<LlmProfilesPayload | null>(null);
  const [drafts, setDrafts] = useState<Record<string, NodeDraft>>({});
  const [openHints, setOpenHints] = useState<Record<string, boolean>>({});
  const [tab, setTab] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [savedNotice, setSavedNotice] = useState('');

  const loadProfiles = useCallback(() => {
    fetchLlmProfiles()
      .then((res) => setStore(res))
      .catch(() => {});
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([readWorkflowRoutes(), fetchLlmProfiles()])
      .then(([routesData, profilesData]) => {
        if (!active) return;
        setData(routesData);
        setStore(profilesData);
      })
      .catch((reason) => {
        if (active) setError(String(reason));
      });
    return () => {
      active = false;
    };
  }, []);

  const profiles = store?.profiles ?? [];
  const savedRoutes = store?.task_routes ?? {};
  const recommendedHints: Record<string, LlmRecommendedHint> =
    data?.recommended_hints ?? store?.recommended_hints ?? {};

  const getSavedBinding = (taskId: string): NodeDraft => {
    const entry = savedRoutes[taskId];
    return {
      profile_id: entry?.profile_id ?? null,
      backup_profile_id: entry?.backup_profile_id ?? null,
    };
  };

  const getEffectiveBinding = (taskId: string): NodeDraft => {
    return drafts[taskId] ?? getSavedBinding(taskId);
  };

  const updateDraft = (taskId: string, patch: Partial<NodeDraft>) => {
    setSavedNotice('');
    setDrafts((prev) => {
      const saved = getSavedBinding(taskId);
      const current = prev[taskId] ?? saved;
      const next: NodeDraft = {
        profile_id: patch.profile_id !== undefined ? patch.profile_id : current.profile_id,
        backup_profile_id:
          patch.backup_profile_id !== undefined ? patch.backup_profile_id : current.backup_profile_id,
      };
      if (next.backup_profile_id && next.backup_profile_id === next.profile_id) {
        next.backup_profile_id = null;
      }
      const copy = { ...prev };
      if (next.profile_id === saved.profile_id && next.backup_profile_id === saved.backup_profile_id) {
        delete copy[taskId];
      } else {
        copy[taskId] = next;
      }
      return copy;
    });
  };

  const toggleHint = (nodeKey: string) => {
    setOpenHints((prev) => ({ ...prev, [nodeKey]: !prev[nodeKey] }));
  };

  const dirtyKeys = Object.keys(drafts);
  const dirty = dirtyKeys.length > 0;

  async function handleSave(event: React.FormEvent) {
    event.preventDefault();
    if (!dirty || saving) return;
    setSaving(true);
    setError('');
    try {
      let latestStore = store;
      for (const taskId of dirtyKeys) {
        const cfg = drafts[taskId];
        const res = await updateLlmTaskRouting(taskId, {
          profile_id: cfg.profile_id,
          backup_profile_id: cfg.backup_profile_id,
          fallback_enabled: Boolean(cfg.backup_profile_id),
        });
        latestStore = res.store;
      }
      if (latestStore) {
        setStore(latestStore);
      }
      setDrafts({});
      const msg = `已热更新 ${dirtyKeys.length} 个节点的凭证绑定（无需重启）`;
      setSavedNotice(msg);
      toast.success(msg);
    } catch (reason) {
      const msg = reason instanceof Error ? reason.message : String(reason);
      setError(msg);
      toast.error(`保存失败：${msg}`);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="route-workspace" aria-labelledby="route-heading">
      <h3 id="route-heading">任务路由与槽位体检</h3>
      <LlmSlotHealthCard onProfilesChanged={loadProfiles} />
      <nav className="route-tabs" aria-label="工作流">
        {workflows.map((flow, i) => (
          <button
            key={flow.title}
            type="button"
            aria-pressed={tab === i}
            onClick={() => setTab(i)}
          >
            {flow.title}
          </button>
        ))}
      </nav>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">正在读取任务路由…</p>}
      {data && (
        <form onSubmit={handleSave}>
          <div className="route-catalog-status">
            <small>
              生效优先级：节点主凭证 &gt; 节点备用凭证（仅 402/429 自动切换）&gt; 厂商活跃凭证 &gt; .env 兜底
            </small>
            <small>执行记录：{data.execution_source}</small>
          </div>
          {workflows[tab].lanes.map((lane) => (
            <section key={lane.title} className="route-lane" aria-label={lane.title}>
              <header>
                <h4>{lane.title}</h4>
                {lane.from && (
                  <small>
                    <GitBranch size={14} />
                    {lane.from}
                  </small>
                )}
              </header>
              <ol className="route-flow">
                {lane.nodes.map((node, i) => {
                  const taskId = node.task;
                  const task = taskId ? data.tasks[taskId] : undefined;
                  const option = task?.options.find((item) => item.id === task.current);
                  const binding = taskId ? getEffectiveBinding(taskId) : null;
                  const isNodeDirty = Boolean(taskId && drafts[taskId]);
                  const hint = taskId ? recommendedHints[taskId] : undefined;
                  const hintKey = `${lane.title}:${node.title}`;
                  const hintOpen = Boolean(openHints[hintKey]);

                  return (
                    <li
                      key={`${lane.title}-${node.title}`}
                      className={taskId ? 'route-node route-node-model' : 'route-node'}
                    >
                      {i > 0 && <ArrowRight className="route-arrow" size={15} aria-hidden="true" />}
                      <div className="route-node-head">
                        <h5>{node.title}</h5>
                        {hint && (
                          <button
                            type="button"
                            className="route-hint-btn"
                            aria-expanded={hintOpen}
                            title="查看历史实验推荐配置"
                            onClick={() => toggleHint(hintKey)}
                          >
                            <Lightbulb size={11} />
                            <span>推荐</span>
                          </button>
                        )}
                      </div>
                      {node.detail && <small>{node.detail}</small>}
                      {hint && hintOpen && (
                        <div className="route-hint-box" role="note">
                          <div>
                            <strong>推荐模型：</strong>
                            {hint.model}
                          </div>
                          <div>
                            <strong>推荐模式：</strong>
                            {hint.mode}
                          </div>
                          <div className="route-hint-reason">{hint.reason}</div>
                        </div>
                      )}
                      {taskId && binding && (
                        <>
                          <label>
                            <span>主凭证</span>
                            <select
                              aria-label={`${node.title}主凭证`}
                              value={binding.profile_id ?? ''}
                              disabled={saving}
                              onChange={(e) =>
                                updateDraft(taskId, { profile_id: e.target.value || null })
                              }
                            >
                              <option value="">默认（活跃凭证 / .env 兜底）</option>
                              {profiles.map((p) => (
                                <option key={p.profile_id} value={p.profile_id}>
                                  {formatProfileOption(p)}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            <span>备用凭证（402/429 切换）</span>
                            <select
                              aria-label={`${node.title}备用凭证`}
                              value={binding.backup_profile_id ?? ''}
                              disabled={saving}
                              onChange={(e) =>
                                updateDraft(taskId, { backup_profile_id: e.target.value || null })
                              }
                            >
                              <option value="">无备用（不自动切换）</option>
                              {profiles
                                .filter((p) => p.profile_id !== binding.profile_id)
                                .map((p) => (
                                  <option key={p.profile_id} value={p.profile_id}>
                                    {formatProfileOption(p)}
                                  </option>
                                ))}
                            </select>
                          </label>
                          {isNodeDirty && <small className="route-draft">未保存变更</small>}
                          {task && option && (
                            <details>
                              <summary>路线元信息</summary>
                              <dl className="route-metadata">
                                <dt>任务 ID</dt>
                                <dd>{taskId}</dd>
                                <dt>默认兜底模型</dt>
                                <dd>{modelName(option.model)}</dd>
                                <dt>配置归属</dt>
                                <dd>{task.config_source}</dd>
                                <dt>生效范围</dt>
                                <dd>{task.execution_scope}</dd>
                                <dt>契约</dt>
                                <dd>{option.contract}</dd>
                                <dt>渠道规则</dt>
                                <dd>{option.provider_policy}</dd>
                                <dt>依据</dt>
                                <dd>{option.validation_ref}</dd>
                                {option.route_order && (
                                  <>
                                    <dt>兜底优先顺序</dt>
                                    <dd>
                                      {option.route_order.length
                                        ? option.route_order.map(modelName).join(' → ')
                                        : '未登记'}
                                    </dd>
                                  </>
                                )}
                              </dl>
                            </details>
                          )}
                        </>
                      )}
                    </li>
                  );
                })}
              </ol>
            </section>
          ))}
          <footer className="action-row route-actions">
            <button className="quiet-button" type="submit" disabled={!dirty || saving}>
              <Save size={15} />
              {saving ? '保存中…' : `保存节点凭证${dirty ? ` (${dirtyKeys.length})` : ''}`}
            </button>
            {dirty && (
              <button
                className="quiet-button"
                type="button"
                disabled={saving}
                onClick={() => setDrafts({})}
              >
                <RotateCcw size={15} />
                撤销修改
              </button>
            )}
            <small role="status">
              {dirty
                ? `有 ${dirtyKeys.length} 个节点的凭证绑定尚未保存`
                : savedNotice || '所有 LLM 节点均支持在上方凭证池新增密钥后直接热切换'}
            </small>
          </footer>
        </form>
      )}
    </section>
  );
}
