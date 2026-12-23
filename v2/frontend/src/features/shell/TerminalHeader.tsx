import React, { lazy, Suspense, useCallback, useEffect, useMemo } from 'react';
import { motion } from 'motion/react';
import {
  AlertTriangle,
  BarChart3,
  Cpu,
  Globe2,
  Moon,
  Network,
  Newspaper,
  Search,
  Sparkles,
  Sun,
  Target,
} from 'lucide-react';
import type {
  DailyResearchBrief,
  DomainListItem,
  MarketEnvironmentData,
  MarketSnapshot,
} from '../../api/client';
import {
  FloatingDock,
  FluidTabs,
  MarketMarquee,
  toast,
  type FloatingDockItem,
  type MarqueeTickerItem,
} from '../../components/ui';
import { useTheme, type ThemeMode } from '../theme/ThemeProvider';
import { BackgroundTaskTray } from './BackgroundTaskTray';
import { DailyRitualGuide } from './DailyRitualGuide';
import { HistoryNavButtons, type HistoryNavButtonsProps } from './HistoryNavButtons';
import { ToolsAndOpsMenu } from './ToolsAndOpsMenu';
import { primaryZoneForView, viewLabels, type ViewKey } from './navigation';

const LazyCommandPalette = lazy(() => import('./CommandPalette'));
const LazyRibbonTitleBanner = lazy(() => import('./RibbonTitleBanner'));

const HEADER_ZONE_COLOR: Record<string, string> = {
  workspace: '#0d9488',
  discovery: '#0d9488',
  domain: '#0284c7',
  news: '#d97706',
  stock: '#4f46e5',
  research: '#4f46e5',
  backtest: '#4f46e5',
  quant: '#7c3aed',
  global_ref: '#0891b2',
  admin: '#334155',
};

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
  onNavigateView: (view: ViewKey) => void;
  historyNav?: HistoryNavButtonsProps;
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
  onNavigateView,
  historyNav,
}: TerminalHeaderProps) {
  const { theme, setTheme, reducedMotion } = useTheme();
  const displayTitle = isObjectResearch ? '标准对象研究' : viewLabels[view];
  const titleAccent = HEADER_ZONE_COLOR[view] ?? '#0d9488';

  const handleSpotMove = useCallback((e: React.MouseEvent<HTMLElement>) => {
    const el = e.currentTarget;
    const rect = el.getBoundingClientRect();
    el.style.setProperty('--mx', `${e.clientX - rect.left}px`);
    el.style.setProperty('--my', `${e.clientY - rect.top}px`);
  }, []);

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
      {
        id: 'dark',
        label: '暗夜',
        icon: (
          <motion.span
            className="inline-flex"
            animate={theme === 'dark' && !reducedMotion ? { rotate: [0, -14, 0] } : { rotate: 0 }}
            transition={{ duration: 0.45 }}
          >
            <Moon size={13} />
          </motion.span>
        ),
      },
      {
        id: 'light',
        label: '浅色',
        icon: (
          <motion.span
            className="inline-flex"
            animate={theme === 'light' && !reducedMotion ? { rotate: [0, 35, 0] } : { rotate: 0 }}
            transition={{ duration: 0.5 }}
          >
            <Sun size={13} />
          </motion.span>
        ),
      },
    ],
    [theme, reducedMotion],
  );

  return (
    <header className="terminal-topbar-wrap">
      <div className="terminal-topbar-inner">
        <div className="terminal-topbar-title">
          {historyNav && <HistoryNavButtons {...historyNav} />}
          <h1 className="sr-only">{displayTitle}</h1>
          <Suspense
            fallback={
              <div className="terminal-ribbon-fallback">
                <Sparkles size={15} style={{ color: titleAccent }} />
                <span>{displayTitle}</span>
              </div>
            }
          >
            <LazyRibbonTitleBanner title={displayTitle} accentHex={titleAccent} />
          </Suspense>
        </div>

        <div className="terminal-topbar-actions">
          <motion.button
            type="button"
            className="terminal-cmd-trigger terminal-kinetic-pill"
            onClick={onOpenCommandPalette}
            onMouseMove={handleSpotMove}
            whileHover={reducedMotion ? undefined : { y: -1.5, scale: 1.02 }}
            whileTap={reducedMotion ? undefined : { scale: 0.97 }}
            aria-label="打开全局命令搜索面板"
            title="全局命令与实体检索（Ctrl+K）"
            data-testid="terminal-cmd-trigger"
          >
            <span aria-hidden="true" className="terminal-pill-spot" />
            <Search size={14} className="terminal-pill-icon" />
            <span>全局直达</span>
            <kbd className="terminal-keycap">Ctrl+K</kbd>
          </motion.button>

          <BackgroundTaskTray />

          <DailyRitualGuide onNavigateView={onNavigateView} />

          <ToolsAndOpsMenu onNavigateView={onNavigateView} />

          <div className="terminal-theme-shell" data-theme-mode={theme}>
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
  onNavigateView,
  onSelectDomain,
  onPickStock,
}: TerminalOverlaysProps) {
  // Global Ctrl+K / Cmd+K shortcut
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        onCommandOpenChange(!commandOpen);
      }
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [commandOpen, onCommandOpenChange]);

  const activeZone = primaryZoneForView(view);

  const dockItems = useMemo<FloatingDockItem[]>(
    () => [
      { id: 'workspace', label: '盘面总控', icon: <BarChart3 size={17} />, active: activeZone === 'workspace', onClick: () => onNavigateView('workspace') },
      { id: 'domain', label: '产业图谱', icon: <Network size={17} />, active: activeZone === 'domain', onClick: () => onNavigateView('domain') },
      { id: 'news', label: '新闻情报', icon: <Newspaper size={17} />, active: activeZone === 'news', onClick: () => onNavigateView('news') },
      { id: 'stock', label: '个股验证', icon: <Target size={17} />, active: activeZone === 'stock', onClick: () => onNavigateView('stock') },
      { id: 'quant', label: '量化工作坊', icon: <Cpu size={17} />, active: activeZone === 'quant', onClick: () => onNavigateView('quant') },
      { id: 'global_ref', label: '外部参考', icon: <Globe2 size={17} />, active: activeZone === 'global_ref', onClick: () => onNavigateView('global_ref') },
      { id: 'cmd', label: 'Ctrl+K 全局直达', icon: <Search size={17} />, dividerBefore: true, onClick: () => onCommandOpenChange(true) },
    ],
    [activeZone, onNavigateView, onCommandOpenChange],
  );

  return (
    <>
      <FloatingDock items={dockItems} />
      {commandOpen && (
        <React.Suspense fallback={null}>
          <LazyCommandPalette
            open={commandOpen}
            onOpenChange={onCommandOpenChange}
            domains={domains}
            selectedDomain={selectedDomain}
            onNavigateView={onNavigateView}
            onSelectDomain={(domainId) => {
              onSelectDomain(domainId);
              const found = domains.find((d) => d.domain_id === domainId);
              toast.success(`已切换研究领域：${found?.name || domainId}`);
            }}
            onPickStock={(symbol) => {
              onPickStock(symbol);
              toast.info(`正在载入个股尽调：${symbol}`);
            }}
            onOpenTool={(tool) => {
              window.location.href = `/?tool=${tool}`;
            }}
          />
        </React.Suspense>
      )}
    </>
  );
}
