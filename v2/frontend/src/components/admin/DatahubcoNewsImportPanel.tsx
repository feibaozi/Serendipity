import { useState } from 'react';
import { Database } from 'lucide-react';
import { historyDate } from '../../utils/display';

function todayDateValue() {
  return new Date().toISOString().slice(0, 10);
}

type PipelineRun = {
  status?: string;
};

export function DatahubcoNewsImportPanel({
  pipelineRun,
  pipelineLoading,
  onStartPipeline,
}: {
  pipelineRun: PipelineRun | null;
  pipelineLoading: boolean;
  onStartPipeline: (tradeDate?: string, profile?: 'core_daily' | 'daily_closeout' | 'legacy', tasks?: string[], endDate?: string) => void;
}) {
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const isRunning = pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running';

  return (
    <div id='source-news-import' className='source-section-block source-section-daily'>
      <div className='source-section-heading'>
        <Database size={16} />
        <span>Datahubco 新闻历史导入</span>
        <small>按日期导入新闻事实并完成归档，不影响每日闭环</small>
      </div>
      <div className='core-daily-date-control'>
        <label htmlFor='datahubco-news-start-date'>导入日期范围</label>
        <div className='core-daily-date-control-row'>
          <input
            id='datahubco-news-start-date'
            type='date'
            value={startDate}
            max={todayDateValue()}
            onChange={(event) => setStartDate(event.target.value)}
          />
          <span className='muted'>至</span>
          <input
            id='datahubco-news-end-date'
            type='date'
            value={endDate}
            max={todayDateValue()}
            onChange={(event) => setEndDate(event.target.value)}
          />
        </div>
        <small>仅读取并写入 datahubco/news；按日分页、幂等入库并压缩归档，单次最多 31 个自然日。不会触发评分、LLM 或 Obsidian。</small>
        <button
          type='button'
          className='quiet-button'
          disabled={isRunning || !startDate || !endDate}
          onClick={() => {
            if (window.confirm(`将导入 ${historyDate(startDate)} 至 ${historyDate(endDate)} 的 Datahubco 新闻，并写入新闻事实层。确定继续吗？`)) {
              onStartPipeline(startDate, 'legacy', ['datahubco_news_import'], endDate);
            }
          }}
        >
          <Database size={15} />
          导入新闻事实
        </button>
      </div>
    </div>
  );
}
