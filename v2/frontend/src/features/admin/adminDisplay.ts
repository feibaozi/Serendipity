import type { AuditItem, AuditJob } from '../../api/client';

const categoryLabels: Record<string, string> = {
  stock_basic: '股票基础信息',
  stock_daily: '日行情',
  financial: '财务数据',
  realtime_quote: '实时行情',
  sector_daily: '板块行情',
  market_breadth: '市场宽度',
  capital_events: '资金事件',
  news_policy: '新闻政策',
  commodity_overseas: '商品海外',
  llm_json: 'LLM JSON',
};

const statusLabels: Record<string, string> = {
  passed: '通过',
  degraded: '降级',
  failed: '失败',
  skipped: '跳过',
};

export function categoryLabel(category: string) {
  return categoryLabels[category] ?? category;
}

export function statusLabel(status: string) {
  return statusLabels[status] ?? status;
}

function sourceId(item: AuditItem) {
  return item.endpoint ? `${item.provider}/${item.endpoint}` : item.provider;
}

export function sourceItem(items: AuditItem[], source: string | null) {
  if (!source) return undefined;
  return items.find((item) => sourceId(item) === source);
}

export function jobStatusLabel(status: string | undefined) {
  if (status === 'queued') return '排队中';
  if (status === 'running') return '运行中';
  if (status === 'succeeded') return '已完成';
  if (status === 'failed') return '失败';
  return '-';
}

export function isActiveJob(job: AuditJob | null) {
  return job?.status === 'queued' || job?.status === 'running';
}
