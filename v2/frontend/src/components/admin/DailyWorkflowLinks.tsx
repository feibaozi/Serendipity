import {ExternalLink, ListChecks, PlayCircle} from 'lucide-react';

export function DailyWorkflowLinks() {
  return <nav aria-label="日常处理导航" style={{display:'flex',gap:16,flexWrap:'wrap',padding:'12px 0'}}>
    <a href="/?view=admin&admin_page=quality&admin_quality=operations"><PlayCircle size={15}/>完整日闭环</a>
    <a href="/?tool=visual-workbench&graph_view=live" target="_blank" rel="noopener noreferrer"><ExternalLink size={15}/>实时观察（最新批次）</a>
    <a href="/?view=admin&admin_page=evidence&admin_evidence=records" target="_blank" rel="noopener noreferrer"><ListChecks size={15}/>已保存处理记录</a>
  </nav>;
}
