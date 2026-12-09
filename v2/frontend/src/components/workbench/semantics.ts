import type {WorkbenchGraph} from '../../api/workbench';

export const directionNames: Record<string,string> = {positive:'正向',negative:'负向',neutral:'中性',uncertain:'不确定'};
export interface ImpactMark {color:string; label:string}
export function impactMarks(article: WorkbenchGraph['article']): Map<string,ImpactMark> {
  return new Map((article?.objects || []).map(o => {
    if(o.status!=='related') return [o.object_id, {color:'#87939d',label:o.status==='unknown'?'待研究 · 未确认关联':o.status==='excluded'?'已排除':'解读未完成'}];
    const directions=[...new Set(o.groups.map(g=>g.direction))];
    const both=directions.includes('positive') && directions.includes('negative');
    const color=both?'#9252a0':directions.length!==1?'#a07817':({positive:'#c54849',negative:'#208371',neutral:'#657589',uncertain:'#a07817'}[directions[0]] || '#a07817');
    return [o.object_id,{color,label:`已关联 · ${both?'双向 · ':''}${directions.map(d=>directionNames[d]||d).join(' / ') || '方向未记录'}`}];
  }));
}
