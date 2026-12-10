import {Component, lazy, Suspense, useEffect, useMemo, useState, useRef, type ReactNode} from 'react';
import type {Trace} from '../components/workbench/WorkflowView';
import {ArrowLeft, ChevronLeft, ChevronRight, Maximize, Moon, RotateCcw, Sun, X} from 'lucide-react';
import {readWorkbench, type ArticleRecord, type WorkbenchGraph} from '../api/workbench';
import {useTheme} from '../features/theme/ThemeProvider';
import './visualWorkbench.css';
import {impactMarks, directionNames} from '../components/workbench/semantics';
import {nodeColor} from '../components/workbench/layout';

const GraphCanvas = lazy(() => import('../components/workbench/GraphCanvas'));
const GraphCanvas2D = lazy(() => import('../components/workbench/GraphCanvas2D'));
const WorkflowView = lazy(() => import('../components/workbench/WorkflowView'));
const LiveWorkflow = lazy(() => import('../components/workbench/LiveWorkflow'));
class CanvasBoundary extends Component<{children: ReactNode}, {failed: boolean}> {
  state = {failed: false};
  static getDerivedStateFromError() {return {failed: true};}
  render() {return this.state.failed ? <p role="alert">三维画布不可用；仍可从对象列表查看详情。</p> : this.props.children;}
}
const directions = directionNames;

export default function VisualWorkbench() {
  const {theme, toggleTheme} = useTheme();
  const initial = new URLSearchParams(location.search);
  const [run, setRun] = useState(initial.get('run_key') || '');
  const [domain, setDomain] = useState(initial.get('domain_id') || '');
  const [selected, setSelected] = useState(initial.get('selected') || '');
  const [chainSelected,setChainSelected]=useState(initial.get('node_id') || '');
  const [view,setView]=useState(['chain','workflow','live'].includes(initial.get('graph_view')||'')?initial.get('graph_view')!:'global');
  const [layout,setLayout]=useState(initial.get('layout')==='2d'?'2d':'3d');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(Number(initial.get('news_offset'))||0);
  const [taskOffset,setTaskOffset]=useState(Number(initial.get('task_offset'))||0);
  const [taskKey,setTaskKey]=useState(initial.get('task_key')||'');
  const [trace,setTrace]=useState<Trace|null>(null);
  const restoring=useRef(false), mounted=useRef(false);
  useEffect(()=>{const restore=()=>{const p=new URLSearchParams(location.search);restoring.current=true;
    setRun(p.get('run_key')||'');setDomain(p.get('domain_id')||'');setSelected(p.get('selected')||'');setChainSelected(p.get('node_id')||'');
    setView(p.get('graph_view')||'global');setLayout(p.get('layout')==='2d'?'2d':'3d');setOffset(Number(p.get('news_offset'))||0);setTaskOffset(Number(p.get('task_offset'))||0);setTaskKey(p.get('task_key')||'');
  };window.addEventListener('popstate',restore);return()=>window.removeEventListener('popstate',restore);},[]);
  useEffect(()=>{setTrace(null);if(!run||!taskKey)return;const c=new AbortController();
    readWorkbench<Trace>(`trace?${new URLSearchParams({run_key:run,offset:String(taskOffset)})}`,c.signal).then(setTrace).catch(e=>{if(!c.signal.aborted)setError(String(e));});return()=>c.abort();
  },[run,taskKey,taskOffset]);
  const [articles, setArticles] = useState<{records: ArticleRecord[]; total: number} | null>(null);
  const [baseData, setData] = useState<WorkbenchGraph | null>(null);
  const [liveArticle,setLiveArticle]=useState<WorkbenchGraph['article']>(null);
  const data=useMemo(()=>baseData ? {...baseData,article:liveArticle?.run_key===run?liveArticle:baseData.article}:null,[baseData,liveArticle,run]);
  const [error, setError] = useState('');
  const [listError, setListError] = useState('');
  const [reset, setReset] = useState(0);
  useEffect(() => {
    const controller = new AbortController(); setArticles(null); setListError('');
    readWorkbench<{records: ArticleRecord[]; total: number}>(`articles?offset=${offset}`, controller.signal)
      .then(setArticles).catch(e => {if (!controller.signal.aborted) setListError(String(e));});
    return () => controller.abort();
  }, [offset]);
  useEffect(() => {
    const controller = new AbortController(); setData(null); setError('');
    readWorkbench<WorkbenchGraph>(`graph${run ? `?run_key=${encodeURIComponent(run)}` : ''}`, controller.signal)
      .then(setData)
      .catch(e => {if (!controller.signal.aborted) setError(String(e));});
    return () => controller.abort();
  }, [run]);
  useEffect(() => {
    const params = new URLSearchParams({tool: 'visual-workbench'});
    if (run) params.set('run_key',run); if (domain) params.set('domain_id',domain); if (selected) params.set('selected',selected);
    params.set('graph_view',view);params.set('layout',layout);if(chainSelected)params.set('node_id',chainSelected);
    if(offset)params.set('news_offset',String(offset));if(taskOffset)params.set('task_offset',String(taskOffset));if(taskKey)params.set('task_key',taskKey);
    if(restoring.current){restoring.current=false;return;}
    const url=`?${params}`;
    if(!mounted.current){history.replaceState(null,'',url);mounted.current=true;}
    else if(location.search!==url)history.pushState(null,'',url);
  }, [run,domain,selected,view,layout,chainSelected,offset,taskOffset,taskKey]);
  const task=trace?.tasks.items.find(t=>t.task_key===taskKey);
  const focusedEdge=task?.edge_id ? data?.edges.find(e=>e.id===task.edge_id && e.source===task.source_id && e.target===task.target_id) : undefined;
  function chooseRun(key:string){setRun(key);setTaskOffset(0);setTaskKey('');setSelected('');setChainSelected('');}
  const domains = data?.chains.map(c=>c.domain_id) || [];
  const chain = data?.chains.find(c=>c.domain_id===domain);
  const nodes = useMemo(() => view==='chain' ? data?.chains.find(c=>c.domain_id===domain)?.nodes || [] : data?.nodes.filter(n => !domain || data.bindings.some(b => b.domain_id === domain && b.object_id === n.id)) || [],[data,domain,view]);
  const edges = useMemo(() => view==='chain' ? data?.chains.find(c=>c.domain_id===domain)?.edges || [] : data?.edges.filter(e => nodes.some(n=>n.id===e.source) && nodes.some(n=>n.id===e.target)) || [],[data,domain,view,nodes]);
  const marks=useMemo(()=>impactMarks(data?.article || null),[data]);
  const highlights = useMemo(() => new Map(nodes.filter(n=>n.object_id && marks.has(n.object_id)).map(n=>[n.id,marks.get(n.object_id!)!])), [marks,nodes]);
  const node = view==='workflow' ? undefined : view==='chain' ? nodes.find(n=>n.id===chainSelected && (!selected || n.object_id===selected)) || nodes.find(n=>n.object_id===selected) : data?.nodes.find(n => n.id === selected);
  const displaySelected = node?.id || '';
  function chooseNode(id:string) {const chosen=nodes.find(n=>n.id===id);setTaskKey('');setChainSelected(view==='chain'?id:'');setSelected(chosen?.object_id || '');}
  function chooseView(next:string) {setView(next);setChainSelected('');if(next==='chain' && !domain)setDomain(domains[0] || '');}
  function clearSelection(){setSelected('');setChainSelected('');}
  const impact = data?.article?.objects.find(o => o.object_id === selected);
  if(view==='live')return <main className="workbench"><button onClick={()=>setView('global')}>返回图谱</button><Suspense fallback={<p>加载中</p>}><LiveWorkflow/></Suspense></main>;
  return <main className="workbench">
    <header className="wb-header"><a href="/" title="返回平台" aria-label="返回平台"><ArrowLeft size={20}/></a><h1>图谱工作台</h1><span>只读</span>
      <button title={theme === 'dark' ? '切换浅色研报主题' : '切换暗夜终端主题'} aria-label="切换主题" onClick={toggleTheme}>{theme === 'dark' ? <Sun size={17}/> : <Moon size={17}/>}</button>
      <button title="重置视角" aria-label="重置视角" onClick={() => {clearSelection();setReset(v=>v+1);}}><RotateCcw size={18}/></button>
      <button title="全屏切换" aria-label="全屏切换" onClick={() => {const task = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); task.catch(e=>setError(String(e)));}}><Maximize size={18}/></button>
    </header>
    <div className="wb-toolbar">
      <button onClick={()=>setView('live')}>实时流水线</button>
      <div className="wb-segments" role="group" aria-label="图谱视图"><button aria-pressed={view==='global'} onClick={()=>chooseView('global')}>匹配网络</button><button aria-pressed={view==='chain'} onClick={()=>chooseView('chain')}>产业链</button><button aria-pressed={view==='workflow'} onClick={()=>chooseView('workflow')}>新闻流程</button></div>
      {view!=='workflow' && <>
      <div className="wb-segments" role="group" aria-label="阅读模式"><button aria-pressed={layout==='3d'} onClick={()=>setLayout('3d')}>三维</button><button aria-pressed={layout==='2d'} onClick={()=>setLayout('2d')}>二维</button></div>
      <label>领域 <select value={domain} onChange={e=>{setDomain(e.target.value);setChainSelected('');}}>{view==='global' ? <option value="">全局对象</option> : <option value="" disabled>选择领域</option>}{domains.map(d=><option key={d}>{d}</option>)}</select></label>
      <label>对象 <input type="search" placeholder="搜索名称" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      <span>{data ? `${nodes.length} ${view==='chain'?'研究节点':'标准对象'} · ${edges.length} ${view==='chain'?'层级边':'业务边'} · 图版本 ${data.revision ?? '未记录'}` : '加载中'}</span>
      </>}
    </div>
    {(error || listError) && <p role="alert">{error || listError}</p>}
    {view==='chain' && data && (!chain || chain.status!=='ready') && <p role="status" className="wb-notice">该范围的产业链版本不可用，未用当前配置替代历史结构。</p>}
    {view==='chain' && !!chain?.missing_edge_count && <p className="wb-notice">{chain.missing_edge_count} 条层级引用缺少端点，未补造节点。</p>}
    {selected && !nodes.some(n=>n.object_id===selected) && <p className="wb-notice">当前领域未绑定选中的标准对象。</p>}
    <div className={`wb-body ${view==='workflow'?'wb-workflow':''}`}>
      <aside className="wb-sidebar" aria-label="新闻与对象">
        <div className="wb-news">
        <h2>已保存新闻</h2><button className="wb-text" onClick={()=>chooseRun('')} aria-pressed={!run}>当前发布图</button>
        {run && !articles?.records.some(a=>a.run_key===run) && <p>已选择其他页新闻</p>}
        {articles ? articles.records.map(a=><button className="wb-article" key={a.run_key} aria-pressed={run===a.run_key} onClick={()=>chooseRun(a.run_key)}>{a.title}<small>{a.published_at.slice(0,10)} · 关联 {a.related_count} · 待研究 {a.unknown_count}</small></button>) : <p>加载中…</p>}
        <div className="wb-paging"><button aria-label="上一页新闻" disabled={offset===0} onClick={()=>setOffset(v=>v-20)}><ChevronLeft size={18}/></button><span>{offset+1} / {articles?.total ?? '…'}</span><button aria-label="下一页新闻" disabled={!articles || offset+20>=articles.total} onClick={()=>setOffset(v=>v+20)}><ChevronRight size={18}/></button></div>
        </div><div className="wb-objects"><h2>{view==='chain'?'研究节点':'对象列表'}</h2>{nodes.filter(n=>n.name.toLowerCase().includes(query.toLowerCase())).map(n=><button key={n.id} className="wb-object" aria-pressed={displaySelected===n.id} onClick={()=>chooseNode(n.id)}><span style={{color: nodeColor(n,displaySelected,highlights,!!data?.article)}}>●</span> {n.name}{view==='chain' && <small>{n.layer_name || `层级 ${n.layer ?? '未记录'}`} · {n.binding_status==='bound'?'已绑定':n.binding_status==='structural'?'结构分组':'未绑定'}</small>}{data?.article && <small>{highlights.get(n.id)?.label || '无最终影响记录'}</small>}</button>)}</div>
      </aside>
      <section className="wb-stage" aria-label="图谱">
        {view==='workflow' ? <Suspense fallback={<p>加载流程…</p>}><WorkflowView runKey={run} graph={data} onSnapshot={setLiveArticle} offset={taskOffset} setOffset={setTaskOffset} onTask={(key,id)=>{setTaskKey(key);setSelected(id);setChainSelected('');setDomain('');setView('global');setLayout('2d');}} onObject={id=>{setTaskKey('');setSelected(id);setChainSelected('');setDomain('');setView('global');}}/></Suspense> : data ? <CanvasBoundary key={layout}><Suspense fallback={<p>加载画布…</p>}>{layout==='3d'
          ? <GraphCanvas nodes={nodes} edges={edges} selected={displaySelected} highlights={highlights} newsMode={!!data.article} onSelect={chooseNode} reset={reset} layered={view==='chain'}/>
          : <GraphCanvas2D key={`${view}/${domain}/${run}/${reset}`} nodes={nodes} edges={edges} focusedEdge={view==='global' ? focusedEdge?.id : undefined} selected={displaySelected} highlights={highlights} newsMode={!!data.article} onSelect={chooseNode} layered={view==='chain'}/>}</Suspense></CanvasBoundary> : <p role="status">{error ? '图谱不可用' : '加载图谱…'}</p>}
        {view!=='workflow' && <div className="wb-legend">{data?.article?'红：正向　绿：负向　紫：双向　蓝灰：中性　赭黄：不确定/多方向　灰：待研究/排除/无记录（见对象状态）　放大：选中':'蓝：产业对象　紫：公司终点　灰：结构分组　金：选中'}<br/>{view==='chain'?'产业链层级边':'潜在业务边'}（非最终影响路径）{focusedEdge && view==='global'?' · 橙边：已存筛选记录定位':''}{displaySelected ? ' · 仅显示选中节点邻接边' : ''}</div>}
      </section>
      {node && <aside className="wb-details" aria-label="对象详情"><button className="wb-close" aria-label="关闭详情" onClick={clearSelection}><X size={18}/></button><h2>{node.name}</h2><p>{node.definition}</p>
        {taskKey && <section className="wb-judgment"><h3>已存筛选判断</h3>{task ? <><p>{trace?.events.find(e=>e.event_id===task.event_id)?.claim||'事件未记录'}</p><p>{task.source_name||'入口'} → {task.target_name}：{task.decision==='include'?'筛选纳入':task.decision==='exclude'?'筛选排除':'判断未完成'}</p><p>{task.operation==='entry'?'入口判断，不存在传播边':focusedEdge ? `${focusedEdge.mechanism}；条件：${focusedEdge.condition||'未记录'}`:'冻结图中对应边未核实，不补画'}</p><p>筛选判断不等于最终关联；橙色边仅定位此条记录。</p></> : <p>判断回执未加载或不在本页</p>}<button onClick={()=>history.back()}>返回上一位置</button></section>}
        {view==='chain' && <p>{node.layer_name || `层级 ${node.layer ?? '未记录'}`} · {node.node_id}</p>}
        {node.object_id ? <><p>{view==='chain' ? `标准对象：${data?.nodes.find(n=>n.id===node.object_id)?.name || node.object_id}` : ''}</p><a href={`/?${new URLSearchParams({view:'research',object_id:node.object_id,as_of:data!.as_of})}`}>进入对象研究</a></> : <p>{node.binding_status==='structural'?'结构分组，无标准对象绑定':'未绑定标准对象'}</p>}
        <h3>研究映射（非传播关系）</h3>{!data?.bindings_recorded ? <p>历史映射未记录</p> : data.bindings.filter(b=>b.object_id===node.object_id).map(b=><p key={`${b.domain_id}/${b.node_id}`}>{b.domain_id} / {b.node_id}</p>)}
        {data?.article && node.object_id && <><h3>{marks.get(selected)?.label || '不在本次最终候选中'}</h3><p>{data.article.news?.title}</p>{impact?.groups.map((g,i)=><section key={i}><strong>{impact?.status==='related' ? directions[g.direction] || g.direction : '待研究线索（非已确认影响）'}</strong><p>{g.path}</p>{g.condition && <p>条件：{g.condition}</p>}</section>)}<details><summary>新闻原文材料</summary><p className="wb-source">{data.article.news?.content || data.article.news?.summary || '未记录'}</p></details></>}
        <h3>{view==='chain'?'产业链层级联系':'潜在业务联系'}</h3>{edges.filter(e=>e.source===node.id || e.target===node.id).map(e=><details key={e.id}><summary>{nodes.find(n=>n.id===e.source)?.name} → {nodes.find(n=>n.id===e.target)?.name}</summary>{e.mechanism && <p>{e.mechanism}</p>}{e.condition && <p>{e.condition}</p>}</details>)}
      </aside>}
    </div>
    <footer>{data?.scope === 'frozen_run' ? '新闻冻结图' : '当前发布图'} · {data?.network_id?.slice(0,12) || '版本未记录'} · {data?.article ? `筛选状态 ${data.article.screening_status}` : '未选新闻'} · 历史快照，不作轨迹回放</footer>
  </main>;
}
