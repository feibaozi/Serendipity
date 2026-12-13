import { useMemo } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CalendarClock,
  Cpu,
  Database,
  FlaskConical,
  LineChart,
  Moon,
  Network,
  Newspaper,
  Search,
  Sparkles,
  Sun,
  Target,
  Volume2,
  VolumeX,
} from 'lucide-react';
import type {
  DailyResearchBrief,
  DomainListItem,
  MarketEnvironmentData,
  MarketSnapshot,
} from '../../api/client';
import {
  CommandPalette,
  FloatingDock,
  FluidTabs,
  MarketMarquee,
  toast,
  type CommandPaletteStockShortcut,
  type FloatingDockItem,
  type MarqueeTickerItem,
} from '../../components/ui';
import { useTheme, type ThemeMode } from '../theme/ThemeProvider';
import { viewLabels, type ViewKey } from './navigation';

interface TerminalHeaderProps {
  view: ViewKey;
  isObjectResearch: boolean;
  error: string | null;
  dailyBrief: DailyResearchBrief | null;
  snapshot: MarketSnapshot | null;
  marketEnvironment: MarketEnvironmentData | null;
  onOpenCommandPalette: () => void;
  onPickStock: (symbol: string) => void;
  onOpenDiscovery: () => void;
}

function formatYuanBillion(value: unknown): string | null {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return null;
  if (num >= 1e12) return `${(num / 1e12).toFixed(2)}万亿`;
  if (num >= 1e8) return `${(num / 1e8).toFixed(1)}亿`;
  return num.toLocaleString('zh-CN');
}

function formatPct(value: unknown): { text: string; tone: 'up' | 'down' | 'neutral' } | null {
  const num = Number(value);
  if (!Number.isFinite(num)) return null;
  return {
    text: `${num > 0 ? '+' : ''}${num.toFixed(2)}%`,
    tone: num > 0 ? 'up' : num < 0 ? 'down' : 'neutral',
  };
}

export function TerminalHeader({
  view,
  isObjectResearch,
  error,
  dailyBrief,
  snapshot,
  marketEnvironment,
  onOpenCommandPalette,
  onPickStock,
  onOpenDiscovery,
}: TerminalHeaderProps) {
  const {
    theme,
    setTheme,
    reducedMotion,
    toggleReducedMotion,
    soundEnabled,
    toggleSound,
  } = useTheme();

  const marqueeItems = useMemo<MarqueeTickerItem[]>(() => {
    const items: MarqueeTickerItem[] = [];
    const env = dailyBrief?.market?.environment ?? marketEnvironment?.latest;
    if (env && env.total_score != null) {
      items.push({
        id: 'env-score',
        label: `市场环境 (${env.trade_date || '-'})`,
        value: `${Number(env.total_score).toFixed(1)}/100`,
        changeText: env.regime_label || undefined,
        tone: Number(env.total_score) >= 65 ? 'up' : Number(env.total_score) < 45 ? 'down' : 'accent',
      });
    }

    const breadth = dailyBrief?.market?.breadth ?? (snapshot?.market_breadth as Record<string, unknown> | null);
    if (breadth && breadth.up_count != null && breadth.down_count != null) {
      const up = Number(breadth.up_count);
      const down = Number(breadth.down_count);
      items.push({
        id: 'market-breadth',
        label: '全市场涨跌',
        value: `${up.toLocaleString('zh-CN')} / ${down.toLocaleString('zh-CN')}`,
        changeText: breadth.limit_up_count != null ? `涨停 ${breadth.limit_up_count}` : undefined,
        tone: up >= down ? 'up' : 'down',
      });
      const amtText = formatYuanBillion(breadth.amount);
      if (amtText) {
        items.push({
          id: 'market-amount',
          label: '两市成交额',
          value: amtText,
          changeText: '元口径',
          tone: 'accent',
        });
      }
    }

    const sectorObs = dailyBrief?.market?.sector_observations ?? [];
    if (sectorObs.length > 0) {
      sectorObs.slice(0, 4).forEach((board, idx) => {
        const pct = formatPct(board.pct_change);
        items.push({
          id: `board-obs-${board.board_code}-${idx}`,
          label: board.name || board.board_code,
          value: board.board_code,
          changeText: pct?.text,
          tone: pct?.tone ?? 'neutral',
          onClick: onOpenDiscovery,
        });
      });
    } else if (snapshot?.sector_leaders?.length) {
      snapshot.sector_leaders.slice(0, 4).forEach((sector, idx) => {
        const pct = formatPct(sector.pct_change);
        items.push({
          id: `sector-leader-${idx}`,
          label: String(sector.sector_name || sector.board_name || '板块'),
          value: '强势板块',
          changeText: pct?.text,
          tone: pct?.tone ?? 'neutral',
          onClick: onOpenDiscovery,
        });
      });
    }

    if (snapshot?.watch_quotes?.length) {
      snapshot.watch_quotes.slice(0, 4).forEach((quote, idx) => {
        const code = String(quote.stock_code || '').trim();
        const name = String(quote.stock_name || code || '个股');
        const close = Number(quote.close ?? quote.price);
        const pct = formatPct(quote.pct_change);
        if (!code) return;
        items.push({
          id: `watch-${code}-${idx}`,
          label: `${code.replace(/\.(SH|SZ|BJ|XSHG|XSHE)$/i, '')} ${name}`,
          value: Number.isFinite(close) ? close.toFixed(2) : '-',
          changeText: pct?.text,
          tone: pct?.tone ?? 'neutral',
          onClick: () => onPickStock(code),
        });
      });
    }

    return items;
  }, [dailyBrief, snapshot, marketEnvironment, onOpenDiscovery, onPickStock]);

  const themeOptions = useMemo<Array<{ id: ThemeMode; label: string; icon: React.ReactNode }>>(
    () => [
      { id: 'dark', label: '暗夜终端', icon: <Moon size={13} /> },
      { id: 'light', label: '浅色研报', icon: <Sun size={13} /> },
    ],
    [],
  );

  return (
    <header className="terminal-topbar-wrap">
      <div className="terminal-topbar-inner">
        <div className="terminal-topbar-title">
          <h1>{isObjectResearch ? '标准对象研究' : viewLabels[view]}</h1>
          <div className="terminal-tool-links">
            <a className="terminal-tool-link" href="/?tool=visual-workbench" title="图谱工作台">
              <Network size={14} />
              <span>图谱工作台</span>
            </a>
            <a className="terminal-tool-link" href="/?tool=research-lab" title="量化研究实验室">
              <BarChart3 size={14} />
              <span>单 Agent 实验室</span>
            </a>
          </div>
        </div>

        <div className="terminal-topbar-actions">
          <button
            type="button"
            className="terminal-cmd-trigger"
            onClick={onOpenCommandPalette}
            aria-label="打开全局命令搜索面板"
            title="全局命令搜索（Ctrl+K）"
          >
            <Search size={14} />
            <span>搜索个股 / 视图</span>
            <kbd>Ctrl+K</kbd>
          </button>

          <button
            type="button"
            className="terminal-icon-toggle"
            data-active={String(reducedMotion)}
            aria-pressed={reducedMotion}
            onClick={() => {
              const next = !reducedMotion;
              toggleReducedMotion();
              toast.info(next ? '已开启「减弱动效」模式' : '已恢复标准动效');
            }}
            title={reducedMotion ? '点击恢复标准物理动效' : '点击开启减弱动效（无障碍）'}
          >
            <Sparkles size={14} />
            <span>{reducedMotion ? '动效已减弱' : '减弱动效'}</span>
          </button>

          <button
            type="button"
            className="terminal-icon-toggle"
            data-active={String(soundEnabled)}
            aria-pressed={soundEnabled}
            onClick={() => {
              const next = !soundEnabled;
              toggleSound();
              toast.info(next ? '交互提示音已开启（Web Audio）' : '交互提示音已静音');
            }}
            title="切换极轻 Web Audio 合成交互音效（默认关闭）"
          >
            {soundEnabled ? <Volume2 size={14} /> : <VolumeX size={14} />}
            <span>{soundEnabled ? '音效: 开' : '音效: 关'}</span>
          </button>

          <FluidTabs<ThemeMode>
            options={themeOptions}
            value={theme}
            onChange={(next) => {
              setTheme(next);
              toast.success(next === 'dark' ? '已切换至暗夜金融终端主题' : '已切换至浅色专业研报主题');
            }}
            ariaLabel="切换界面主题"
            layoutId="terminal-theme-tabs"
          />
        </div>

        {error && (
          <div className="error-banner w-full" role="alert">
            <AlertTriangle size={16} />
            <span>{error}</span>
          </div>
        )}
      </div>

      <MarketMarquee items={marqueeItems} />
    </header>
  );
}

interface TerminalOverlaysProps {
  view: ViewKey;
  commandOpen: boolean;
  onCommandOpenChange: (open: boolean) => void;
  domains: DomainListItem[];
  selectedDomain: string;
  dailyBrief: DailyResearchBrief | null;
  snapshot: MarketSnapshot | null;
  onNavigateView: (view: ViewKey) => void;
  onSelectDomain: (domainId: string) => void;
  onPickStock: (symbol: string) => void;
}

export function TerminalOverlays({
  view,
  commandOpen,
  onCommandOpenChange,
  domains,
  selectedDomain,
  dailyBrief,
  snapshot,
  onNavigateView,
  onSelectDomain,
  onPickStock,
}: TerminalOverlaysProps) {
  const stockShortcuts = useMemo<CommandPaletteStockShortcut[]>(() => {
    const list: CommandPaletteStockShortcut[] = [];
    for (const sig of dailyBrief?.priority_signals ?? []) {
      list.push({ code: sig.stock_code, name: sig.stock_name, note: `简报动作 · ${sig.action_label}` });
    }
    for (const quote of snapshot?.watch_quotes ?? []) {
      const code = String(quote.stock_code || '').trim();
      if (code) list.push({ code, name: String(quote.stock_name || ''), note: '关注标的' });
    }
    return list;
  }, [dailyBrief?.priority_signals, snapshot?.watch_quotes]);

  const dockItems = useMemo<FloatingDockItem[]>(() => [
    { id: 'workspace', label: '今日工作台', icon: <BarChart3 size={17} />, active: view === 'workspace', onClick: () => onNavigateView('workspace') },
    { id: 'discovery', label: '市场发现', icon: <Activity size={17} />, active: view === 'discovery', onClick: () => onNavigateView('discovery') },
    { id: 'domain', label: '领域研究', icon: <Network size={17} />, active: view === 'domain', onClick: () => onNavigateView('domain') },
    { id: 'stock', label: '个股研究', icon: <Target size={17} />, active: view === 'stock', onClick: () => onNavigateView('stock') },
    { id: 'news', label: '新闻情报', icon: <Newspaper size={17} />, active: view === 'news', onClick: () => onNavigateView('news') },
    { id: 'research', label: '研究跟踪', icon: <CalendarClock size={17} />, active: view === 'research', onClick: () => onNavigateView('research') },
    { id: 'backtest', label: '题材快检', icon: <LineChart size={17} />, active: view === 'backtest', onClick: () => onNavigateView('backtest') },
    { id: 'quant', label: '量化工作坊', icon: <Cpu size={17} />, active: view === 'quant', onClick: () => onNavigateView('quant') },
    { id: 'admin', label: '系统管理', icon: <Database size={17} />, active: view === 'admin', onClick: () => onNavigateView('admin') },
    { id: 'lab', label: '单 Agent 实验室', icon: <FlaskConical size={17} />, dividerBefore: true, onClick: () => { window.location.href = '/?tool=research-lab'; } },
    { id: 'cmd', label: 'Ctrl+K 命令搜索', icon: <Search size={17} />, onClick: () => onCommandOpenChange(true) },
  ], [view, onNavigateView, onCommandOpenChange]);

  return (
    <>
      <FloatingDock items={dockItems} />
      <CommandPalette
        open={commandOpen}
        onOpenChange={onCommandOpenChange}
        domains={domains}
        selectedDomain={selectedDomain}
        stockShortcuts={stockShortcuts}
        onNavigateView={onNavigateView}
        onSelectDomain={(domainId) => {
          onSelectDomain(domainId);
          const found = domains.find((d) => d.domain_id === domainId);
          toast.success(`已切换研究领域：${found?.name || domainId}`);
        }}
        onPickStock={(symbol) => {
          onPickStock(symbol);
          toast.info(`正在载入个股研究：${symbol}`);
        }}
        onOpenTool={(tool) => {
          window.location.href = `/?tool=${tool}`;
        }}
      />
    </>
  );
}
