import { useCallback, useEffect, useState } from 'react';
import { Archive, CheckCircle2, RefreshCw, ShieldCheck } from 'lucide-react';
import {
  createPersonalBackup,
  fetchPersonalBackups,
  type PersonalBackupListData,
} from '../../api/client';
import { toast } from '../ui';
import { useBackgroundTasks } from '../../features/shell/backgroundTasks';

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '0 B';
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}

export function PersonalBackupCard() {
  const bgTasks = useBackgroundTasks();
  const [data, setData] = useState<PersonalBackupListData | null>(null);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadList = useCallback(() => {
    setLoading(true);
    setError(null);
    fetchPersonalBackups()
      .then((res) => {
        if (!res.ok || !res.data) throw new Error(res.error || '读取个人冷备列表失败');
        setData(res.data);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    loadList();
    const onExternalCreate = () => loadList();
    window.addEventListener('serendipity:personal-backup-created', onExternalCreate);
    return () => window.removeEventListener('serendipity:personal-backup-created', onExternalCreate);
  }, [loadList]);

  function handleCreateBackup() {
    if (creating) return;
    setCreating(true);
    setError(null);
    const taskId = bgTasks.registerTask({
      id: `personal_backup:${Date.now()}`,
      kind: 'personal_backup',
      title: '个人数字资产 WAL 冷备',
      stageText: '正在打包快照与校验 SHA-256…',
      targetView: 'admin',
    });
    createPersonalBackup()
      .then((res) => {
        if (!res.ok || !res.data) throw new Error(res.error || '个人资产冷备失败');
        bgTasks.completeTask(taskId, {
          stageText: `已落盘 ${res.data.archive_name}`,
        });
        toast.success(`个人资产冷备已落盘：${res.data.archive_name}`, {
          description: `SHA-256 ${res.data.archive_sha256.slice(0, 12)}… · quick_check=${res.data.sqlite_quick_check} · 保留 ${res.data.retained_count}/${res.data.max_backups} 份`,
        });
        loadList();
      })
      .catch((err: Error) => {
        bgTasks.failTask(taskId, err.message);
        setError(err.message);
        toast.error(err.message);
      })
      .finally(() => setCreating(false));
  }

  return (
    <section
      className="panel-card rounded-2xl border p-4 space-y-3"
      style={{
        background: 'var(--surface-1)',
        borderColor: 'var(--border-strong)',
      }}
      data-testid="personal-backup-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Archive size={16} style={{ color: 'var(--accent)' }} />
          <div>
            <h3 className="text-sm font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
              个人数字资产一键安全冷备（WAL 在线快照 · 0 LLM）
            </h3>
            <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
              打包 serendipity_app.sqlite + 领域/产业链/模型路由配置 + SHA-256 清单；严格排除 .env 密钥与只读行情库，自动保留最近 {data?.max_backups ?? 10} 份
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="quiet-button compact"
            onClick={loadList}
            disabled={loading}
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            <span>刷新</span>
          </button>
          <button
            type="button"
            className="primary-button compact"
            onClick={handleCreateBackup}
            disabled={creating}
            data-testid="personal-backup-create-btn"
          >
            <Archive size={13} />
            <span>{creating ? '正在打包快照…' : '一键冷备个人资产'}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="text-xs px-3 py-2 rounded-xl border" style={{ color: 'var(--down)', borderColor: 'var(--down)' }}>
          {error}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 text-xs" style={{ color: 'var(--fg-secondary)' }}>
        <span>
          目标目录：<code className="font-mono">{data?.backup_dir ?? '加载中…'}</code>
        </span>
        <span>
          已存快照：<strong>{data?.count ?? 0}</strong> / {data?.max_backups ?? 10}
        </span>
        <span className="inline-flex items-center gap-1" style={{ color: 'var(--accent)' }}>
          <ShieldCheck size={13} />
          <span>零 .env 泄露护栏</span>
        </span>
      </div>

      {data && data.items.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse" data-testid="personal-backup-table">
            <thead>
              <tr className="border-b" style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}>
                <th className="text-left py-1.5 pr-3">归档文件名</th>
                <th className="text-left py-1.5 pr-3">创建时间</th>
                <th className="text-right py-1.5 pr-3">体积</th>
                <th className="text-left py-1.5 pr-3">SHA-256</th>
                <th className="text-left py-1.5 pr-3">完整性 / 隐私</th>
                <th className="text-left py-1.5">核心资产行数</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => {
                const counts = item.table_row_counts || {};
                const summary = [
                  counts.user_watchlist_item_v1 != null ? `自选 ${counts.user_watchlist_item_v1}` : null,
                  counts.research_event_v2 != null ? `事件 ${counts.research_event_v2}` : null,
                  counts.quant_paper_portfolio_v1 != null ? `模拟盘 ${counts.quant_paper_portfolio_v1}` : null,
                  counts.matching_network_snapshot_v2 != null ? `图谱 ${counts.matching_network_snapshot_v2}` : null,
                ]
                  .filter(Boolean)
                  .join(' · ');
                return (
                  <tr key={item.archive_name} className="border-b" style={{ borderColor: 'var(--border-subtle)' }}>
                    <td className="py-1.5 pr-3 font-mono font-semibold" style={{ color: 'var(--fg-primary)' }}>
                      {item.archive_name}
                    </td>
                    <td className="py-1.5 pr-3 font-mono tabular" style={{ color: 'var(--fg-muted)' }}>
                      {item.created_at ? item.created_at.replace('T', ' ').slice(0, 19) : '—'}
                    </td>
                    <td className="py-1.5 pr-3 text-right tabular">{formatBytes(item.size_bytes)}</td>
                    <td className="py-1.5 pr-3 font-mono" title={item.archive_sha256}>
                      {item.archive_sha256.slice(0, 12)}…
                    </td>
                    <td className="py-1.5 pr-3">
                      <span className="inline-flex items-center gap-1" style={{ color: 'var(--up)' }}>
                        <CheckCircle2 size={12} />
                        <span>
                          {item.sqlite_quick_check || 'ok'} · {item.contains_env ? '含敏感文件!' : '不含 .env'}
                        </span>
                      </span>
                    </td>
                    <td className="py-1.5" style={{ color: 'var(--fg-secondary)' }}>
                      {summary || `${item.file_count} 文件`}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="text-xs py-2" style={{ color: 'var(--fg-muted)' }}>
          {loading ? '正在扫描个人资产冷备目录…' : '暂无历史冷备归档，点击右上角「一键冷备个人资产」立即生成首份 WAL 安全快照。'}
        </div>
      )}
    </section>
  );
}
