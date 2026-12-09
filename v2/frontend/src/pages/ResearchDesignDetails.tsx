import type {RoleDesign} from '../api/researchLab';

export default function ResearchDesignDetails({design}:{design:RoleDesign}) {
  return <dl className="rl-bindings">
    <dt>步骤</dt><dd><ol>{design.steps.map((step,index)=><li key={index}>{step}</li>)}</ol></dd>
    <dt>拟交付</dt><dd>{design.output}</dd>
    <dt>停止条件</dt><dd>{design.stop}</dd>
    <dt>证据引用</dt><dd>{design.evidence_refs.join('、')}</dd>
  </dl>;
}
