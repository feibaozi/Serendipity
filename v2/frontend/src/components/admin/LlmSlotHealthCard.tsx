import { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Edit3,
  KeyRound,
  Lock,
  Plus,
  Power,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Trash2,
  X,
} from 'lucide-react';
import {
  activateLlmProfile,
  createLlmProfile,
  deleteLlmProfile,
  fetchLlmProfiles,
  fetchLlmSlotHealth,
  testLlmProfileConnection,
  updateLlmProfile,
  updateLlmTaskRouting,
  type LlmProfileItem,
  type LlmProfilesPayload,
  type LlmProviderKey,
  type LlmSlotHealthData,
  type LlmSlotHealthItem,
} from '../../api/client';
import { MagicCard, toast } from '../ui';

const statusMeta: Record<
  LlmSlotHealthItem['health_status'],
  { label: string; color: string; bg: string; isAlert?: boolean }
> = {
  healthy: { label: '健康', color: 'var(--down)', bg: 'rgba(16, 185, 129, 0.14)' },
  quota_exhausted_402: { label: '余额不足 (402)', color: 'var(--up)', bg: 'rgba(239, 68, 68, 0.14)', isAlert: true },
  auth_forbidden_403: { label: '权限拒绝 (403)', color: 'var(--up)', bg: 'rgba(239, 68, 68, 0.14)', isAlert: true },
  rate_limited_429: { label: '触发限流 (429)', color: 'var(--gold)', bg: 'var(--gold-bg)', isAlert: true },
  error: { label: '最近调用报错', color: 'var(--up)', bg: 'rgba(239, 68, 68, 0.14)', isAlert: true },
  unverified: { label: '未核实 / 静默', color: 'var(--fg-muted)', bg: 'var(--surface-2)' },
};

const PROVIDER_LABELS: Record<LlmProviderKey, string> = {
  deepseek: 'DeepSeek 官方',
  qwen: '阿里百炼 Qwen',
  volcengine_ark: '火山方舟 Ark',
  zhipu: '智谱 GLM',
  custom: '自定义 OpenAI 兼容',
};

type SwitchTab = 'profiles' | 'routing' | 'health';

interface ProfileFormState {
  editingId: string | null;
  name: string;
  provider: LlmProviderKey;
  base_url: string;
  model_name: string;
  api_key: string;
  thinking_enabled: boolean;
  max_tokens: number;
  activate: boolean;
  notes: string;
}

const DEFAULT_FORM: ProfileFormState = {
  editingId: null,
  name: 'DeepSeek 官方主力',
  provider: 'deepseek',
  base_url: 'https://api.deepseek.com/v1',
  model_name: 'deepseek-chat',
  api_key: '',
  thinking_enabled: true,
  max_tokens: 32768,
  activate: true,
  notes: '',
};

export function LlmSlotHealthCard() {
  const [tab, setTab] = useState<SwitchTab>('profiles');
  const [data, setData] = useState<LlmSlotHealthData | null>(null);
  const [store, setStore] = useState<LlmProfilesPayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<ProfileFormState>(DEFAULT_FORM);
  const [saving, setSaving] = useState(false);

  const loadAll = () => {
    setLoading(true);
    setError(null);
    Promise.all([fetchLlmSlotHealth(), fetchLlmProfiles()])
      .then(([healthData, profileData]) => {
        setData(healthData);
        setStore(profileData);
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadAll();
  }, []);

  const applyPreset = (provider: LlmProviderKey) => {
    const preset = store?.presets.find((p) => p.provider === provider);
    setForm((prev) => ({
      ...prev,
      provider,
      name: prev.editingId ? prev.name : `${preset?.label || provider} 配置`,
      base_url: preset?.default_base_url || prev.base_url,
      model_name: preset?.default_model || prev.model_name,
      thinking_enabled: preset ? preset.default_thinking : prev.thinking_enabled,
      max_tokens: preset ? preset.default_max_tokens : prev.max_tokens,
    }));
  };

  const openCreateForm = () => {
    setForm(DEFAULT_FORM);
    setShowForm(true);
  };

  const openEditForm = (item: LlmProfileItem) => {
    setForm({
      editingId: item.profile_id,
      name: item.name,
      provider: item.provider,
      base_url: item.base_url,
      model_name: item.model_name,
      api_key: '',
      thinking_enabled: item.thinking_enabled,
      max_tokens: item.max_tokens,
      activate: item.is_active,
      notes: item.notes,
    });
    setShowForm(true);
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving) return;
    setSaving(true);
    try {
      if (form.editingId) {
        const res = await updateLlmProfile(form.editingId, {
          name: form.name,
          provider: form.provider,
          base_url: form.base_url,
          model_name: form.model_name,
          api_key: form.api_key.trim() ? form.api_key.trim() : undefined,
          thinking_enabled: form.thinking_enabled,
          max_tokens: Number(form.max_tokens) || 16384,
          notes: form.notes,
        });
        setStore(res.store);
        toast.success(`已更新凭证配置：${form.name}（热生效，无需重启）`);
      } else {
        const res = await createLlmProfile({
          name: form.name,
          provider: form.provider,
          base_url: form.base_url,
          model_name: form.model_name,
          api_key: form.api_key.trim(),
          thinking_enabled: form.thinking_enabled,
          max_tokens: Number(form.max_tokens) || 16384,
          activate: form.activate,
          notes: form.notes,
        });
        setStore(res.store);
        toast.success(`已加密保存凭证：${form.name}（DPAPI 本地加密 · 热生效）`);
      }
      setShowForm(false);
      setForm(DEFAULT_FORM);
      fetchLlmSlotHealth().then(setData).catch(() => {});
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleActivate = async (item: LlmProfileItem) => {
    setBusyId(item.profile_id);
    try {
      const res = await activateLlmProfile(item.profile_id);
      setStore(res.store);
      toast.success(`已切换 ${PROVIDER_LABELS[item.provider]} 活跃槽位 → ${item.name}`);
      fetchLlmSlotHealth().then(setData).catch(() => {});
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (item: LlmProfileItem) => {
    if (!window.confirm(`确认删除凭证「${item.name}」？删除后该厂商将自动回落使用 .env 兜底配置。`)) {
      return;
    }
    setBusyId(item.profile_id);
    try {
      const res = await deleteLlmProfile(item.profile_id);
      setStore(res.store);
      toast.info(`已删除凭证：${item.name}`);
      fetchLlmSlotHealth().then(setData).catch(() => {});
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const handleTest = async (item: LlmProfileItem) => {
    if (!window.confirm(`确认消耗极小额 Token（max_tokens=16）对「${item.name}」发起一次连通性探测？`)) {
      return;
    }
    setBusyId(item.profile_id);
    try {
      const res = await testLlmProfileConnection(item.profile_id, true);
      if (res.ok) {
        toast.success(`${item.name} 连通正常（${res.latency_ms}ms · ${res.model_name}）`);
      } else {
        toast.error(`${item.name} 探测异常：${res.message}`);
      }
      fetchLlmSlotHealth().then(setData).catch(() => {});
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const handleBindTaskRoute = async (taskId: string, profileId: string) => {
    setBusyId(taskId);
    try {
      const res = await updateLlmTaskRouting(taskId, {
        profile_id: profileId || null,
        fallback_enabled: false,
      });
      setStore(res.store);
      toast.success(
        profileId
          ? `任务 ${taskId} 已热切换至所选 UI 凭证`
          : `任务 ${taskId} 已恢复默认路由（活跃槽位 / .env 兜底）`,
      );
      fetchLlmSlotHealth().then(setData).catch(() => {});
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const hasAlerts = (data?.slots ?? []).some((s) => statusMeta[s.health_status]?.isAlert);
  const profiles = store?.profiles ?? [];

  return (
    <MagicCard className="rounded-2xl p-4 space-y-3 mb-4" data-panel="llm-slot-health-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <KeyRound size={16} style={{ color: 'var(--accent)' }} />
          <strong className="text-sm" style={{ color: 'var(--fg-primary)' }}>
            LLM 凭证切换与任务路由中心（CC Switch 模式 · DPAPI 本地加密）
          </strong>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex rounded-xl p-0.5 border text-xs"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
          >
            {(
              [
                { id: 'profiles', label: `凭证池 (${profiles.length})` },
                { id: 'routing', label: '任务路由热切换' },
                { id: 'health', label: '槽位体检 (.env 兜底)' },
              ] as Array<{ id: SwitchTab; label: string }>
            ).map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className="px-2.5 py-1 rounded-lg font-semibold cursor-pointer transition"
                style={{
                  background: tab === t.id ? 'var(--accent-soft)' : 'transparent',
                  color: tab === t.id ? 'var(--accent)' : 'var(--fg-secondary)',
                }}
              >
                {t.label}
              </button>
            ))}
          </div>

          <button type="button" className="quiet-button compact" onClick={openCreateForm} data-testid="llm-add-profile-btn">
            <Plus size={13} />
            <span>新增凭证</span>
          </button>

          <button type="button" className="quiet-button compact" disabled={loading} onClick={loadAll}>
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            <span>刷新</span>
          </button>
        </div>
      </div>

      {error && (
        <p className="text-xs m-0" style={{ color: 'var(--up)' }} role="alert">
          读取 LLM 中心数据失败：{error}
        </p>
      )}

      {/* Create / Edit Profile Inline Drawer Form */}
      {showForm && (
        <form
          onSubmit={handleSaveProfile}
          className="rounded-2xl border p-4 space-y-3"
          style={{ background: 'var(--surface-2)', borderColor: 'var(--border-strong)' }}
          data-testid="llm-profile-form"
        >
          <div className="flex items-center justify-between">
            <strong className="text-xs flex items-center gap-1.5" style={{ color: 'var(--fg-primary)' }}>
              <Lock size={13} style={{ color: 'var(--accent)' }} />
              {form.editingId ? '编辑 LLM 凭证配置（Key 留空则保持原加密密钥不变）' : '新增 LLM 凭证配置（仅写不回显 · 本机 DPAPI 加密）'}
            </strong>
            <button
              type="button"
              className="quiet-button compact"
              onClick={() => setShowForm(false)}
              aria-label="关闭表单"
            >
              <X size={13} />
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
            <label className="space-y-1">
              <span style={{ color: 'var(--fg-muted)' }}>供应商模板</span>
              <select
                value={form.provider}
                onChange={(e) => applyPreset(e.target.value as LlmProviderKey)}
                className="w-full rounded-lg border px-2.5 py-1.5"
                style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              >
                {(Object.keys(PROVIDER_LABELS) as LlmProviderKey[]).map((prov) => (
                  <option key={prov} value={prov}>
                    {PROVIDER_LABELS[prov]}
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span style={{ color: 'var(--fg-muted)' }}>配置名称</span>
              <input
                type="text"
                required
                value={form.name}
                onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                placeholder="例如：DeepSeek 官方主力"
                className="w-full rounded-lg border px-2.5 py-1.5"
                style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </label>

            <label className="space-y-1">
              <span style={{ color: 'var(--fg-muted)' }}>模型名称 (Model)</span>
              <input
                type="text"
                required
                value={form.model_name}
                onChange={(e) => setForm((p) => ({ ...p, model_name: e.target.value }))}
                placeholder="deepseek-chat / qwen-plus"
                className="w-full rounded-lg border px-2.5 py-1.5 font-mono"
                style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </label>

            <label className="space-y-1 sm:col-span-2">
              <span style={{ color: 'var(--fg-muted)' }}>Base URL (OpenAI 兼容接口地址)</span>
              <input
                type="url"
                required
                value={form.base_url}
                onChange={(e) => setForm((p) => ({ ...p, base_url: e.target.value }))}
                placeholder="https://api.deepseek.com/v1"
                className="w-full rounded-lg border px-2.5 py-1.5 font-mono"
                style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </label>

            <label className="space-y-1">
              <span style={{ color: 'var(--fg-muted)' }}>
                API Key {form.editingId ? '（留空不改）' : '（必填 · 加密落盘）'}
              </span>
              <input
                type="password"
                required={!form.editingId}
                autoComplete="new-password"
                value={form.api_key}
                onChange={(e) => setForm((p) => ({ ...p, api_key: e.target.value }))}
                placeholder={form.editingId ? '••••••••（留空保持不变）' : 'sk-...'}
                className="w-full rounded-lg border px-2.5 py-1.5 font-mono"
                style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </label>

            <label className="space-y-1">
              <span style={{ color: 'var(--fg-muted)' }}>最大输出 Token (max_tokens)</span>
              <input
                type="number"
                min={256}
                max={131072}
                value={form.max_tokens}
                onChange={(e) => setForm((p) => ({ ...p, max_tokens: Number(e.target.value) || 16384 }))}
                className="w-full rounded-lg border px-2.5 py-1.5 font-mono"
                style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </label>

            <label className="space-y-1">
              <span style={{ color: 'var(--fg-muted)' }}>备注（可选）</span>
              <input
                type="text"
                value={form.notes}
                onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))}
                placeholder="例如：公司备用额 / 高速中转"
                className="w-full rounded-lg border px-2.5 py-1.5"
                style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </label>

            <div className="flex flex-wrap items-center gap-4 pt-4">
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.thinking_enabled}
                  onChange={(e) => setForm((p) => ({ ...p, thinking_enabled: e.target.checked }))}
                />
                <span>开启 Thinking 深度思考</span>
              </label>
              {!form.editingId && (
                <label className="inline-flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={form.activate}
                    onChange={(e) => setForm((p) => ({ ...p, activate: e.target.checked }))}
                  />
                  <span>保存后立即启用</span>
                </label>
              )}
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
            <button type="button" className="quiet-button compact" onClick={() => setShowForm(false)}>
              取消
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-3.5 py-1.5 rounded-lg text-xs font-semibold text-white cursor-pointer"
              style={{ background: 'var(--accent)' }}
            >
              {saving ? '加密保存中…' : form.editingId ? '保存修改' : '加密保存并生效'}
            </button>
          </div>
        </form>
      )}

      {/* TAB 1: Provider Profiles Pool (CC-Switch Style) */}
      {tab === 'profiles' && (
        <div className="space-y-2.5" data-panel="llm-profiles-pool">
          {profiles.length === 0 ? (
            <div
              className="rounded-xl border p-4 text-xs flex flex-wrap items-center justify-between gap-3"
              style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-secondary)' }}
            >
              <div>
                <strong style={{ color: 'var(--fg-primary)' }}>尚未在 UI 中添加自定义凭证</strong>
                <div className="mt-1" style={{ color: 'var(--fg-muted)' }}>
                  当前系统自动使用本地 <code>.env</code> 作为只读兜底。点击右上角「新增凭证」即可录入多套 API Key、Base URL 与模型并随时一键热切换（无需重启后端）。
                </div>
              </div>
              <button type="button" className="quiet-button compact" onClick={openCreateForm}>
                <Plus size={13} />
                <span>立即添加第一套凭证</span>
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {profiles.map((item) => {
                const isBusy = busyId === item.profile_id;
                return (
                  <div
                    key={item.profile_id}
                    className="rounded-xl border p-3.5 space-y-2 text-xs transition"
                    style={{
                      background: 'var(--surface-2)',
                      borderColor: item.is_active ? 'var(--accent)' : 'var(--border-subtle)',
                    }}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <strong style={{ color: 'var(--fg-primary)' }}>{item.name}</strong>
                          <span
                            className="px-1.5 py-0.5 rounded-full text-[10px] font-semibold"
                            style={{ background: 'var(--surface-1-solid)', color: 'var(--fg-secondary)' }}
                          >
                            {PROVIDER_LABELS[item.provider]}
                          </span>
                          {item.is_active && (
                            <span
                              className="px-1.5 py-0.5 rounded-full text-[10px] font-bold"
                              style={{ background: 'rgba(16, 185, 129, 0.16)', color: 'var(--down)' }}
                            >
                              当前活跃
                            </span>
                          )}
                        </div>
                        <div className="mt-1 font-mono text-[11px] truncate max-w-[340px]" style={{ color: 'var(--fg-muted)' }}>
                          {item.model_name} · {item.base_url}
                        </div>
                      </div>

                      <span
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-mono shrink-0"
                        style={{ background: 'var(--surface-1-solid)', color: 'var(--accent)' }}
                        title="API Key 仅写不回显"
                      >
                        <Lock size={10} />
                        {item.encryption === 'dpapi' ? 'DPAPI 加密' : '已加密'}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                      <span>max_tokens: {item.max_tokens}</span>
                      <span>·</span>
                      <span>Thinking: {item.thinking_enabled ? '开' : '关'}</span>
                      {item.notes && (
                        <>
                          <span>·</span>
                          <span>{item.notes}</span>
                        </>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      {!item.is_active && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleActivate(item)}
                          className="quiet-button compact"
                        >
                          <Power size={12} />
                          <span>设为活跃</span>
                        </button>
                      )}
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleTest(item)}
                        className="quiet-button compact"
                      >
                        <Activity size={12} />
                        <span>连通测试</span>
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => openEditForm(item)}
                        className="quiet-button compact"
                      >
                        <Edit3 size={12} />
                        <span>编辑</span>
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleDelete(item)}
                        className="quiet-button compact"
                        style={{ color: 'var(--up)' }}
                      >
                        <Trash2 size={12} />
                        <span>删除</span>
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: Task Routing Hot-Switch */}
      {tab === 'routing' && data?.task_routing_summary && (
        <div className="space-y-2" data-panel="llm-task-routing-summary">
          <div className="flex items-center justify-between gap-2 text-xs">
            <strong className="flex items-center gap-1.5" style={{ color: 'var(--fg-primary)' }}>
              <Sliders size={13} style={{ color: 'var(--accent)' }} />
              全站核心 LLM 任务路由热切换（优先级：任务绑定 &gt; 厂商活跃凭证 &gt; .env 兜底）
            </strong>
          </div>
          <div className="table-scroll">
            <table className="w-full border-collapse text-[11px]">
              <thead>
                <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th className="text-left py-1.5 px-2">核心任务</th>
                  <th className="text-left py-1.5 px-2">模块</th>
                  <th className="text-left py-1.5 px-2">当前生效槽位</th>
                  <th className="text-left py-1.5 px-2">UI 绑定凭证（热切换）</th>
                  <th className="text-left py-1.5 px-2">费用门禁</th>
                  <th className="text-left py-1.5 px-2">状态</th>
                </tr>
              </thead>
              <tbody>
                {data.task_routing_summary.map((item) => {
                  const stMeta = statusMeta[item.slot_health_status] || statusMeta.unverified;
                  const currentBinding = store?.task_routes?.[item.task_id]?.profile_id ?? '';
                  return (
                    <tr key={item.task_id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                      <td className="py-1.5 px-2">
                        <strong style={{ color: 'var(--fg-primary)' }}>{item.label}</strong>
                        <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>{item.notes}</div>
                      </td>
                      <td className="py-1.5 px-2 whitespace-nowrap" style={{ color: 'var(--fg-secondary)' }}>{item.module}</td>
                      <td className="py-1.5 px-2 whitespace-nowrap font-mono" style={{ color: 'var(--fg-primary)' }}>
                        {item.primary_slot_label}
                      </td>
                      <td className="py-1.5 px-2 whitespace-nowrap">
                        <select
                          aria-label={`为 ${item.label} 选择 LLM 凭证`}
                          disabled={busyId === item.task_id}
                          value={currentBinding}
                          onChange={(e) => handleBindTaskRoute(item.task_id, e.target.value)}
                          className="rounded-lg border px-2 py-1 text-[11px]"
                          style={{
                            background: 'var(--surface-1-solid)',
                            borderColor: currentBinding ? 'var(--accent)' : 'var(--border-subtle)',
                            color: 'var(--fg-primary)',
                          }}
                        >
                          <option value="">默认（厂商活跃 / .env 兜底）</option>
                          {profiles.map((p) => (
                            <option key={p.profile_id} value={p.profile_id}>
                              {p.name} ({p.model_name})
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="py-1.5 px-2 whitespace-nowrap">
                        <span
                          className="px-1.5 py-0.5 rounded-full font-semibold"
                          style={{ background: 'rgba(16, 185, 129, 0.14)', color: 'var(--down)' }}
                        >
                          {item.confirm_paid_llm_required ? '403 门禁' : '无'}
                        </span>
                      </td>
                      <td className="py-1.5 px-2 whitespace-nowrap">
                        <span
                          className="px-1.5 py-0.5 rounded-full font-semibold"
                          style={{ background: stMeta.bg, color: stMeta.color }}
                        >
                          {item.slot_configured ? stMeta.label : '未配置'}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 3: .env Fallback & 7-Day Telemetry */}
      {tab === 'health' && data && (
        <div className="space-y-2.5">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {data.slots.map((slot) => {
              const meta = statusMeta[slot.health_status] || statusMeta.unverified;
              return (
                <div
                  key={`${slot.provider}-${slot.slot_index}`}
                  className="rounded-xl border p-3 space-y-1.5 text-xs"
                  style={{
                    background: 'var(--surface-2)',
                    borderColor: meta.isAlert ? 'rgba(239, 68, 68, 0.42)' : 'var(--border-subtle)',
                  }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <strong style={{ color: 'var(--fg-primary)' }}>{slot.label}</strong>
                    <span
                      className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full"
                      style={{ background: meta.bg, color: meta.color }}
                    >
                      {meta.isAlert ? <AlertTriangle size={11} /> : slot.health_status === 'healthy' ? <CheckCircle2 size={11} /> : null}
                      {meta.label}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-1 font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    <code>{slot.env_key_name}</code>
                    <span>{slot.configured ? '已配置' : '未配置'}</span>
                  </div>
                  <div className="tabular text-[11px]" style={{ color: 'var(--fg-secondary)' }}>
                    近 7 日调用 {slot.recent_calls_7d} 次 · 报错 {slot.recent_errors_7d} 次
                  </div>
                </div>
              );
            })}
          </div>

          {hasAlerts && (
            <div
              className="rounded-xl px-3 py-2 text-xs flex items-center gap-2"
              style={{ background: 'rgba(239, 68, 68, 0.1)', color: 'var(--up)' }}
            >
              <ShieldAlert size={14} className="shrink-0" />
              <span>检测到 402/403 异常槽位，可直接在「凭证池」标签页新增并切换健康凭证（无需重启服务）。</span>
            </div>
          )}
        </div>
      )}

      <p className="text-[11px] m-0" style={{ color: 'var(--fg-muted)' }}>
        {store?.security_note || data?.security_note}
      </p>
    </MagicCard>
  );
}
