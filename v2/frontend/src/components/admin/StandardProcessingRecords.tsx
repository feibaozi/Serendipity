import { useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react';
import { fetchStandardProcessingRecords, fetchStandardProcessingDetail, collectOriginal, retryPersonalDelivery,
  type PersonalDelivery,
  type StandardProcessingRecords as Records, type StandardProcessingDetail } from '../../api/client';
import { shanghaiToday } from '../TextObservationDate';
import { AdminTaskDrawer } from './AdminTaskDrawer';

const stateLabels: Record<string,string> = { complete:'已完成', pending:'待完成', no_entry:'无入口候选',
  succeeded:'已完成', failed:'失败', queued:'排队中', running:'执行中', missing:'未生成',
  related:'关联',unknown:'待研究',excluded:'排除' };

function ProcessingDetail({ runKey }: { runKey: string }) {
  const [data,setData] = useState<StandardProcessingDetail | null>(null);
  const [error,setError] = useState('');
  const [delivery,setDelivery] = useState<PersonalDelivery | null>(null);
  const [collectionError,setCollectionError] = useState('');
  const [collecting,setCollecting] = useState(false);
  async function collect() {
    if (!data?.source_version || collecting) return;
    setCollecting(true); setCollectionError('');
    try {
      const result = delivery?.status === 'delivery_failed'
        ? await retryPersonalDelivery(delivery.id,delivery.version)
        : await collectOriginal(runKey,data.source_version);
      if(!result.ok || !result.data) {
        const messages: Record<string,string> = {
          source_version_changed_reload:'正文已更新，请重新打开详情后收藏。',
          personal_library_not_configured:'知识库投递尚未配置。',
          full_text_required:'当前未保存完整正文。',
        };
        throw new Error(messages[result.error || ''] || '收藏失败，请稍后重试。');
      }
      setDelivery(result.data);
    } catch(e) { setCollectionError(String(e)); }
    finally { setCollecting(false); }
  }
  useEffect(() => {
    let active=true;
    fetchStandardProcessingDetail(runKey).then(r => {
      if (!active) return;
      if (!r.ok || !r.data) throw new Error(r.error || '读取处理详情失败');
      setData(r.data);
    }).catch(e => { if(active) setError(String(e)); });
    return () => { active=false; };
  },[runKey]);
  if(error) return <p role="alert">{error}</p>;
  if(!data) return <p role="status">正在读取详情…</p>;
  return <div className="processing-detail">
    {data.source_changed && <p role="status">原文已更新，以下显示最新库内正文。原处理结果适用于旧版，请重新处理后查看分析。</p>}
    {data.news?.content?.trim() && <div className="action-row">
      <button type="button" disabled={collecting || !data.collection_enabled || delivery?.status==='delivered'} onClick={collect}>
        {collecting ? '正在收藏并投递…' : delivery?.status==='delivered' ? '已收藏并投递' : delivery?.status==='delivery_failed' ? '重试投递' : '收藏原文并投递'}
      </button>
      {!data.collection_enabled && <small>知识库投递尚未配置</small>}
      {delivery?.status==='delivery_failed' && <small role="status">已收藏，投递失败。可重试投递。</small>}
      {collectionError && <p role="alert">{collectionError}</p>}
    </div>}
    <details><summary>{data.news?.content ? '库内正文' : '库内摘要'}</summary>
      <p className="processing-source-text">{data.news?.content || data.news?.summary || '没有保存正文或摘要。'}</p>
    </details>
    {!data.source_changed && !data.objects.length && <p>{data.screening_status==='no_entry' ? '本范围无入口候选，未调用导航模型。' : '尚无候选对象。'}</p>}
    {data.objects.map(object => <details key={object.object_id}>
      <summary><strong>{object.object_name}</strong> · {stateLabels[object.status] || object.status}</summary>
      {object.status==='unknown' && <p>尚未确认关联。</p>}
      {object.groups.map((group,index) => <div key={index}><strong>{({positive:'正向',negative:'负向',neutral:'中性',uncertain:'方向未明'} as Record<string,string>)[group.direction]}</strong>
        <p>{group.path}</p>{group.condition && <p>条件：{group.condition}</p>}</div>)}
    </details>)}
    <details><summary>记录标识</summary><small>新闻 {data.news_id}<br />处理范围 {data.run_key}</small></details>
  </div>;
}

export function StandardProcessingRecords() {
  const [publishedDate,setPublishedDate] = useState('');
  const [source,setSource] = useState('');
  const [offset,setOffset] = useState(0);
  const [revision,setRevision] = useState(0);
  const [data,setData] = useState<Records | null>(null);
  const [error,setError] = useState('');
  const [selected,setSelected] = useState('');
  const selectedRecord=data?.records.find(record => record.run_key===selected);
  useEffect(() => {
    let active=true;
    setData(null); setError(''); setSelected('');
    fetchStandardProcessingRecords(publishedDate,source,offset).then(r => {
      if(!active) return;
      if(!r.ok || !r.data) throw new Error(r.error || '读取处理记录失败');
      setData(r.data);
    }).catch(e => { if(active) setError(String(e)); });
    return () => { active=false; };
  },[publishedDate,source,offset,revision]);
  return <section className="processing-records" aria-label="定向文本处理记录">
    <div className="filter-row">
      <label>新闻发布日期<input type="date" value={publishedDate} max={shanghaiToday()} onChange={e => {setPublishedDate(e.target.value);setOffset(0);}} /></label>
      <label>新闻来源<select value={source} onChange={e => {setSource(e.target.value);setOffset(0);}}>
        <option value="">全部来源</option>{(data?.sources || (source ? [source] : [])).map(s => <option key={s} value={s}>{s}</option>)}
      </select></label>
      <button className="quiet-button" type="button" disabled={!data && !error} onClick={() => setRevision(r => r+1)}><RefreshCw size={15} />刷新记录</button>
    </div>
    {error ? <p role="alert">{error}</p> : !data ? <p role="status">正在读取处理记录…</p> : <>
      <p className="muted">已保存处理范围 {data.total} 条</p>
      {!data.records.length && <p>当前筛选范围没有处理记录。</p>}
      {data.records.map(record => <article key={record.run_key} className="processing-record">
        <button type="button" className="processing-record-toggle" aria-expanded={selected===record.run_key}
          aria-haspopup="dialog" onClick={() => setSelected(record.run_key)}>
          <span><strong>{record.title}</strong><small>{record.published_at} · {record.source_id}</small></span>
          {selected===record.run_key ? <ChevronLeft size={16} /> : <ChevronRight size={16} />}
        </button>
        <div className="processing-record-status"><span>筛选 {stateLabels[record.screening_status] || record.screening_status}</span>
          <span>导航 {record.navigation_succeeded}/{record.target_count}</span>
          <span>定向消费 {stateLabels[record.consumption_status] || record.consumption_status}</span>
          <span>关联 {record.related_count} · 待研究 {record.unknown_count} · 排除 {record.excluded_count}</span></div>
      </article>)}
      <div className="action-row processing-pagination">
        <button type="button" className="quiet-button" aria-label="上一页处理记录" disabled={!offset} onClick={() => setOffset(Math.max(0,offset-20))}><ChevronLeft size={16} /></button>
        <span>{data.total ? `${offset+1}–${Math.min(offset+20,data.total)}` : '0'} / {data.total}</span>
        <button type="button" className="quiet-button" aria-label="下一页处理记录" disabled={offset+20>=data.total} onClick={() => setOffset(offset+20)}><ChevronRight size={16} /></button>
      </div>
    </>}
    <AdminTaskDrawer open={Boolean(selectedRecord)} title={selectedRecord?.title || '文本处理详情'}
      subtitle="已保存的定向处理范围" onClose={() => setSelected('')}>
      {selectedRecord && <ProcessingDetail key={selected} runKey={selected} />}
    </AdminTaskDrawer>
  </section>;
}
