import {useEffect,useId,useRef,useState,type RefObject} from 'react';
import {lanesFor,projectPoints,completed,waiting,type Topology,type Article,type Activity,type Point,type Lane} from './liveProjection';
import './PipelineLanes.css';
import PipelineTransitions,{type StageNodes} from './PipelineTransitions';
import {type TransitionStream,type Transition} from './liveTransitions';

const positions:Record<string,[number,boolean,string]>={
  collection_wait:[0,false,'采集等待'],intake_wait:[1,false,'待解析'],dispatch_wait:[2,false,'分流等待'],
  screening_wait:[3,false,'待筛选'],navigation_wait:[4,false,'待导航'],consumption_wait:[5,false,'待消费'],
  join_wait:[6,false,'汇合等待'],archive_wait:[7,false,'待归档'],closeout_wait:[8,false,'待收尾'],batch_return:[9,false,'批次出口'],shared_wait:[3,true,'待共享解释'],
};
const STEP=640,NODE=112,HEIGHT=64,PITCH=12;
function color(id:string){let h=0;for(const c of id)h=(h*31+c.charCodeAt(0))>>>0;return `hsl(${((h%360)*137.508)%360} 55% 38%)`;}
function grouped(lanes:Lane[],topology:Topology){
  const groups:{id:string;label:string;lanes:Lane[];height:number}[]=[];
  for(const lane of lanes){
    const id=lane.kind==='slot'?JSON.stringify([lane.pool,lane.account]):lane.kind;
    let group=groups.find(g=>g.id===id);
    if(!group){
      const r=lane.pool?topology.resources[lane.pool]:undefined;
      const provider=r?.provider==='deepseek'?'DeepSeek':r?.provider==='volcengine_ark'?'方舟':r?.provider;
      const account=lane.account&&/^\d+$/.test(lane.account)?`账户 ${Number(lane.account)+1}`:lane.account;
      group={id,label:lane.kind==='slot'?`${provider} · ${account}${r?.role==='fallback'?' · 回退':''}`:lane.kind==='logical'?'召回通道':lane.kind==='source'?'顺序采集来源':'未分配 / 阶段状态',lanes:[],height:0};
      groups.push(group);
    }
    group.lanes.push(lane);group.height=group.lanes.length*PITCH+30;
  }
  return groups;
}

function CurveDot({point,path,moving,arrival}:{point:Point;path:RefObject<SVGPathElement|null>;moving:boolean;arrival:boolean}){
  const el=useRef<SVGGElement>(null),previous=useRef(point.state);
  const progress=useRef(waiting(point.state)?0:arrival&&moving&&point.state==='running'?0:.5);
  const target=useRef(point.state==='running'?.5:progress.current);
  const [visible,setVisible]=useState(!completed(point.state));
  useEffect(()=>{
    const old=previous.current;previous.current=point.state;
    if(waiting(point.state)){progress.current=0;target.current=0;}
    else if(point.state==='running')target.current=.5;
    else if(completed(point.state)){
      if(old==='running'&&moving){target.current=1;setVisible(true);}
      else if(old!==point.state){setVisible(false);return;}
    }else target.current=progress.current;
    let frame=0,last=0;
    const draw=()=>{
      if(!path.current||!el.current)return;
      const p=path.current.getPointAtLength(path.current.getTotalLength()*progress.current);
      el.current.setAttribute('transform',`translate(${p.x} ${p.y})`);
      el.current.dataset.progress=String(progress.current);
    };
    const tick=(now:number)=>{
      if(last)progress.current=Math.min(target.current,progress.current+(now-last)/2200);
      last=now;draw();
      if(progress.current<target.current)frame=requestAnimationFrame(tick);
      else if(progress.current===1)setVisible(false);
    };
    draw();
    if(moving&&progress.current<target.current)frame=requestAnimationFrame(tick);
    return()=>cancelAnimationFrame(frame);
  },[point.state,moving,path]);
  if(!visible)return null;
  return <g ref={el} className="curve-dot" data-news={point.news} data-dot-state={point.state} data-frozen={!moving} role="img" aria-label={point.title} tabIndex={0}>
    <title>{point.title+'\n'+point.detail+(point.unbound?' · 未能绑定目录槽位':'')}</title>
    <circle r="8" fill="white" opacity=".9"/><circle r="5" fill={point.state==='failed'?'#c73535':color(point.news)}/>
  </g>;
}

function CurveLane({d,lane,stage,y,x,points,moving,arrival,marker}:{d:string;lane:Lane;stage:string;y:number;x:number;points:Point[];moving:boolean;arrival:boolean;marker:string}){
  const path=useRef<SVGPathElement>(null);
  return <g data-lane-id={`${stage}:${lane.id}`} data-lane-kind={lane.kind}>
    <path ref={path} data-fixed-line d={d} fill="none" stroke={points.some(p=>p.state==='running')?'#568d88':'#cad6d9'} strokeWidth={points.some(p=>p.state==='running')?1.7:1} markerEnd={`url(#${marker})`}/>
    <text x={x} y={y-3} fontSize="9" fill="#71858b">{lane.kind==='slot'?String(lane.slot).padStart(2,'0'):lane.kind==='summary'?'':lane.label}<title>{lane.label}</title></text>
    {points.map(point=><CurveDot key={point.id} point={point} path={path} moving={moving} arrival={arrival}/>)}
  </g>;
}

type Props={articles:Article[];moving:boolean;batchActivities?:Record<string,Activity>;topology?:Topology;stream?:TransitionStream|null;motions?:Transition[]};
export default function PipelineLanes(props:Props){
  if(!props.topology)return <p>尚未获得线路目录，暂不推测通道或容量。</p>;
  return <CurveLayout {...props} topology={props.topology}/>;
}
function CurveLayout({articles,moving,batchActivities={},topology,stream,motions=[]}:Props&{topology:Topology}){
  const marker=useId().replace(/:/g,''),seen=useRef(false),continuous=useRef(moving);
  const arrival=seen.current&&continuous.current&&moving;
  useEffect(()=>{seen.current=true;continuous.current=moving;},[articles,batchActivities,moving]);
  const [scale,setScale]=useState(.85);
  const edges=topology.edges.map(e=>({...e,groups:grouped(lanesFor(topology,e.stage),topology)}));
  const span=Math.max(300,...edges.map(e=>e.groups.reduce((s,g)=>s+g.height,0)));
  const mainY=span/2+150,lowerY=mainY+span+160,busY=lowerY+span/2+110,totalHeight=busY+340,baseWidth=STEP*9+NODE+72,width=baseWidth+480;
  const xy=(id:string)=>[36+positions[id][0]*STEP,positions[id][1]?lowerY:mainY];
  const projected=projectPoints(topology,articles,batchActivities);
  const points=projected.filter(point=>!stream?.events.some(event=>
    ['retry','fallback','hold'].includes(event.kind)&&event.news_id===point.news&&event.stage===point.stage&&
    !!point.attempt_id&&event.attempt_id===point.attempt_id&&['failed','returned','succeeded','released'].includes(point.state)));
  const scroll=useRef<HTMLDivElement>(null);
  const paths=new Map<string,string>();
  const stageNodes:Record<string,StageNodes>=Object.fromEntries(edges.map(e=>{const [sx,sy]=xy(e.source),[tx,ty]=xy(e.target);return [e.stage,{start:[sx+NODE/2,sy],end:[tx+NODE/2,ty]}];}));
  const held=stream?.issues||[];
  const pools=Object.entries(topology?.resources ?? {});
  return <section className="curve-layout" aria-label="新闻曲线流水线">
    <div className="curve-toolbar"><div className="curve-pools">{pools.map(([id,r])=><span key={id} data-resource-id={id}>{r.provider==='deepseek'?'DeepSeek':r.provider==='volcengine_ark'?'方舟回退':r.provider} <b>{r.capacity_status==='known'?`${r.capacity} 槽`:'容量未知'}</b></span>)}</div>
      <button className="exception-jump" onClick={()=>{if(scroll.current){scroll.current.scrollTop=0;scroll.current.scrollLeft=(baseWidth-700)*scale;}}}>异常区 {held.length}</button>
      <label>视图 <select aria-label="视图缩放" value={scale} onChange={e=>setScale(Number(e.target.value))}><option value="0.65">65%</option><option value="0.85">85%</option><option value="1">100%</option></select></label>
    </div>
    <div ref={scroll} className="curve-scroll"><svg className="curve-network" role="img" aria-label="曲线槽位束" width={width*scale} height={totalHeight*scale} viewBox={`0 0 ${width} ${totalHeight}`}>
      <defs><marker id={marker} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 L8 4 L0 8" fill="#a5b9bd"/></marker></defs>
      {topology.nodes.map(n=>{
        const [x,y]=xy(n.id),waitingNews=new Set(points.filter(p=>waiting(p.state)&&topology.edges.some(e=>e.stage===p.stage&&e.source===n.id)).map(p=>p.news));
        if(n.id==='intake_wait')articles.filter(a=>a.state==='queued').forEach(a=>waitingNews.add(a.news_id));
        return <g key={n.id} data-wait-node={n.id}>
          <rect x={x} y={y-HEIGHT/2} width={NODE} height={HEIGHT} rx="7" fill="#fff" stroke="#a6b9bd"/>
          <text x={x+NODE/2} y={y-4} textAnchor="middle" className="curve-node">{positions[n.id][2]}</text>
          <text x={x+NODE/2} y={y+16} textAnchor="middle" className="curve-count">{waitingNews.size?`等待 ${waitingNews.size}`:'等待区'}</text>
        </g>;
      })}
      {edges.map(e=>{
        const [sx,sy]=xy(e.source),[tx,ty]=xy(e.target),x1=sx+NODE,x2=tx;
        const center=positions[e.source][1]||positions[e.target][1]?lowerY:mainY;
        const groupSpan=e.groups.reduce((s,g)=>s+g.height,0);
        let top=center-groupSpan/2,index=0;
        const count=e.groups.reduce((s,g)=>s+g.lanes.length,0);
        return <g key={e.stage} data-stage={e.stage}>
          <text x={(x1+x2)/2} y={center-span/2-25} textAnchor="middle" className="curve-stage">{e.label}</text>
          {e.groups.map(group=>{
            const start=top;top+=group.height;
            return <g key={group.id} data-account-group={group.id}>
              <text x={x1+176} y={start+12} className="curve-account">{group.label}</text>
              {group.lanes.map((lane,j)=>{
                const y=start+26+j*PITCH,port=count===1?0:-20+40*index++/(count-1);
                const d=`M ${x1} ${sy+port} C ${x1+105} ${sy+port}, ${x1+110} ${y}, ${x1+174} ${y} L ${x2-174} ${y} C ${x2-110} ${y}, ${x2-105} ${ty+port}, ${x2} ${ty+port}`;
                paths.set(e.stage+':'+lane.id,d);
                return <CurveLane key={lane.id} d={d} lane={lane} stage={e.stage} y={y} x={x1+178} points={points.filter(p=>p.stage===e.stage&&p.lane===lane.id)} moving={moving} arrival={arrival} marker={marker}/>;
              })}
            </g>;
          })}
        </g>;
      })}
      <PipelineTransitions stream={stream} motions={motions} moving={moving} nodes={stageNodes} bottomRail={busY} baseWidth={baseWidth} mainY={mainY} marker={marker} points={projected} paths={paths}/>
    </svg></div>
  </section>;
}
