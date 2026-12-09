export type ProjectionColumn={name:string;dtype:string;meaning:string};

export function validTableProjectionScope(columns:ProjectionColumn[],selected:string[],limit:string){
  const number=Number(limit);
  return selected.length>0 && new Set(selected).size===selected.length && selected.every(name=>columns.some(column=>column.name===name)) &&
    limit.trim()!=='' && Number.isSafeInteger(number) && number>=0;
}

export default function ResearchTableProjectionScope({columns,selected,rowLimit,planHash,programHash,disabled,onColumns,onRowLimit}:{
  columns:ProjectionColumn[];selected:string[];rowLimit:string;planHash:string;programHash:string;disabled:boolean;
  onColumns:(value:string[])=>void;onRowLimit:(value:string)=>void;
}){
  return <fieldset disabled={disabled}>
    <legend>本次派生结果外发范围</legend>
    <p>只发送选中的输出列；真实结果超过所填行上限时零发送，不自动截取或放大授权。0 仅适用于空结果表。</p>
    {columns.map(column=><label className="rl-consent" key={column.name}><input type="checkbox" aria-label={'允许复核列 '+column.name}
      checked={selected.includes(column.name)} onChange={event=>onColumns(event.target.checked?[...selected,column.name]:selected.filter(name=>name!==column.name))}/>
      {column.name} · {column.dtype} · {column.meaning}</label>)}
    <label>允许外发的结果行上限<input aria-label="允许外发的结果行上限" type="number" min="0" step="1" value={rowLimit}
      onChange={event=>onRowLimit(event.target.value)}/></label>
    <p>计划指纹 <code>{planHash}</code> · 程序指纹 <code>{programHash}</code></p>
  </fieldset>;
}
