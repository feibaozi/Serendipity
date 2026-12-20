import { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, KeyRound, RefreshCw, ShieldAlert } from 'lucide-react';
import { fetchLlmSlotHealth, type LlmSlotHealthData, type LlmSlotHealthItem } from '../../api/client';
import { MagicCard } from '../ui';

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

export function LlmSlotHealthCard() {
  const [data, setData] = useState<LlmSlotHealthData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setLoading(true);
    setError(null);
    fetchLlmSlotHealth()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  const hasAlerts = (data?.slots ?? []).some((s) => statusMeta[s.health_status]?.isAlert);

  return (
    <MagicCard className="rounded-2xl p-4 space-y-3 mb-4" data-panel="llm-slot-health-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <KeyRound size={16} style={{ color: 'var(--accent)' }} />
          <strong className="text-sm" style={{ color: 'var(--fg-primary)' }}>
            LLM 槽位健康度体检（脱敏只读 · 近 7 日）
          </strong>
        </div>
        <button
          type="button"
          className="quiet-button compact"
          disabled={loading}
          onClick={load}
        >
          <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
          <span>刷新体检</span>
        </button>
      </div>

      {error && (
        <p className="text-xs m-0" style={{ color: 'var(--up)' }} role="alert">
          读取槽位健康度失败：{error}
        </p>
      )}

      {data && (
        <>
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
              <span>检测到 402/403 异常槽位，建议在本地 <code>.env</code> 中充值或移除对应环境变量槽位（本看板绝不展示任何密钥值）。</span>
            </div>
          )}

          {data.task_routing_summary && data.task_routing_summary.length > 0 && (
            <div className="pt-2 border-t space-y-2" style={{ borderColor: 'var(--border-subtle)' }} data-panel="llm-task-routing-summary">
              <strong className="text-xs block" style={{ color: 'var(--fg-primary)' }}>
                全站核心 LLM 任务生效槽位与费用门禁一览（只读脱敏）
              </strong>
              <div className="table-scroll">
                <table className="w-full border-collapse text-[11px]">
                  <thead>
                    <tr style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--border-subtle)' }}>
                      <th className="text-left py-1.5 px-2">核心任务</th>
                      <th className="text-left py-1.5 px-2">模块</th>
                      <th className="text-left py-1.5 px-2">生效主槽位</th>
                      <th className="text-left py-1.5 px-2">跨厂商 Fallback</th>
                      <th className="text-left py-1.5 px-2">费用确认门禁</th>
                      <th className="text-left py-1.5 px-2">槽位状态</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.task_routing_summary.map((item) => {
                      const stMeta = statusMeta[item.slot_health_status] || statusMeta.unverified;
                      return (
                        <tr key={item.task_id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                          <td className="py-1.5 px-2">
                            <strong style={{ color: 'var(--fg-primary)' }}>{item.label}</strong>
                            <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>{item.notes}</div>
                          </td>
                          <td className="py-1.5 px-2 whitespace-nowrap" style={{ color: 'var(--fg-secondary)' }}>{item.module}</td>
                          <td className="py-1.5 px-2 whitespace-nowrap font-mono" style={{ color: 'var(--fg-primary)' }}>{item.primary_slot_label}</td>
                          <td className="py-1.5 px-2 whitespace-nowrap" style={{ color: 'var(--fg-secondary)' }}>
                            {item.fallback_enabled ? '启用' : '单槽无 fallback'}
                          </td>
                          <td className="py-1.5 px-2 whitespace-nowrap">
                            <span
                              className="px-1.5 py-0.5 rounded-full font-semibold"
                              style={{ background: 'rgba(16, 185, 129, 0.14)', color: 'var(--down)' }}
                            >
                              {item.confirm_paid_llm_required ? 'confirm_paid_llm=true (403)' : '未设门禁'}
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

          <p className="text-[11px] m-0" style={{ color: 'var(--fg-muted)' }}>
            {data.security_note}
          </p>
        </>
      )}
    </MagicCard>
  );
}
