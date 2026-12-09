import type { EChartsCoreOption } from 'echarts/core';

export type ChartRuntime = Pick<typeof import('echarts/core'), 'init'>;
export type { EChartsCoreOption };
