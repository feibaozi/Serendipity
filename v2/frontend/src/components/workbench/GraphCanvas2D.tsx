import {useEffect, useMemo} from 'react';
import * as echarts from 'echarts/core';
import {GraphChart} from 'echarts/charts';
import {TooltipComponent} from 'echarts/components';
import {CanvasRenderer} from 'echarts/renderers';
import {useECharts} from '../charts/useECharts';
import type {GraphNode, GraphEdge} from '../../api/workbench';
import {positionNodes, nodeColor} from './layout';
import type {ImpactMark} from './semantics';

echarts.use([GraphChart,TooltipComponent,CanvasRenderer]);

export default function GraphCanvas2D({nodes,edges,selected,highlights,newsMode,onSelect,layered,focusedEdge}: {
  nodes: GraphNode[]; edges: GraphEdge[]; selected: string; highlights: Map<string,ImpactMark>; newsMode:boolean;
  onSelect:(id:string)=>void; layered: boolean; focusedEdge?:string;
}) {
  const option=useMemo(()=>({animation:false, tooltip:{renderMode:'richText',formatter:(p:unknown)=>{const item=p as {name?:string;data?:{id?:string};dataType?:string};return `${item.name || ''}${item.dataType==='node'?` · ${highlights.get(item.data?.id || '')?.label || (newsMode?'无最终影响记录':'')}`:''}`;}},
    series:[{type:'graph',layout:'none',roam:true,scaleLimit:{min:.4,max:8},left:35,right:160,top:40,bottom:65,
      preserveAspect:'contain',preserveAspectAlign:'left',
      data:positionNodes(nodes,layered,true).map(n=>({...n,symbol:n.kind==='structure'?'rect':'circle',symbolSize:n.id===selected?18:11,
        itemStyle:{color:nodeColor(n,selected,highlights,newsMode)},label:{show:layered || n.id===selected,position:'right',width:130,overflow:'truncate',fontSize:12,color:'#334b58'},
        emphasis:{label:{show:true}}})),
      links:edges.filter(e=>!selected || e.source===selected || e.target===selected).map(e=>({...e,lineStyle:e.id===focusedEdge?{color:'#c26a13',width:4,opacity:1}:undefined,name:`${nodes.find(n=>n.id===e.source)?.name} → ${nodes.find(n=>n.id===e.target)?.name}`})),
      edgeSymbol:['none','arrow'],edgeSymbolSize:6,lineStyle:{color:'#91a3b0',opacity:.65,curveness:.06},labelLayout:{hideOverlap:true},
    }]}),[nodes,edges,selected,highlights,newsMode,layered,focusedEdge]);
  const host=useECharts(echarts,option);
  useEffect(()=>{
    const chart=host.current ? echarts.getInstanceByDom(host.current) : undefined;
    const handler=(p: {data?:unknown; dataType?:string})=>{if(p.dataType==='node') onSelect((p.data as GraphNode).id);};
    chart?.on('click',handler);
    return ()=>{if (chart && !chart.isDisposed()) chart.off('click',handler);};
  },[onSelect,host]);
  return <div className="wb-canvas wb-flat-frame"><div className="wb-flat-chart" ref={host} aria-label="图谱二维画布"/></div>;
}
