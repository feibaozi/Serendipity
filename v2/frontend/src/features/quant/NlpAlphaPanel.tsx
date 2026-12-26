import React, { useCallback, useEffect, useState } from 'react';
import { Cpu, Play, RefreshCw, ShieldCheck } from 'lucide-react';
import {
  buildQuantNlpAlphaFactors,
  fetchQuantNlpAlphaCatalog,
  type QuantNlpAlphaBuildResponse,
  type QuantNlpAlphaCatalogResponse,
} from '../../api/quant';
import { toast } from '../../components/ui';
import { useBackgroundTasks } from '../shell/backgroundTasks';

export function NlpAlphaPanel({ onBuilt }: { onBuilt: () => void }) {
  const bgTasks = useBackgroundTasks();
  const [catalog, setCatalog] = useState<QuantNlpAlphaCatalogResponse | null>(null);
  const [startDate, setStartDate] = useState('2026-01-01');
  const [endDate, setEndDate] = useState('2026-01-31');
  const [maxReports, setMaxReports] = useState(1500);
  const [maxNews, setMaxNews] = useState(1500);
  const [building, setBuilding] = useState(false);
  const [lastBuild, setLastBuild] = useState<QuantNlpAlphaBuildResponse | null>(null);

  const loadCatalog = useCallback(async () => {
    try {
      const res = await fetchQuantNlpAlphaCatalog();
      setCatalog(res);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  const handleBuild = async () => {
    setBuilding(true);
    const taskId = bgTasks.registerTask({
      id: `quant_nlp:${Date.now()}`,
      kind: 'quant_job',
      title: `本地 GPU NLP 因子构建 (${startDate} ~ ${endDate})`,
      stageText: '正在通过离线 Qwen3-Embedding 编码研报与新闻…',
      targetView: 'quant',
    });
    try {
      const res = await buildQuantNlpAlphaFactors({
        start_date: startDate,
        end_date: endDate,
        device_pref: 'auto',
        batch_size: 32,
        max_reports: maxReports,
        max_news: maxNews,
      });
      setLastBuild(res);
      bgTasks.completeTask(taskId, {
        stageText: `NLP 构建完成 · 编码 ${res.unique_texts_encoded} 条 (${res.worker_profile.elapsed_seconds}s)`,
      });
      toast.success(
        `本地 GPU NLP 因子构建完成（${res.worker_profile.elapsed_seconds}s · 峰值显存 ${res.worker_profile.peak_vram_mb} MB）`,
      );
      await loadCatalog();
      onBuilt();
    } catch (err) {
      const msg = err instanceof Error ? err.message : '本地 NLP 因子构建失败';
      bgTasks.failTask(taskId, msg);
      toast.error(msg);
    } finally {
      setBuilding(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="quant-nlp-alpha-panel">
      <div className="quant-card" style={{ padding: 12 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
          <div style={{ fontWeight: 600, fontSize: 13, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <Cpu size={14} />
            <span>本地 RTX 5060 零 Token 费用金融文本 NLP 另类因子工厂</span>
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <span className="quant-badge quant-badge-ok">0 付费 Token · 100% 离线</span>
            <span className={`quant-badge ${catalog?.model_status.ready ? 'quant-badge-ok' : 'quant-badge-warn'}`}>
              {catalog?.model_status.model_name ?? 'Qwen3-Embedding-0.6B'}:{' '}
              {catalog?.model_status.ready ? '本地就绪' : '未检测到权重'}
            </span>
            {catalog?.model_status.gpu && (
              <span className="quant-badge quant-badge-neutral">
                {catalog.model_status.gpu.device_name} (上限 {catalog.model_status.vram_cap_gb.toFixed(1)} GB)
              </span>
            )}
            <button type="button" className="quant-btn" onClick={() => void loadCatalog()}>
              <RefreshCw size={12} />
            </button>
          </div>
        </div>

        <div className="quant-toolbar" style={{ marginBottom: 10 }}>
          <label style={{ fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <span>起止日期</span>
            <input className="quant-input" style={{ width: 124 }} value={startDate} onChange={(e) => setStartDate(e.target.value)} />
            <span>~</span>
            <input className="quant-input" style={{ width: 124 }} value={endDate} onChange={(e) => setEndDate(e.target.value)} />
          </label>
          <label style={{ fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <span>研报/新闻上限</span>
            <input
              type="number"
              className="quant-input"
              style={{ width: 82 }}
              value={maxReports}
              onChange={(e) => setMaxReports(Number(e.target.value) || 1500)}
            />
            <input
              type="number"
              className="quant-input"
              style={{ width: 82 }}
              value={maxNews}
              onChange={(e) => setMaxNews(Number(e.target.value) || 1500)}
            />
          </label>
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            disabled={building || !catalog?.model_status.ready}
            onClick={() => void handleBuild()}
            data-testid="quant-nlp-build-btn"
          >
            <Play size={13} />
            <span>{building ? 'GPU 独立子进程编码中…' : '触发本地 GPU 构建 3 类 NLP 因子'}</span>
          </button>
        </div>

        {lastBuild && (
          <div className="quant-guard-banner" style={{ marginBottom: 10 }}>
            <ShieldCheck size={14} />
            <span>
              独立子进程完成：扫描研报 {lastBuild.reports_scanned} / 新闻 {lastBuild.news_scanned}，编码{' '}
              {lastBuild.unique_texts_encoded} 条唯一文本，耗时 {lastBuild.worker_profile.elapsed_seconds}s，峰值显存{' '}
              {lastBuild.worker_profile.peak_vram_mb} MB，退出后宿主显存 {lastBuild.worker_profile.post_exit_host_vram_mb} MB。
            </span>
          </div>
        )}

        <div className="quant-table-wrap">
          <table className="quant-table">
            <thead>
              <tr>
                <th>因子 ID</th>
                <th>名称与逻辑假设</th>
                <th>只读 QDC 文本源（ADR-14 防穿越）</th>
                <th>缓存状态 / 行数</th>
              </tr>
            </thead>
            <tbody>
              {(catalog?.items || []).map((item) => (
                <tr key={item.factor_id}>
                  <td className="font-mono" style={{ fontWeight: 600 }}>{item.factor_id}</td>
                  <td>
                    <div>{item.name}</div>
                    <div style={{ fontSize: 11, color: 'var(--fg-muted)' }}>{item.hypothesis}</div>
                  </td>
                  <td style={{ fontSize: 11.5 }}>{item.source_tables.join(', ')}</td>
                  <td>
                    {item.cached ? (
                      <span className="quant-badge quant-badge-ok">
                        已缓存 · {item.cached_rows.toLocaleString('zh-CN')} 行
                      </span>
                    ) : (
                      <span className="quant-badge quant-badge-neutral">尚未构建</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
