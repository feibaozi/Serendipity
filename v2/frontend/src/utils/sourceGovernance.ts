export function sourceProbeCategoryLabel(category: string) {
  const labels: Record<string, string> = {
    broken_board: '炸板历史',
    market_breadth: '市场宽度',
    sector_daily: '板块历史',
    watch_quotes: '个股日线',
  };
  return labels[category] ?? category;
}

export function sourceProbeStatusLabel(status: string) {
  const labels: Record<string, string> = {
    queued: '排队中',
    running: '校验中',
    succeeded: '全部通过',
    partial: '部分通过',
    failed: '校验失败',
    not_configured: '未配置',
  };
  return labels[status] ?? status;
}

export function sourceComparisonStatusLabel(status: string) {
  const labels: Record<string, string> = {
    passed: '一致',
    warning: '发现差异',
    coverage_only: '仅覆盖校验',
    not_comparable: '暂不可比较',
    single_source: '单源可用',
    ready: '可运行',
    ready_with_warnings: '主源可用，第二源告警',
    blocked: '无可用来源',
    pending: '等待更多来源',
    network_blocked: '网络阻断，暂不可比',
  };
  return labels[status] ?? status;
}

export function sourceComparisonStatusClass(status: string) {
  if (status === 'passed' || status === 'ready') return 'passed';
  if (status === 'warning' || status === 'ready_with_warnings') return 'warning';
  if (status === 'blocked' || status === 'network_blocked') return 'failed';
  if (status === 'coverage_only') return 'pending';
  return 'pending';
}
