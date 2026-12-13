import { useEffect, useMemo, useState } from 'react';
import { Command } from 'cmdk';
import {
  Activity,
  BarChart3,
  CalendarClock,
  Cpu,
  Database,
  FlaskConical,
  Layers,
  LineChart,
  Moon,
  Network,
  Newspaper,
  Plus,
  Search,
  Sparkles,
  Sun,
  Target,
  Volume2,
  VolumeX,
} from 'lucide-react';
import type { DomainListItem } from '../../api/client';
import type { ViewKey } from '../../features/shell/navigation';
import { useTheme } from '../../features/theme/ThemeProvider';
import { SoundEngine } from './SoundEngine';

export interface CommandPaletteStockShortcut {
  code: string;
  name?: string | null;
  note?: string;
}

export interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  domains: DomainListItem[];
  selectedDomain: string;
  stockShortcuts?: CommandPaletteStockShortcut[];
  onNavigateView: (view: ViewKey) => void;
  onSelectDomain: (domainId: string) => void;
  onPickStock: (symbol: string) => void;
  onOpenTool: (tool: 'visual-workbench' | 'research-lab') => void;
}

const VIEW_COMMANDS: Array<{ id: ViewKey; label: string; hint: string; keywords: string }> = [
  { id: 'workspace', label: '今日工作台 · 每日投研简报', hint: '视图', keywords: 'workspace brief daily 简报 情绪 宽度' },
  { id: 'discovery', label: '市场发现 · 东财 1,094 板块', hint: '视图', keywords: 'discovery sector board 板块 异动 发现' },
  { id: 'domain', label: '领域研究 · 题材与产业链', hint: '视图', keywords: 'domain theme chain 领域 题材 产业链' },
  { id: 'stock', label: '个股研究 · QDC K线与五维雷达', hint: '视图', keywords: 'stock kline radar profile 个股 茅台 雷达' },
  { id: 'news', label: '新闻情报 · 收件箱与盘后轻导航', hint: '视图', keywords: 'news inbox eod 新闻 情报 轻导航' },
  { id: 'research', label: '研究跟踪 · 项目与结算复盘', hint: '视图', keywords: 'research projects settlement 研究 跟踪 结算' },
  { id: 'backtest', label: '题材快检 · 静态篮子与归因', hint: '视图', keywords: 'backtest return hfq 题材 快检 回测 复盘 归因' },
  { id: 'quant', label: '量化工作坊 · 因子库与单因子检验', hint: '视图', keywords: 'quant studio factor ic barra 量化 工作坊 因子 检验' },
  { id: 'admin', label: '系统管理 · QDC 水位与盘后更新', hint: '管理', keywords: 'admin qdc watermark eod 管理 水位 更新' },
];

function extractSixDigitCode(input: string): string | null {
  const match = input.trim().match(/(?:^|[^0-9])(\d{6})(?:[^0-9]|$)/);
  return match ? match[1] : null;
}

export function CommandPalette({
  open,
  onOpenChange,
  domains,
  selectedDomain,
  stockShortcuts = [],
  onNavigateView,
  onSelectDomain,
  onPickStock,
  onOpenTool,
}: CommandPaletteProps) {
  const [search, setSearch] = useState('');
  const { theme, toggleTheme, reducedMotion, toggleReducedMotion, soundEnabled, toggleSound } = useTheme();

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        onOpenChange(!open);
      } else if (event.key === 'Escape' && open) {
        event.preventDefault();
        onOpenChange(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onOpenChange]);

  useEffect(() => {
    if (!open) setSearch('');
  }, [open]);

  const directCode = useMemo(() => extractSixDigitCode(search), [search]);

  const mergedStocks = useMemo(() => {
    const map = new Map<string, CommandPaletteStockShortcut>();
    const defaults: CommandPaletteStockShortcut[] = [
      { code: '600519', name: '贵州茅台', note: 'QDC 标杆验证股' },
      { code: '300308', name: '中际旭创', note: 'AI 服务器核心标的' },
      { code: '000001', name: '平安银行', note: '主板权重样本' },
      { code: '300750', name: '宁德时代', note: '创业板权重样本' },
    ];
    for (const item of [...stockShortcuts, ...defaults]) {
      const clean = item.code.replace(/\.(SH|SZ|BJ|XSHG|XSHE)$/i, '');
      if (/^\d{6}$/.test(clean) && !map.has(clean)) {
        map.set(clean, { ...item, code: clean });
      }
    }
    return Array.from(map.values()).slice(0, 8);
  }, [stockShortcuts]);

  if (!open) return null;

  const runAndClose = (fn: () => void) => {
    SoundEngine.play('tick');
    onOpenChange(false);
    fn();
  };

  return (
    <div
      className="cmdk-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="全局命令搜索面板"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onOpenChange(false);
      }}
    >
      <div className="cmdk-dialog">
        <Command label="全局命令搜索" shouldFilter>
          <div
            className="flex items-center gap-2.5 px-4 border-b"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            <Search size={16} style={{ color: 'var(--fg-muted)', flexShrink: 0 }} />
            <Command.Input
              autoFocus
              value={search}
              onValueChange={setSearch}
              placeholder="输入 6 位股票代码（如 600519）、视图名、领域或切换主题…"
            />
            <kbd
              className="px-1.5 py-0.5 rounded border text-xs font-mono shrink-0"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}
            >
              ESC
            </kbd>
          </div>

          <Command.List>
            <Command.Empty>未匹配命令；输入任意 6 位股票代码（如 600519）可直接跳转个股研究。</Command.Empty>

            {directCode && (
              <Command.Group heading="直达个股研究">
                <Command.Item
                  value={`jump-stock-${directCode} ${search}`}
                  onSelect={() => runAndClose(() => onPickStock(directCode))}
                >
                  <span className="flex items-center gap-2 font-semibold">
                    <Target size={15} />
                    打开个股研究：{directCode}
                  </span>
                  <span className="text-xs font-mono opacity-75">stock_fact_rule_v3</span>
                </Command.Item>
              </Command.Group>
            )}

            <Command.Group heading="主工作台视图">
              {VIEW_COMMANDS.map((item) => (
                <Command.Item
                  key={item.id}
                  value={`${item.label} ${item.keywords}`}
                  onSelect={() => runAndClose(() => onNavigateView(item.id))}
                >
                  <span className="flex items-center gap-2">
                    {item.id === 'workspace' && <BarChart3 size={15} />}
                    {item.id === 'discovery' && <Activity size={15} />}
                    {item.id === 'domain' && <Network size={15} />}
                    {item.id === 'stock' && <Target size={15} />}
                    {item.id === 'news' && <Newspaper size={15} />}
                    {item.id === 'research' && <CalendarClock size={15} />}
                    {item.id === 'backtest' && <LineChart size={15} />}
                    {item.id === 'quant' && <Cpu size={15} />}
                    {item.id === 'admin' && <Database size={15} />}
                    <span>{item.label}</span>
                  </span>
                  <span className="text-xs opacity-70">{item.hint}</span>
                </Command.Item>
              ))}
            </Command.Group>

            <Command.Group heading="独立工具工作台">
              <Command.Item
                value="图谱工作台 visual-workbench 3d graph 对象"
                onSelect={() => runAndClose(() => onOpenTool('visual-workbench'))}
              >
                <span className="flex items-center gap-2">
                  <Network size={15} />
                  <span>打开图谱工作台（Visual Workbench）</span>
                </span>
                <span className="text-xs font-mono opacity-70">?tool=visual-workbench</span>
              </Command.Item>
              <Command.Item
                value="量化研究实验室 research-lab single agent 单agent"
                onSelect={() => runAndClose(() => onOpenTool('research-lab'))}
              >
                <span className="flex items-center gap-2">
                  <FlaskConical size={15} />
                  <span>打开单 Agent 量化研究实验室</span>
                </span>
                <span className="text-xs font-mono opacity-70">?tool=research-lab</span>
              </Command.Item>
              <Command.Item
                value="新建研究 新建单agent研究 new research session 命题"
                onSelect={() =>
                  runAndClose(() => {
                    window.location.href = '/?tool=research-lab&action=new';
                  })
                }
              >
                <span className="flex items-center gap-2">
                  <Plus size={15} />
                  <span>新建单 Agent 研究会话</span>
                </span>
                <span className="text-xs font-mono opacity-70">?tool=research-lab&amp;action=new</span>
              </Command.Item>
            </Command.Group>

            <Command.Group heading="快捷个股直达">
              {mergedStocks.map((stock) => (
                <Command.Item
                  key={stock.code}
                  value={`${stock.code} ${stock.name || ''} ${stock.note || ''} stock 个股`}
                  onSelect={() => runAndClose(() => onPickStock(stock.code))}
                >
                  <span className="flex items-center gap-2">
                    <Target size={14} />
                    <span className="font-mono font-bold">{stock.code}</span>
                    <span>{stock.name || '个股研究'}</span>
                  </span>
                  <span className="text-xs opacity-70">{stock.note || '个股研究'}</span>
                </Command.Item>
              ))}
            </Command.Group>

            {domains.length > 0 && (
              <Command.Group heading="切换研究领域">
                {domains.map((domain) => (
                  <Command.Item
                    key={domain.domain_id}
                    value={`domain 领域 ${domain.domain_id} ${domain.name}`}
                    onSelect={() => runAndClose(() => onSelectDomain(domain.domain_id))}
                  >
                    <span className="flex items-center gap-2">
                      <Layers size={14} />
                      <span>{domain.name}</span>
                      <span className="text-xs font-mono opacity-65">{domain.domain_id}</span>
                    </span>
                    {domain.domain_id === selectedDomain && (
                      <span className="text-xs font-semibold">当前</span>
                    )}
                  </Command.Item>
                ))}
              </Command.Group>
            )}

            <Command.Group heading="终端外观与无障碍">
              <Command.Item
                value="theme dark light 主题 暗夜 浅色 切换"
                onSelect={() => runAndClose(toggleTheme)}
              >
                <span className="flex items-center gap-2">
                  {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
                  <span>{theme === 'dark' ? '切换至浅色专业研报主题（Light）' : '切换至暗夜金融终端主题（Dark）'}</span>
                </span>
                <span className="text-xs opacity-70">{theme === 'dark' ? 'Dark → Light' : 'Light → Dark'}</span>
              </Command.Item>
              <Command.Item
                value="reduced motion 减弱动效 无障碍 动画"
                onSelect={() => runAndClose(toggleReducedMotion)}
              >
                <span className="flex items-center gap-2">
                  <Sparkles size={15} />
                  <span>{reducedMotion ? '恢复标准物理动效' : '开启「减弱动效」无障碍模式'}</span>
                </span>
                <span className="text-xs opacity-70">{reducedMotion ? '已减弱' : '标准'}</span>
              </Command.Item>
              <Command.Item
                value="sound audio 音效 提示音 静音"
                onSelect={() => runAndClose(toggleSound)}
              >
                <span className="flex items-center gap-2">
                  {soundEnabled ? <Volume2 size={15} /> : <VolumeX size={15} />}
                  <span>{soundEnabled ? '关闭交互合成提示音' : '开启交互合成提示音（Web Audio）'}</span>
                </span>
                <span className="text-xs opacity-70">{soundEnabled ? '开' : '关'}</span>
              </Command.Item>
            </Command.Group>
          </Command.List>
        </Command>
      </div>
    </div>
  );
}
