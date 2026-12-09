import type {ReactNode} from 'react';

type Evidence = {text:string;refs:string[];work_id:string};
type Brief = {question:string;minimum_delivery:string;findings:Evidence[];primary_gap:Evidence;
  tried:{reason:string;reviewed_data_work:string;work_id:string;attempted_alternatives:string};
  minimum_supplement:string;provider?:string;question_binding:string};

const hash=(value:unknown)=>typeof value==='string' && /^[a-f0-9]{64}$/.test(value);
const evidence=(e:Evidence)=>e && typeof e.text==='string' && Array.isArray(e.refs) &&
  e.refs.every(r=>typeof r==='string') && typeof e.work_id==='string' && !!e.work_id;
const show=(value:string)=>value==='unknown'?'未记录':value;

export function validBrief(brief:Brief|null|undefined,binding?:string|null):brief is Brief {
  return !!brief && hash(binding) && brief.question_binding===binding && evidence(brief.primary_gap) &&
    Array.isArray(brief.findings) && brief.findings.every(evidence) && !!brief.tried &&
    brief.tried.reviewed_data_work===brief.primary_gap.work_id && typeof brief.tried.reason==='string' &&
    typeof brief.minimum_supplement==='string' && typeof brief.minimum_delivery==='string' &&
    typeof brief.tried.attempted_alternatives==='string' &&
    (brief.provider===undefined || typeof brief.provider==='string');
}

export function frozenBrief(receipt:Record<string,unknown>,manifest:{original_question?:string;run_count:number}):Brief|null {
  if(!('exit_review' in receipt) && !('exit_brief' in receipt))return null;
  const b=receipt.exit_review as Record<string,unknown>|null, brief=receipt.exit_brief as Brief|undefined;
  if(!b || !hash(b.review_version) || !hash(b.summary_receipt) || !hash(b.decision_binding) ||
    manifest.run_count!==0 || !Array.isArray(receipt.exclusions) || receipt.exclusions.length ||
    !validBrief(brief,brief?.question_binding) || typeof brief.question!=='string' || brief.question!==manifest.original_question)
    throw Error('冻结退出简报与课题清单无法核对。');
  return brief;
}

export default function ResearchExitBrief({brief,binding,stopped,children,mode='round'}:{brief?:Brief|null;binding?:string|null;stopped:boolean;children?:ReactNode;mode?:'round'|'preview'|'frozen'}){
  if(!brief)return null;
  if(!stopped || !validBrief(brief,binding))
    return <p role="alert">退出简报与当前证据无法核对，未展示。</p>;
  const title={round:'阶段性退出简报',preview:'待确认的退出简报',frozen:'已锁定的退出简报'}[mode];
  return <section aria-label={title}><h4>{title}</h4>
    <dl className="rl-bindings">
      {typeof brief.question==='string' && <><dt>原题</dt><dd>{brief.question}</dd></>}
      <dt>最低交付</dt><dd>{brief.minimum_delivery}</dd>
      <dt>已有发现</dt><dd>{brief.findings.length?brief.findings.map((f,i)=>
        <p key={i}>{f.text}（{f.refs.join('、')}）</p>):'暂无已采纳的发现'}</dd>
      <dt>关键缺口</dt><dd>{brief.primary_gap.text}（{brief.primary_gap.refs.join('、')}）</dd>
      <dt>方法复核</dt><dd>{brief.tried.reason}</dd>
      <dt>实际试过的替代方法</dt><dd>{show(brief.tried.attempted_alternatives)}</dd>
      <dt>最少需补</dt><dd>{show(brief.minimum_supplement)}</dd>
      {brief.provider && <><dt>补充材料提供方</dt><dd>{show(brief.provider)}</dd></>}
    </dl>{mode==='round' && <p>本轮停止不等于课题结项。</p>}{children}
  </section>;
}
export type {Brief};
