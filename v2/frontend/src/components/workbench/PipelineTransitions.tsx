import {useEffect,useRef,useState} from 'react';
import {auxiliaryStages,transitionLabels,type Transition,type TransitionStream} from './liveTransitions';
import type {Point} from './liveProjection';
export type StageNodes={start:[number,number];end:[number,number]};

function Motion({event,d,normal,moving,done}:{event:Transition;d:string;normal?:string;moving:boolean;done:(id:string)=>void}){
  const el=useRef<SVGGElement>(null),path=useRef<SVGPathElement>(null),normalPath=useRef<SVGPathElement>(null),progress=useRef(0);
  const initialNormal=useRef(normal).current;
  const onDone=useRef(done);onDone.current=done;
  useEffect(()=>{
    let frame=0,last=0;
    const draw=()=>{if(el.current&&path.current){const arrival=!!normalPath.current&&progress.current<.35;
      const activePath=arrival?normalPath.current!:path.current;
      const fraction=normalPath.current?(arrival?.5+.5*progress.current/.35:(progress.current-.35)/.65):progress.current;
      const p=activePath.getPointAtLength(activePath.getTotalLength()*Math.max(0,fraction));
      el.current.setAttribute('transform',`translate(${p.x} ${p.y})`);el.current.dataset.progress=String(progress.current);el.current.dataset.phase=arrival?'failed-arrival':'transfer';
      el.current.lastElementChild?.setAttribute('fill',arrival||event.kind==='hold'?'#b94b50':'#b97716');}};
    const tick=(now:number)=>{if(last)progress.current=Math.min(1,progress.current+(now-last)/4000);last=now;draw();if(progress.current<1)frame=requestAnimationFrame(tick);else onDone.current(event.event_id);};
    draw();
    if(moving){if(matchMedia('(prefers-reduced-motion: reduce)').matches)onDone.current(event.event_id);else frame=requestAnimationFrame(tick);}
    return()=>cancelAnimationFrame(frame);
  },[d,moving,event.event_id,event.kind]);
  return <g><path ref={path} d={d} fill="none" stroke="none"/>{initialNormal&&<path ref={normalPath} d={initialNormal} fill="none" stroke="none"/>}
    <g ref={el} data-transition-dot={event.event_id} data-kind={event.kind}><title>{transitionLabels[event.kind]} · {event.news_id||'批次'} · 仅表示已记录转移，不表示处理成功</title><circle r="8" fill="white"/><circle r="5" fill={event.kind==='hold'?'#b94b50':'#b97716'}/></g>
  </g>;
}

export default function PipelineTransitions({stream,motions,moving,nodes,bottomRail,baseWidth,mainY,marker,points,paths}:{stream?:TransitionStream|null;motions:Transition[];moving:boolean;nodes:Record<string,StageNodes>;bottomRail:number;baseWidth:number;mainY:number;marker:string;points:Point[];paths:Map<string,string>}){
  const [finished,setFinished]=useState<Set<string>>(new Set());
  const complete=(id:string)=>setFinished(s=>new Set([...s,id]));
  useEffect(()=>{setFinished(s=>new Set([...s].filter(id=>motions.some(m=>m.event_id===id))));},[motions]);
  const issues=stream?.issues||[],panelX=baseWidth+64,panelY=mainY-60;
  const routes=auxiliaryStages.filter(r=>nodes[r.stage]).map((r,i)=>{
    const {start:[sx,sy],end:[tx,ty]}=nodes[r.stage],lower=r.stage==='shared'||r.stage==='shared_eligibility';
    const rail=bottomRail+i*24;
    const reverse=lower?`M ${tx-20} ${ty+32} V ${rail} H ${sx+20} V ${sy+32}`:`M ${tx-20} ${ty-32} V 85 H ${sx+20} V ${sy-32}`;
    const hold=r.stage==='shared_eligibility'?`M ${tx+20} ${ty+32} V ${rail+12} H ${panelX+320} V ${panelY+120}`:`M ${tx+20} ${ty-32} V 40 H ${panelX+180} V ${panelY}`;
    const resume=r.stage==='shared'?`M ${panelX+60} ${panelY+120} V ${bottomRail+200} H ${sx-20} V ${sy+32}`:`M ${panelX+30+i*20} ${panelY} V ${10+i*12} H ${sx-20} V ${sy-32}`;
    return {...r,reverse,hold,resume};
  });
  const active=motions.filter(e=>!finished.has(e.event_id)&&['retry','fallback','hold','resume'].includes(e.kind));
  const lit=(stage:string,kind:string)=>active.some(e=>e.stage===stage&&(kind==='return'?['retry','fallback'].includes(e.kind):e.kind===kind));
  return <g aria-label="常驻异常辅助线路">
    <defs>{[['active','#b97716'],['hold','#b94b50'],['idle','#d8cfc5']].map(([key,fill])=><marker key={key} id={marker+key} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L8 4 L0 8" fill={fill}/></marker>)}</defs>
    {routes.map(r=><g key={r.stage}>{(['return','hold','resume'] as const).filter(kind=>kind!=='return'||r.back).map(kind=>{
      const on=lit(r.stage,kind),d=kind==='return'?r.reverse:kind==='hold'?r.hold:r.resume;
      return <path key={kind} data-aux-route={`${kind}:${r.stage}`} data-lit={on} d={d} fill="none" stroke={on?(kind==='hold'?'#b94b50':'#b97716'):'#dfd5cd'} strokeWidth={on?2:1} markerEnd={`url(#${marker+(on?(kind==='hold'?'hold':'active'):'idle')})`}><title>{r.stage} · {kind==='return'?'补答 / 渠道回退':kind==='hold'?'转入异常区':'明确恢复'}</title></path>;
    })}</g>)}
    <g data-exception-box><rect x={panelX} y={panelY} width="360" height="120" rx="7" fill="#fff8f7" stroke="#d5a1a3"/>
      <text x={panelX+16} y={panelY+28} fontSize="15" fill="#94383e">异常待处理区 · {issues.length} 项</text>
      <text x={panelX+16} y={panelY+54} fontSize="12" fill="#8b6264">分支 {issues.filter(i=>i.scope==='branch').length} · 整篇 {issues.filter(i=>i.scope==='article').length} · 批次 {issues.filter(i=>i.scope==='batch').length}</text>
      <text x={panelX+16} y={panelY+80} fontSize="12" fill="#8b6264">恢复中 {issues.filter(i=>i.state==='recovering').length} · 等待 {issues.filter(i=>i.state==='held').length}</text>
      <text x={panelX+16} y={panelY+103} fontSize="11" fill="#8b6264">{stream?'仅显示已记录异常，返回不代表成功':'转移记录尚未提供'}</text>
    </g>
    {active.map(e=>{
      const r=routes.find(r=>r.stage===e.stage);if(!r||(['retry','fallback'].includes(e.kind)&&!r.back))return null;
      const previous=points.filter(p=>p.news===e.news_id&&p.stage===e.stage&&p.attempt_id===e.attempt_id&&!p.unbound&&['failed','returned','succeeded'].includes(p.state));
      const normal=e.kind!=='resume'&&previous.length===1?paths.get(e.stage+':'+previous[0].lane):undefined;
      return <Motion key={e.event_id} event={e} d={e.kind==='hold'?r.hold:e.kind==='resume'?r.resume:r.reverse} normal={normal} moving={moving} done={complete}/>;
    })}
  </g>;
}
