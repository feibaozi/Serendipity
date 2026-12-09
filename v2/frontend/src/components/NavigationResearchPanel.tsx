import {useEffect,useState} from 'react';
import {Send,FilePlus2,Check,Undo2} from 'lucide-react';
import {readNavigationResearch,askNavigationResearch,navigationKnowledge,
  readResearchRoutes,researchRouteNames,type ResearchRoute,type ResearchRoutes,
  type NavigationResearch,type NavigationKnowledgePreview} from '../api/client';

export function NavigationResearchPanel({newsId,objectId}: {newsId:string;objectId:string}) {
  const [items,setItems]=useState<NavigationResearch[]>([]);
  const [question,setQuestion]=useState('');
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [loaded,setLoaded]=useState(false);
  const [parent,setParent]=useState<string|null>(null);
  const [routes,setRoutes]=useState<ResearchRoutes|null>(null);
  const [route,setRoute]=useState<ResearchRoute|''>('');
  const parentRoute=items.find(item=>item.research_id===parent)?.route;
  const activeRoute=parent ? parentRoute : route||routes?.default_route;
  const routeReady=routes?.routes.some(item=>item.id===activeRoute&&item.configured);
  const [selected,setSelected]=useState('');
  const [vault,setVault]=useState('');
  const [proposal,setProposal]=useState<NavigationKnowledgePreview|null>(null);
  useEffect(()=>{let active=true;
    readNavigationResearch(newsId,objectId).then(result=>{if(active){setItems(result.items);setLoaded(true);}},reason=>{if(active)setError(String(reason));});
    readResearchRoutes().then(result=>{if(active)setRoutes(result);},reason=>{if(active)setError(String(reason));});
    return ()=>{active=false;};
  },[newsId,objectId]);
  async function send(event:React.FormEvent) {
    event.preventDefault();if(busy||!loaded||!routeReady||!question.trim())return;
    setBusy(true);setError('');
    try {
      const result=await askNavigationResearch(newsId,objectId,question,parent,parent?null:route||null);
      if(result.status!=='succeeded')throw new Error(result.status==='running'?'相同问题正在处理中，请稍后重新打开。':'研究生成未完成，可再次明确提交。');
      setItems(old=>old.some(item=>item.research_id===result.research_id)?old:[...old,result]);
      setParent(result.research_id);setQuestion('');
    } catch(reason){setError(String(reason));} finally{setBusy(false);}
  }
  async function knowledge(action:'preview'|'accept'|'rollback') {
    if(busy||!selected||!vault.trim())return;
    if(action!=='preview'&&!window.confirm(action==='accept'?'确认将预览中的变更写入该 Vault？':'确认回退本次知识变更？'))return;
    setBusy(true);setError('');
    try {setProposal(await navigationKnowledge(action,selected,vault,proposal?.change_set_id));}
    catch(reason){setError(String(reason));}finally{setBusy(false);}
  }
  return <section aria-label="针对对象的研究问答">
    <h4>研究问答</h4>
    {error&&<p role="alert">{error}</p>}
    {!loaded&&!error&&<p role="status">正在读取已存问答…</p>}
    {loaded&&!items.length&&<p>暂无已存问答。</p>}
    {items.map(item=><details key={item.research_id} open={item.research_id===parent}>
      <summary>{item.question}</summary><p className="navigation-source">{item.answer}</p>
      <small>画像版本 {item.profile_version} · {item.model||(item.route?researchRouteNames[item.route]:'历史回答，路线未记录')}</small>
      <div className="action-row">{item.route&&<button type="button" className="quiet-button" disabled={busy} onClick={()=>setParent(item.research_id)}>继续此轮对话</button>}
        <button type="button" className="quiet-button" onClick={()=>{setSelected(item.research_id);setProposal(null);}}><FilePlus2 size={15}/>知识提案</button></div>
    </details>)}
    <form onSubmit={send}>
      {parent&&parentRoute ? <small>当前路线：{researchRouteNames[parentRoute]}</small> : routes&&<label>精读路线
        <select value={route} disabled={busy} onChange={e=>setRoute(e.target.value as ResearchRoute|'')}>
          <option value="">默认：{researchRouteNames[routes.default_route]}</option>
          {routes.routes.map(item=><option key={item.id} value={item.id} disabled={!item.configured}>{researchRouteNames[item.id]}{!item.configured?'（未配置）':''}</option>)}
        </select></label>}
      {routes&&activeRoute&&!routeReady&&<p role="status">所选路线未配置。</p>}
      <label>{parent?'追问':'新问题'}<textarea value={question} maxLength={2000} rows={3} onChange={e=>setQuestion(e.target.value)}/></label>
      <div className="action-row"><button type="submit" className="quiet-button" disabled={busy||!loaded||!routeReady||!question.trim()}><Send size={15}/>{busy?'处理中…':'发送'}</button>
      {parent&&<button type="button" className="quiet-button" disabled={busy} onClick={()=>{setParent(null);setRoute('');}}>新建对话</button>}</div>
    </form>
    {selected&&<section aria-label="导航研究知识提案">
      <h4>知识变更提案</h4>
      <label>Vault 路径<input value={vault} onChange={e=>{setVault(e.target.value);setProposal(null);}}/></label>
      <button type="button" className="quiet-button" disabled={busy||!vault.trim()} onClick={()=>knowledge('preview')}><FilePlus2 size={15}/>预览</button>
      {proposal&&<><p role="status">{proposal.status}</p>{proposal.operations?.map(operation=><details key={operation.path}>
        <summary>{operation.action} · {operation.path}</summary><pre className="navigation-source">{operation.content}</pre></details>)}
        {proposal.status==='previewed'&&<button type="button" className="quiet-button" disabled={busy} onClick={()=>knowledge('accept')}><Check size={15}/>采纳并写入 Vault</button>}
        {proposal.status==='accepted'&&proposal.rollback_available&&<button type="button" className="quiet-button" disabled={busy} onClick={()=>knowledge('rollback')}><Undo2 size={15}/>回退本次变更</button>}
      </>}
    </section>}
  </section>;
}
