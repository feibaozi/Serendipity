"""Offline advisory roles. Reviewed evidence in; a single versioned suggestion out."""
from typing import Literal

from pydantic import Field, model_validator

from .planning import Contract, seal
from .specialist_pilot import apply_inbox_contract, COMMON, PROGRESS_GUIDANCE, progress_guidance, DataTask, apply_prototype_contract, progress_schema
from .followup.process_observations import Note


class Cited(Contract):
    refs: list[str] = Field(min_length=1)


class Lead(Cited):
    next_step: Literal['read','ask','wait','request_design','stop']
    reason: Note
    open_question: Note | None


class AmbiguousReadings(Contract):
    readings: list[Note] = Field(min_length=2,max_length=2)
    boundary_example: Note
    question: Note

    @model_validator(mode='after')
    def distinct(self):
        if len(set(self.readings)) != 2:
            raise ValueError('duplicate reading')
        return self


class Clarification(Cited):
    reason: Note
    ambiguity: AmbiguousReadings | None


class Display(Cited):
    form: Literal['distribution','trajectory','comparison','table','text']
    unit: Note | None
    denominator: Note | None
    caveat: Note


class EvidenceExcerpt(Contract):
    ref: str
    quote: Note


class Challenge(Cited):
    claim_ref: str
    quote: Note
    verdict: Literal['no_supported_objection','narrow','withdraw','unknown']
    basis: EvidenceExcerpt | None
    reason: Note


class ChallengeCitationRejected(ValueError):
    def __init__(self, message, *path):
        super().__init__(message)
        self.path = path


class ProcessNote(Cited):
    category: Literal['counterexample','design_gap','confirmed_defect']
    expected: Note
    observed: Note
    impact: Note
    disposition: Note
    recognition: Note


class AssetNote(Cited):
    asset_ref: str
    disposition: Literal['retain','review_for_archiving','unknown']
    reason: Note
    unresolved_checks: list[Note]


ROLES = {
    'lead': (Lead, '比较用户的最低交付与来源能回答的部分。用户点名的条件优先回答，团队新增的视角作为补充；若调换主次，说明理由。'
                   '只建议一个下一步，说清不同返回如何改变决定。'
             '不因尚有未知而无限追问；没有增量时可停本轮，保留未决，这不等于结项。'),
    'clarification': (Clarification, '先核对用户原话及最新补充。若意思已明确、两种说法不改变交付，或只是需要程序查数据，'
             '说明不用问用户的理由，ambiguity 返回 null，不编第二种读法。只有两种有依据的读法确实改变方向、单位或交付时，'
             '才在 reason 写明实质差别，并在 ambiguity 给出两种读法、一个不透露结果的边界例及一条待问问题。不直接联系用户。'),
    'display': (Display, '为当前交付选一个最简单的呈现方式，写明观测单位、分母和反例或限制。'
             '引用图表所用已发布的数表，缺值不补零，没有可画数据选文本，不生成读数或图像。'
             'unit 指数据的一条观察是什么；材料没有观察单位时填 null，不把报告、建议或交付任务当观察单位。'),
    'challenge': (Challenge, '摘录指定版本中的具体原句。独立核查时间泄漏、代理身份、重复分母、'
             '反例和样本排除。指出哪一项依据怎样改变哪句话；原文已经承认的限制不是独立发现。'
             '建议收窄或撤回时，basis 必须定位到支持异议的材料键及逐字摘录，不能只复述质疑对象；'
             '同一材料内的另一处证据也可引用。未知或没有充分异议时可给 null；没有异议不代表验证原命题。'),
    'observer': (ProcessNote, '区分研究预期的反例、疑似流程缺口和已有复现证据的缺陷。'
             '分别填写原预期、实际观察、影响范围、已记录处置和下次识别方式；不虚构已修复。'
             '反例重复可以挑战研究预期，但只有可定位的输入、规则或执行偏差才支持流程缺陷。'
             '沿用材料自身的领域，不把非市场现象改称市场现象。这是待人工审阅的草稿，不提交异常或触发重试。'),
    'custodian': (AssetNote, '核对材料编号、来源引用、是否保护及未核事项。优先保留仍被引用的原始证据。'
             '占用、完整性、可再生性无法确认就标未知，不按大小或年龄判垃圾。只返回建议，不生成路径操作命令。'),
}


def prepare(role, task, *, peer_request_protocol=None, progress_protocol=None):
    schema, instruction = ROLES[role]
    body = dict(role=role, inputs=DataTask.model_validate(task).model_dump(),
                instruction=COMMON + '\n' + instruction, schema=schema.model_json_schema())
    if role != 'lead':
        properties = body['schema']['properties']
        keys = list(body['inputs']['materials'])
        if not keys:
            raise ValueError('no citable material for advisory review')
        properties['refs']['items']['enum'] = keys
        for field in ('claim_ref', 'asset_ref'):
            if field in properties:
                properties[field]['enum'] = keys
        if role == 'challenge':
            body['schema']['$defs']['EvidenceExcerpt']['properties']['ref']['enum'] = keys
        if role == 'display':
            body['schema'].update({'if':{'properties':{'form':{'const':'text'}}},
                                   'else':{'properties':{'unit':{'type':'string'}}}})
        body['instruction'] += '\n引用只填 Schema 枚举的原始材料键，不加 materials. 前缀。'
        body['instruction'] += '\n' + progress_guidance(progress_protocol)
        body['schema'] = progress_schema(body['schema'], keys, peer_request_protocol=peer_request_protocol,progress_protocol=progress_protocol)
        apply_inbox_contract(body, body['inputs']['minimum_delivery'])
        if progress_protocol is not None:
            body['progress_protocol']=progress_protocol
        if peer_request_protocol is not None:
            body['peer_request_protocol'] = peer_request_protocol
            body['instruction'] += '\nask_role 可省略 continuation 表示等待回信；仅一个可引用来源时可省 refs，多来源须明确选择；纯问题可明确填 refs=[]，只分享选中附件及原题。'
        apply_prototype_contract(body, body['inputs']['materials'])
    return dict(body, binding=seal(body))


def assess(p, current_binding, raw, *, issued_packet=None):
    role, task = p['role'], p['inputs']
    if issued_packet is not None:
        from .specialist_pilot import require_issued_packet
        require_issued_packet(p, role, current_binding, issued_packet)
    elif p != prepare(role,task,peer_request_protocol=p.get('peer_request_protocol'),progress_protocol=p.get('progress_protocol')) or current_binding != p['binding']:
        raise ValueError('advice task changed')
    advice = ROLES[role][0].model_validate(raw)
    if not set(advice.refs) <= task['materials'].keys():
        raise ValueError('advice cites unknown material')
    if isinstance(advice, Challenge):
        if advice.claim_ref not in advice.refs:
            raise ChallengeCitationRejected('challenge not bound to source statement', 'claim_ref')
        if advice.quote not in task['materials'][advice.claim_ref]:
            raise ChallengeCitationRejected('challenge not bound to source statement', 'quote')
        basis = advice.basis
        if basis is None and advice.verdict in ('narrow', 'withdraw'):
            raise ChallengeCitationRejected('objection requires cited evidence', 'basis')
        if basis is not None:
            if basis.ref not in advice.refs:
                raise ChallengeCitationRejected('objection evidence not bound to source', 'basis', 'ref')
            if basis.quote not in task['materials'][basis.ref]:
                raise ChallengeCitationRejected('objection evidence not bound to source', 'basis', 'quote')
    if isinstance(advice, AssetNote) and advice.asset_ref not in advice.refs:
        raise ValueError('asset not in cited materials')
    if isinstance(advice, Display) and advice.form!='text' and advice.unit is None:
        raise ValueError('non-text display requires an observation unit')
    return dict(role=role, binding=current_binding, suggestion=advice.model_dump(),
                authorized_to_execute=False)
