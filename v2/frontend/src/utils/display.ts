export function textValue(value: unknown, fallback = '-') {
  if (value === null || value === undefined || value === '') return fallback;
  return String(value);
}

export function numberValue(value: unknown, digits = 2) {
  if (value === null || value === undefined || value === '' || value === '-') return '-';
  if (typeof value === 'number' && Number.isFinite(value)) return value.toFixed(digits);
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : '-';
}

export function recordValue(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

export function historyDate(value: string | null | undefined) {
  if (!value) return '-';
  const normalized = String(value).trim();
  if (/^\d{8}$/.test(normalized)) {
    return `${normalized.slice(0, 4)}-${normalized.slice(4, 6)}-${normalized.slice(6, 8)}`;
  }
  return normalized.replace('T', ' ').slice(0, 19);
}

export function historyJobStatusLabel(status: string) {
  if (status === 'queued') return '排队中';
  if (status === 'running') return '运行中';
  if (status === 'succeeded') return '已完成';
  if (status === 'partial') return '部分成功';
  if (status === 'failed') return '失败';
  if (status === 'needs_review') return '待人工复核';
  return status || '-';
}

export function pipelineStatusLabel(status: string) {
  if (status === 'queued') return '排队中';
  if (status === 'running') return '运行中';
  if (status === 'succeeded') return '已完成';
  if (status === 'partial') return '部分成功';
  if (status === 'blocked') return '已阻断';
  if (status === 'failed') return '失败';
  return status || '-';
}

export function qualityCoverageStatusLabel(status: string | undefined) {
  if (status === 'pending') return '待计算';
  if (status === 'pending_calendar') return '待交易日历';
  if (status === 'calendar_missing') return '待补交易日历';
  if (status === 'calendar_out_of_range') return '区间无开市日';
  if (status === 'pending_rule') return '待覆盖规则';
  if (status === 'entity_only') return '实体覆盖';
  if (status === 'passed') return '正常';
  if (status === 'partial') return '部分通过';
  if (status === 'blocked') return '阻断';
  if (status === 'attention') return '需关注';
  if (status === 'missing') return '存在缺口';
  if (status === 'warning') return '预警';
  if (status === 'failed') return '异常';
  return status || '-';
}

export function rolloutActionLabel(action: string) {
  const labels: Record<string, string> = {
    select_valid_trade_date_for_core_acceptance: '选择有效开市日执行单日核心更新验收',
    review_recent_core_dates: '人工确认最近三个交易日的目标日门槛、市场宽度事实和快照一致性',
    repair_rolling_audit_attention_dates_separately: '对滚动审计中的关注日期单独创建修复或重试，不回写已通过目标日',
    keep_automatic_rollout_disabled: '继续保持自动调度和无人值守正式写入关闭',
    inspect_failed_date_hard_gate_reasons: '先查看失败日期对应运行记录的硬门槛原因',
    repair_or_rerun_failed_target_date: '修复或重跑失败目标日，并复核正式事实是否仍保持单行',
    verify_single_fact_row_after_retry: '失败日期全部通过前不进入人工放量确认',
    run_next_real_trade_date_core_acceptance: '继续对下一个真实交易日执行显式核心更新验收',
    run_next_daily_closeout: '继续执行下一个真实交易日的全市场闭环',
    inspect_daily_closeout_failed_dates: '查看每日闭环失败或阻断日期的阶段明细',
    rerun_failed_daily_closeout: '修复原因后重跑失败日期的每日闭环',
    review_daily_closeout_dates: '人工确认最近三个每日闭环的阶段状态和作用域一致性',
  };
  return labels[action] || action;
}

export function breadthFlagLabel(flag: string) {
  if (flag === 'derived_from_stock_daily_v2') return '由个股日线聚合计算';
  if (flag === 'source_capability_gap:broken_board_count') return '缺少历史炸板数来源';
  return flag;
}

export function breadthFlagClass(flag: string) {
  return flag.startsWith('source_capability_gap:') ? 'capability-gap' : 'provenance';
}
