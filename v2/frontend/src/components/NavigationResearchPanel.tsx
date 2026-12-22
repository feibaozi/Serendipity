import { useEffect, useState } from 'react';
import { Send } from 'lucide-react';
import {
  readNavigationResearch,
  askNavigationResearch,
  readResearchRoutes,
  researchRouteNames,
  type ResearchRoute,
  type ResearchRoutes,
  type NavigationResearch,
} from '../api/client';

export function NavigationResearchPanel({ newsId, objectId }: { newsId: string; objectId: string }) {
  const [items, setItems] = useState<NavigationResearch[]>([]);
  const [question, setQuestion] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [parent, setParent] = useState<string | null>(null);
  const [routes, setRoutes] = useState<ResearchRoutes | null>(null);
  const [route, setRoute] = useState<ResearchRoute | ''>('');
  const [confirmPaidLlm, setConfirmPaidLlm] = useState(false);
  const parentRoute = items.find(item => item.research_id === parent)?.route;
  const activeRoute = parent ? parentRoute : route || routes?.default_route;
  const routeReady = routes?.routes.some(item => item.id === activeRoute && item.configured);

  useEffect(() => {
    let active = true;
    readNavigationResearch(newsId, objectId).then(
      result => { if (active) { setItems(result.items); setLoaded(true); } },
      reason => { if (active) setError(String(reason)); },
    );
    readResearchRoutes().then(
      result => { if (active) setRoutes(result); },
      reason => { if (active) setError(String(reason)); },
    );
    return () => { active = false; };
  }, [newsId, objectId]);

  async function send(event: React.FormEvent) {
    event.preventDefault();
    if (busy || !loaded || !routeReady || !question.trim() || !confirmPaidLlm) return;
    setBusy(true);
    setError('');
    try {
      const result = await askNavigationResearch(
        newsId,
        objectId,
        question,
        parent,
        parent ? null : route || null,
        confirmPaidLlm,
      );
      if (result.status !== 'succeeded') {
        throw new Error(result.status === 'running' ? '相同问题正在处理中，请稍后重新打开。' : '研究生成未完成，可再次明确提交。');
      }
      setItems(old => (old.some(item => item.research_id === result.research_id) ? old : [...old, result]));
      setParent(result.research_id);
      setQuestion('');
    } catch (reason) {
      setError(String(reason));
    } finally {
      setBusy(false);
    }
  }

  return <section aria-label="针对对象的研究问答">
    <h4>研究问答</h4>
    {error && <p role="alert">{error}</p>}
    {!loaded && !error && <p role="status">正在读取已存问答…</p>}
    {loaded && !items.length && <p>暂无已存问答。</p>}
    {items.map(item => <details key={item.research_id} open={item.research_id === parent}>
      <summary>{item.question}</summary>
      <p className="navigation-source">{item.answer}</p>
      <small>画像版本 {item.profile_version} · {item.model || (item.route ? researchRouteNames[item.route] : '历史回答，路线未记录')}</small>
      {item.route && <div className="action-row">
        <button type="button" className="quiet-button" disabled={busy} onClick={() => setParent(item.research_id)}>继续此轮对话</button>
      </div>}
    </details>)}
    <form onSubmit={send}>
      {parent && parentRoute ? <small>当前路线：{researchRouteNames[parentRoute]}</small> : routes && <label>精读路线
        <select value={route} disabled={busy} onChange={e => setRoute(e.target.value as ResearchRoute | '')}>
          <option value="">默认：{researchRouteNames[routes.default_route]}</option>
          {routes.routes.map(item => <option key={item.id} value={item.id} disabled={!item.configured}>{researchRouteNames[item.id]}{!item.configured ? '（未配置）' : ''}</option>)}
        </select></label>}
      {routes && activeRoute && !routeReady && <p role="status">所选路线未配置。</p>}
      <label>{parent ? '追问' : '新问题'}<textarea value={question} maxLength={32000} rows={3} onChange={e => setQuestion(e.target.value)} /></label>
      <label className="inline-flex items-center gap-2 text-xs">
        <input
          type="checkbox"
          checked={confirmPaidLlm}
          disabled={busy}
          onChange={e => setConfirmPaidLlm(e.target.checked)}
        />
        <span>确认调用外部付费模型执行按需精读（confirm_paid_llm=true）</span>
      </label>
      <div className="action-row">
        <button type="submit" className="quiet-button" disabled={busy || !loaded || !routeReady || !question.trim() || !confirmPaidLlm}><Send size={15} />{busy ? '处理中…' : '发送'}</button>
        {parent && <button type="button" className="quiet-button" disabled={busy} onClick={() => { setParent(null); setRoute(''); }}>新建对话</button>}
      </div>
    </form>
  </section>;
}
