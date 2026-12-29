import React from 'react';
import { AlertTriangle, Home, RefreshCw } from 'lucide-react';

export interface ErrorBoundaryProps {
  children: React.ReactNode;
  scope?: string;
  variant?: 'root' | 'module' | 'panel';
  resetKey?: string;
  onGoHome?: () => void;
}

interface ErrorBoundaryState {
  hasError: boolean;
  error: Error | null;
  componentStack: string;
}

function isChunkLoadError(error: Error | null): boolean {
  const msg = `${error?.name || ''} ${error?.message || ''}`.toLowerCase();
  return (
    msg.includes('failed to fetch dynamically imported module') ||
    msg.includes('importing a module script failed') ||
    msg.includes('chunkloaderror') ||
    msg.includes('loading chunk') ||
    msg.includes('loading css chunk')
  );
}

export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = {
      hasError: false,
      error: null,
      componentStack: '',
    };
  }

  static getDerivedStateFromError(error: Error): Partial<ErrorBoundaryState> {
    return {
      hasError: true,
      error,
    };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    this.setState({
      componentStack: info.componentStack || '',
    });
    // Preserve full stack in DevTools console for troubleshooting without crashing the whole page.
    console.error(`[ErrorBoundary:${this.props.scope || 'app'}]`, error, info.componentStack);
  }

  componentDidUpdate(prevProps: ErrorBoundaryProps): void {
    if (
      this.state.hasError &&
      this.props.resetKey !== undefined &&
      this.props.resetKey !== prevProps.resetKey
    ) {
      this.setState({ hasError: false, error: null, componentStack: '' });
    }
  }

  private handleReset = (): void => {
    this.setState({ hasError: false, error: null, componentStack: '' });
  };

  private handleHardReload = (): void => {
    window.location.reload();
  };

  render(): React.ReactNode {
    if (!this.state.hasError) {
      return this.props.children;
    }

    const { scope = '当前页面', variant = 'module', onGoHome } = this.props;
    const { error, componentStack } = this.state;
    const staleChunk = isChunkLoadError(error);
    const errorText = error?.message || String(error || '未知渲染异常');

    const wrapperClass =
      variant === 'root'
        ? 'min-h-screen flex items-center justify-center p-6'
        : variant === 'panel'
          ? 'rounded-xl border p-4 my-2'
          : 'rounded-2xl border p-6 my-4 max-w-2xl mx-auto';

    return (
      <div
        className={wrapperClass}
        role="alert"
        data-testid={`error-boundary-${variant}`}
        style={{
          background: 'var(--surface-1)',
          borderColor: 'rgba(239, 68, 68, 0.35)',
          color: 'var(--fg-primary)',
        }}
      >
        <div className="space-y-3 w-full max-w-xl">
          <div className="flex items-start gap-3">
            <div
              className="p-2 rounded-xl shrink-0"
              style={{ background: 'rgba(239, 68, 68, 0.12)', color: 'var(--up)' }}
            >
              <AlertTriangle size={20} />
            </div>
            <div className="min-w-0 flex-1 space-y-1">
              <h3 className="text-sm font-semibold m-0" style={{ color: 'var(--fg-primary)' }}>
                {staleChunk
                  ? `${scope}模块资源已更新，需刷新加载最新页面`
                  : `${scope}渲染遇到异常，已自动隔离以防整站白屏`}
              </h3>
              <p className="text-xs m-0 leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                {staleChunk
                  ? '本地前端刚完成重新构建，旧标签页缓存的异步分块已失效。点击「刷新页面」即可立即恢复。'
                  : '其他模块与侧边导航仍可正常切换；你可以先重试当前模块，或展开下方技术详情反馈排查。'}
              </p>
            </div>
          </div>

          <div
            className="rounded-lg border px-3 py-2 text-xs font-mono break-all"
            style={{
              background: 'var(--surface-2)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--up)',
            }}
          >
            {error?.name ? `${error.name}: ` : ''}
            {errorText}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {staleChunk ? (
              <button
                type="button"
                onClick={this.handleHardReload}
                className="px-3.5 py-1.5 rounded-lg text-xs font-semibold text-white inline-flex items-center gap-1.5 cursor-pointer"
                style={{ background: 'var(--accent)' }}
              >
                <RefreshCw size={13} />
                <span>刷新页面加载最新版本</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={this.handleReset}
                className="px-3.5 py-1.5 rounded-lg text-xs font-semibold text-white inline-flex items-center gap-1.5 cursor-pointer"
                style={{ background: 'var(--accent)' }}
              >
                <RefreshCw size={13} />
                <span>重试当前模块</span>
              </button>
            )}

            {onGoHome && (
              <button
                type="button"
                onClick={() => {
                  this.handleReset();
                  onGoHome();
                }}
                className="quiet-button compact inline-flex items-center gap-1.5"
              >
                <Home size={13} />
                <span>返回工作台首页</span>
              </button>
            )}

            {!staleChunk && (
              <button
                type="button"
                onClick={this.handleHardReload}
                className="quiet-button compact inline-flex items-center gap-1.5"
              >
                <RefreshCw size={13} />
                <span>刷新整页</span>
              </button>
            )}
          </div>

          {componentStack && (
            <details className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
              <summary className="cursor-pointer select-none">展开技术调用栈（排查用）</summary>
              <pre
                className="mt-2 p-2.5 rounded-lg overflow-x-auto text-[10.5px] leading-snug max-h-48"
                style={{ background: 'var(--surface-2)', color: 'var(--fg-secondary)' }}
              >
                {componentStack.trim()}
              </pre>
            </details>
          )}
        </div>
      </div>
    );
  }
}
