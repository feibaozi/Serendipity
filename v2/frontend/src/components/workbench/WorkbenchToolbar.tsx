import {
  ArrowLeft,
  Expand,
  Layers,
  Maximize,
  Minimize2,
  Moon,
  Network,
  Palette,
  Search,
  Sun,
  Wind,
} from 'lucide-react';
import type { WorkbenchGraph } from '../../api/workbench';
import { FluidTabs } from '../ui';
import type { CanvasMode, EdgeColorMode } from './edgeSemantics';

interface WorkbenchToolbarProps {
  data: WorkbenchGraph | null;
  view: string;
  canvasMode: CanvasMode;
  edgeColorMode: EdgeColorMode;
  domain: string;
  domains: string[];
  query: string;
  visibleNodeCount: number;
  visibleEdgeCount: number;
  theme: 'dark' | 'light';
  reducedMotion: boolean;
  immersive: boolean;
  onCanvasModeChange: (next: CanvasMode) => void;
  onEdgeColorModeChange: (next: EdgeColorMode) => void;
  onDomainChange: (next: string) => void;
  onQueryChange: (next: string) => void;
  onViewChange: (next: string) => void;
  onOpenLive: () => void;
  onToggleTheme: () => void;
  onToggleReducedMotion: () => void;
  onToggleImmersive: () => void;
  onFullscreenError: (message: string) => void;
}

export function WorkbenchToolbar({
  data,
  view,
  canvasMode,
  edgeColorMode,
  domain,
  domains,
  query,
  visibleNodeCount,
  visibleEdgeCount,
  theme,
  reducedMotion,
  immersive,
  onCanvasModeChange,
  onEdgeColorModeChange,
  onDomainChange,
  onQueryChange,
  onViewChange,
  onOpenLive,
  onToggleTheme,
  onToggleReducedMotion,
  onToggleImmersive,
  onFullscreenError,
}: WorkbenchToolbarProps) {
  return (
    <>
      <header className="wb-header">
        <div className="wb-brand">
          <a href="/" title="返回主站" aria-label="返回主站" className="wb-icon-btn">
            <ArrowLeft size={16} />
          </a>
          <Network size={18} style={{ color: 'var(--accent)' }} />
          <h1>图谱工作台</h1>
          <span
            className="wb-pill-badge tabular"
            data-graph-revision={data?.revision ?? ''}
          >
            QDC 双库只读 · rev={data?.revision ?? '…'}
          </span>
        </div>

        {view !== 'workflow' && (
          <div className="flex flex-wrap items-center gap-2">
            <FluidTabs<CanvasMode>
              layoutId="wb-canvas-mode-tabs"
              ariaLabel="图谱画布模式"
              size="sm"
              value={canvasMode}
              onChange={onCanvasModeChange}
              options={[
                { id: '3d', label: '3D 力导向' },
                { id: '2d', label: '2D 分层拓扑' },
                { id: 'subgraph', label: '聚焦子图' },
              ]}
            />
            {view === 'global' && (
              <button
                type="button"
                className="wb-icon-btn text-xs"
                data-action="toggle-edge-color-mode"
                aria-pressed={edgeColorMode === 'role_polarity'}
                title="切换边着色模式：边类型 vs rev=4 传导角色/正负极性"
                onClick={() =>
                  onEdgeColorModeChange(
                    edgeColorMode === 'kind' ? 'role_polarity' : 'kind',
                  )
                }
              >
                <Palette size={14} />
                <span>
                  {edgeColorMode === 'role_polarity' ? '着色：传导角色/极性' : '着色：边类型'}
                </span>
              </button>
            )}
          </div>
        )}

        <div className="wb-header-controls">
          {view !== 'workflow' && (
            <>
              <select
                className="wb-select"
                aria-label="领域选择"
                value={domain}
                onChange={(e) => onDomainChange(e.target.value)}
              >
                {view === 'global' ? (
                  <option value="">全局对象 ({data?.nodes.length ?? 0})</option>
                ) : (
                  <option value="" disabled>
                    选择领域
                  </option>
                )}
                {domains.map((d) => (
                  <option key={d} value={d}>
                    领域：{d}
                  </option>
                ))}
              </select>

              <label className="wb-input-wrap" aria-label="节点检索">
                <Search size={13} />
                <input
                  type="search"
                  placeholder="检索标准对象…"
                  value={query}
                  onChange={(e) => onQueryChange(e.target.value)}
                  className="w-32 sm:w-40"
                />
              </label>
            </>
          )}

          <button
            type="button"
            className="wb-icon-btn"
            onClick={onToggleTheme}
            title={theme === 'dark' ? '切换浅色研报主题' : '切换暗夜终端主题'}
            aria-label="切换主题"
          >
            {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
          </button>

          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={reducedMotion}
            onClick={onToggleReducedMotion}
            title={reducedMotion ? '已开启减弱动效' : '开启减弱动效'}
            aria-label="减弱动效开关"
          >
            <Wind size={15} />
          </button>

          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={immersive}
            onClick={onToggleImmersive}
            title={immersive ? '退出沉浸全屏（恢复左右栏）' : '沉浸全屏（折叠左右栏）'}
            aria-label="沉浸全屏切换"
            data-action="toggle-immersive"
          >
            {immersive ? <Minimize2 size={15} /> : <Expand size={15} />}
          </button>

          <button
            type="button"
            className="wb-icon-btn"
            title="浏览器全屏切换"
            aria-label="浏览器全屏切换"
            onClick={() => {
              const taskPromise = document.fullscreenElement
                ? document.exitFullscreen()
                : document.documentElement.requestFullscreen();
              taskPromise.catch((e) => onFullscreenError(String(e)));
            }}
          >
            <Maximize size={15} />
          </button>
        </div>
      </header>

      <div className="wb-subbar">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="图谱语义视图">
          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={view === 'global'}
            onClick={() => onViewChange('global')}
          >
            匹配网络
          </button>
          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={view === 'chain'}
            onClick={() => onViewChange('chain')}
          >
            <Layers size={13} />
            产业链拓扑
          </button>
          <button
            type="button"
            className="wb-icon-btn"
            aria-pressed={view === 'workflow'}
            onClick={() => onViewChange('workflow')}
          >
            新闻流程
          </button>
          <button type="button" className="wb-icon-btn" onClick={onOpenLive}>
            实时流水线
          </button>
        </div>
        <span className="text-xs tabular" style={{ color: 'var(--fg-muted)' }}>
          {data
            ? `${visibleNodeCount} ${view === 'chain' ? '研究节点' : '标准对象'} · ${visibleEdgeCount} ${view === 'chain' ? '层级边' : '业务边'}${domain ? ` · 领域 ${domain}` : ''}`
            : '读取图谱中…'}
        </span>
      </div>
    </>
  );
}
