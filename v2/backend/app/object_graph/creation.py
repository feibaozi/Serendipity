"""The shared domain-generation contract and saved-config identity initializer."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.object_graph.models import IDENTITY_FIELDS, Kind, ObjectDraft, ResearchProfile, StrictModel, Text
from app.object_graph.resolution import DomainResolutionRequest, NodeProposal, initialize_domain_objects
from app.object_graph.service import domain_context, get_domain_binding_status


IDENTITY_GENERATION_RULES = """
每个节点（包括根与一级节点）必须增加 object_identity，对主动创建和反向创建使用同一结构：
真实对象只在proposal.definition填写一次本质定义；不要独立生成节点description或identity.definition，程序从这一主定义派生。节点description如出现必须与主定义逐字相同，否则拒绝保存。其他业务、条件、研究用途保留在profile_materials和research_profile。
object_identity.role必须为object或structural_group。只有明确用于组织研究的结构分组、或mapping_scope为overseas_reference/non_a_share_reference且仅作对标参考不建立独立标准对象提案（proposal=null）的节点，必须使用structural_group且proposal=null；只有真实A股可研究对象定义不清或资料不足时才用object且proposal=null。不要把海外/非A股纯对标参考节点误写成role="object"+proposal=null（否则会阻塞匹配网络发布）。
{"role":"object","research_profile":{"role":"该节点在当前研究链中的角色","focus":["当前领域的具体关注点"],"notes":"范围说明"},
 "profile_materials":["填写该对象具体业务范围与用途的资料段落","填写已知上下游、需求/成本条件、边界及未知；不得将这些说明文字原样当成资料"],
 "proposal":{"kind":"product_technology","name":"AI服务器整机","definition":"用于AI训练或推理的服务器整机产品，不含云服务商",
 "identity":{"scope":"AI训练与推理服务器整机，不含云服务商"},"aliases":["AI server"]},"unresolved_reason":""}
proposal非null时必须在object_identity内提供非空profile_materials字符串数组，保留用于后续画像提取的业务资料：产品/业务范围、用途、上下游、需求和成本驱动、适用与排除条件。
资料不足明确未知，不为凑字段编造事实；research_profile.notes不能代替profile_materials。proposal为null的未决研究分组允许空资料数组。
真实对象的资料应包含其自身明确的功能、业务或用途，不仅罗列研究范围；不能用映射公司的经营介绍代替产品或环节自身资料，也不能把公司未知的业务占比当成部件定义。
通用品类与具体可标识商品要区分；不得为了填写commodity而收窄节点范围或编造未核实的grade或market。仅用于并列参考的研究分组用structural_group，不因有真实对象子节点而为分组强造对象。
按对象类型选择真正适用的内容；资产/经济变量应说明定义、定价或传导条件，而不是套用制造产能。
这些段落是配置中的待核实资料，不是已联网核实的事实。没有依据的数值、客户、订单、供应商和登记标识不得编造；未知内容明确说明。
不要把研究偏好、候选路径或原链父子位置当作业务事实，也不要凭空输出引用网址。程序保留配置出处，后续提取只使用实际给定段落。
research_profile保留本产业链视角；proposal描述本质对象，不把研究偏好或当前父节点当身份。
先从节点名称与描述确定实际对象的本质形态，再选择kind；不得用其投入、产出、经营主体或相关证券替换节点自身。
生产、加工、经营或服务活动/产业环节应作为industry_segment；具体产品或工艺技术方案作为product_technology。
commodity只用于节点实际研究的是具有明确品种、等级和市场口径的商品本身；生产该商品的活动不等于该商品。
同理，机构经营的业务不等于机构身份，机构也不等于其发行证券。不得因为某种商品/机构更容易填写身份字段而跨类型转写。
kind由对象本质决定，不由layer层级决定。节点与proposal可使用真实别名，但本质形态、粒度和范围必须一致；无法确定则保留歧义。
对象本质范围、当前研究视角、业务陈述的适用条件必须分开：身份中的scope说明该对象是什么、包含和排除什么；
research_profile说明本链为什么研究它；profile_materials中的每条业务陈述注明其实际适用场景，不将局部陈述泛化为全部用途。
若只是在不同研究链关注同一通用产品的不同用途，保持同一本质定义，不将链名或研究偏好写成身份限制。
若节点明确是某种专用产品、工艺或子类型，保留该真实限制；不能为了复用通用对象而删去，也不能将通用对象缩窄为当前应用。
节点名称、描述、proposal.definition与identity.scope应相互一致；有无法解释的范围冲突时保留歧义，不凭空选定其中一种。
kind只允许industry_segment、product_technology、organization、commodity、financial_asset、economic_variable。
生成输入identity必须且只能有对应字段：环节/产品只填scope（definition由主定义派生，禁止重复填写）；机构registry+registry_id+jurisdiction；商品material+grade+market；
资产market+instrument_type+instrument_code+currency；经济变量publisher+series_code+geography+tenor+unit。字段值均为非空字符串。
不要编造机构登记号、证券标识或外部出处。此处不输出evidence或object_id，程序绑定实际配置出处并另行消歧。
同名不等于同一对象，不把上位/下位强行合并。不得为迁就当前目录改变对象定义。
若只是研究分组或资料不足以定义稳定对象，proposal必须为null，unresolved_reason明确缺少什么；仍须给research_profile。
多个可独立存在的产品或环节仅为研究目的并列时，不把其中一个冒充整个分组；真实具有统一功能和明确边界的组件或系统可以是对象，不能仅凭名称含“与”“及”判定为分组。
proposal非null时unresolved_reason必须为空。不能凭空替研究分组制造宏观变量或产业对象。
链JSON顶层必须提供stock_profiles数组，每项恰好symbol和profile_materials：
{"symbol":"600000.SH","profile_materials":["该公司自身实际业务、产品和适用条件的资料段落"]}。
symbol使用六位证券代码加.SH/.SZ/.BJ，覆盖全部显式a_share_tickers对应证券，每只证券一项；没有映射时为[]。
只使用实际给定的证券身份和公司自身资料，不猜交易所、不按名称猜配，不把行业或链节点画像复制给公司。
profile_materials必须为非空字符串数组，不得用名称、研究偏好、映射位置或占位文字代替业务材料。
缺少公司资料时明确资料缺口，不编造公司业务或股票身份；缺口说明不等于业务资料。服务端会尝试补充公开公司资料，仍未取得时创建预览/保存拒绝缺材料的映射证券，不靠模型编造填满。
证券自身身份由程序根据stock_basic_v2精确记录准备，不在此编造公司登记号或object_id。
以上是身份与领域视角的最小输入，不是全面业务画像、新闻关联或最终评分。
""".strip()


class ObjectProposal(StrictModel):
    kind: Kind
    name: Text
    definition: Text
    identity: dict[str, Text]
    aliases: list[Text] = Field(default_factory=list, max_length=200)

    @model_validator(mode='after')
    def exact_identity_fields(self):
        if set(self.identity) != IDENTITY_FIELDS[self.kind] - {'definition'}:
            raise ValueError('identity_fields_must_match_object_kind')
        return self

    def object_draft(self, evidence):
        body = self.model_dump()
        if 'definition' in IDENTITY_FIELDS[self.kind]:
            body['identity']['definition'] = self.definition
        return ObjectDraft.model_validate({**body, 'evidence': evidence})


class NodeIdentityInput(StrictModel):
    role: Literal['object', 'structural_group']
    research_profile: ResearchProfile
    proposal: ObjectProposal | None
    unresolved_reason: str = Field(max_length=8000)
    profile_materials: list[Text] = Field(default_factory=list, max_length=100)

    @model_validator(mode='after')
    def explicit_uncertainty(self):
        if self.role == 'structural_group' and self.proposal is not None:
            raise ValueError('structural_group_must_not_propose_object')
        if (self.proposal is None) != bool(self.unresolved_reason.strip()):
            raise ValueError('only_unresolved_proposal_requires_reason')
        if self.proposal is not None and not self.profile_materials:
            raise ValueError('stable_object_profile_materials_required')
        return self


class StockProfileInput(StrictModel):
    symbol: Annotated[str, StringConstraints(pattern=r'^\d{6}\.(SH|SZ|BJ)$')]
    profile_materials: list[Text] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def actual_materials(self):
        if not has_business_materials(self.profile_materials):
            raise ValueError('stock_business_materials_missing')
        return self


def has_business_materials(materials):
    """Reject explicit placeholders, not business statements containing qualifications."""
    placeholders = {'待补充', '资料待补充', '暂无资料', '无资料', '未知', 'unknown', 'n/a', '待核实'}
    gap_prefixes = ('资料缺口', '【资料缺口】', '[资料缺口]', '缺少公司自身业务资料', '缺少公开业务资料')
    gap_markers = ('待服务端公开资料补充', '未提供该公司自身业务', '配置层不作推断填写')

    def _is_valid(text: object) -> bool:
        if not isinstance(text, str):
            return False
        cleaned = text.strip()
        if not cleaned:
            return False
        if cleaned.rstrip('。.!！;；').lower() in placeholders:
            return False
        if cleaned.startswith(gap_prefixes):
            return False
        if any(marker in cleaned for marker in gap_markers):
            return False
        return True

    return any(_is_valid(text) for text in materials)


def initialize_saved_domain_objects(domain_id: str, *, expected_config_hash: str | None = None):
    nodes, fingerprint = domain_context(domain_id)
    if expected_config_hash is not None and fingerprint != expected_config_hash:
        raise ValueError('configuration_changed')
    proposals, unresolved = [], []
    for node in nodes:
        identity = NodeIdentityInput.model_validate(node['raw_node'].get('object_identity'))
        if identity.proposal is None:
            unresolved.append({'node_id': node['node_id'], 'reason': identity.unresolved_reason})
            continue
        if node['description'] != identity.proposal.definition:
            raise ValueError('node_definition_conflict')
        source = identity.proposal.object_draft([{'source_kind': 'domain_config',
                               'source_ref': f'config/chains/{domain_id}.json#{node["node_id"]}',
                               'statement': identity.proposal.definition}])
        proposals.append(NodeProposal(node_id=node['node_id'], proposal=source,
                                      research_profile=identity.research_profile))
    # Validate the entire saved input before dispatching any external request.
    if domain_context(domain_id)[1] != fingerprint:
        raise ValueError('configuration_changed')
    if proposals:
        result = initialize_domain_objects(DomainResolutionRequest(domain_id=domain_id, nodes=proposals),
                                           expected_config_hash=fingerprint)
    else:
        result = {'status': 'partial', 'domain_id': domain_id, 'results': [], 'llm_calls': 0,
                  'identity_readiness': get_domain_binding_status(domain_id)}
    ready = get_domain_binding_status(domain_id)
    return {**result, 'status': 'passed' if ready['status'] == 'ready' else 'partial',
            'unresolved': unresolved, 'config_hash': fingerprint}
