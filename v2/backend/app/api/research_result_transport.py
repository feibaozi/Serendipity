"""Bounded outbound review of published aggregates only, never a raw-source grant."""
import json
from contextlib import nullcontext
import getpass
import time
from copy import deepcopy
from pathlib import Path
from typing import Literal

from pydantic import Field, TypeAdapter, field_validator, model_validator

from app.research_lab import chain_budget, model_channel, project_closure
from app.research_lab.admission import ASSOCIATION, DESCRIPTION
from app.research_lab.model_access import ModelAccess, estimate
from app.research_lab.planning import Contract, canonical, digest, seal


def _contract_ref():
    lab=Path(model_channel.__file__).parent
    files=[Path(__file__),*(lab/name for name in (
        "result_team_review.py","result_ref_correction.py","result_review_handoff.py",
        "run_results.py","planning.py","model_channel.py","model_access.py"))]
    return seal({p.name:digest(p) for p in files})


# A running interpreter must not attest to newly installed code it has not loaded.
_LOADED_CONTRACT = _contract_ref()


class _ProjectionPermission(Contract):
    confirm_projection: Literal[True]
    allow_ref_correction: bool = Field(default=False, strict=True)

    @field_validator("confirm_projection", mode="before")
    @classmethod
    def explicit(cls, value):
        if value is not True:
            raise ValueError("explicit result projection consent required")
        return value


class ProjectionConsent(_ProjectionPermission):
    max_calls: int = Field(ge=1, le=7)
    max_tokens: int = Field(ge=1, le=2989056)
    max_cost_micros: int = Field(ge=1, le=22493184)

    @model_validator(mode="after")
    def bounded(self):
        if not self.allow_ref_correction and (self.max_calls>3 or self.max_tokens>1281024 or self.max_cost_micros>9639936):
            raise ValueError("extra correction slots require explicit consent")
        return self

class ObservationProjectionConsent(_ProjectionPermission):
    max_calls: None
    max_tokens: None
    max_cost_micros: None


class TableProjectionConsent(ObservationProjectionConsent):
    confirm_table_projection: Literal[True]
    plan_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    program_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    table_columns: list[str] = Field(min_length=1)
    table_row_limit: int = Field(ge=0)

    @field_validator('confirm_table_projection', mode='before')
    @classmethod
    def explicit_table(cls,value):
        if value is not True:raise ValueError('explicit table projection consent required')
        return value

    @field_validator('table_columns')
    @classmethod
    def exact_columns(cls,value):
        if len(set(value))!=len(value) or any(not column.strip() for column in value):
            raise ValueError('explicit distinct table columns required')
        return value


ResultProjectionConsent = ProjectionConsent | ObservationProjectionConsent | TableProjectionConsent


class ResultReviewChainUnavailable(ValueError):
    """The scope may remain recorded while the live chain cannot send."""


def _require_review_chain(db,project,chain,number):
    try:chain_budget.require_binding(db,project,chain,number)
    except ValueError as error:
        raise ResultReviewChainUnavailable('result_review_chain_binding_changed') from error
    if chain is not None:
        doc=chain_budget._document(db,chain)
        reason=chain_budget._gate(db,doc,project,number)
        if doc['state']!='active' and not reason:reason='inactive'
        if reason:raise ResultReviewChainUnavailable('result_review_chain_'+reason)


class _Wire:
    def __init__(self, slot, instruction, schema, bound):
        self.protocol_id = self.purpose = "published_result_review_v1:" + slot
        self.prompt = instruction + "\n仅按此 JSON Schema 回复：" + canonical(schema)
        self.bound = bound

    def messages(self, packet):
        self.packet_hash(packet)
        return [dict(role="system", content=self.prompt), dict(role="user", content=canonical(packet))]

    def packet_hash(self, packet):
        if seal(packet) != self.bound:
            raise ValueError("result projection changed")
        return self.bound

    def send(self, route, packet, output, *, before_send):
        return model_channel.send_once(route, packet, output, before_send=before_send, build_messages=self.messages)

    def parse_response(self, content, packet):
        self.packet_hash(packet)
        raw = json.loads(content)
        if not isinstance(raw, dict):
            raise ValueError("result review requires a JSON object")
        return raw


class ResultTransport:
    def __init__(self, flow, project, approval, consent, chain, number):
        self.flow, self.project, self.approval = flow, project, approval
        self.chain, self.number = chain, number
        self.observed = isinstance(consent, ObservationProjectionConsent)
        chain_state = chain_budget.project_status(flow.ws.root, project)['chain']
        if self.observed != bool(chain_state and chain_state.get('team_authorization')):
            if self.observed:raise ResultReviewChainUnavailable('result_review_chain_authorization_required')
            raise ValueError('result projection consent must match the current team chain')
        self.calls, self.tokens, self.cost = consent.max_calls, consent.max_tokens, consent.max_cost_micros
        self.expires = time.monotonic() + 600
        self.issued = int(time.time())
        self.consent = consent
        self.stage = 0
        self.allow_ref_correction = consent.allow_ref_correction
        self.role_grants = {}
        self.extra_slots = set()
        self.identity = None
        self.completed = True
        flow.read(project)
        with flow.ws.connection(readonly=True) as db:
            row = db.execute("SELECT a.plan_hash,p.document,a.document FROM flow_v2_approvals a JOIN flow_v2_plans p "
                             "USING(project_id,plan_hash) WHERE a.project_id=? AND a.approval_id=?",
                             (project, approval)).fetchone()
        if not row:
            raise ValueError("approved source binding required")
        self.plan = json.loads(row[1])
        self.approved = json.loads(row[2])
        self.dataset = self.plan['dataset_id']
        self.source = flow._source(self.dataset)
        if (self.plan['project_id']!=project or self.plan['plan_hash']!=row[0]
                or seal({k:v for k,v in self.plan.items() if k!='plan_hash'})!=row[0]
                or self.plan['source_hash']!=seal(self.source.model_dump())
                or self.approved!=dict(flow._approval_fields(project,self.plan),approval_id=approval)):
            raise ValueError("approved source binding required")
        self.plan_hash = row[0]
        if isinstance(consent,TableProjectionConsent):
            from app.research_lab.registered_table_execution import METHOD
            spec=self.plan['execution_spec']
            if (spec['method']!=METHOD or consent.plan_hash!=self.plan_hash
                    or consent.program_hash!=seal(spec['program'])
                    or set(consent.table_columns)-{column['name'] for column in spec['output_schema']}):
                raise ValueError('table projection scope differs from approved plan or program')
        self.epoch = json.loads(row[1])["epoch"]
        self._guard(None)

    def release(self):
        return dict(protocol="published-result/v1", contract=_LOADED_CONTRACT, project=self.project, approval=self.approval,
                    owner=self.flow.owner, workspace=str(self.flow.ws.root.resolve()),
                    dataset=self.dataset, source=seal(self.source.model_dump()),
                    plan=self.plan_hash, chain=self.chain, number=self.number, route=seal(self.flow.access.route),
                    issued=self.issued, consent=self.consent.model_dump())

    def _guard(self, grant):
        if (_contract_ref()!=_LOADED_CONTRACT or time.monotonic() >= self.expires or not self.flow.access.live_enabled
                or not self.source.research_allowed or self.flow._source(self.dataset) != self.source):
            raise ValueError("expired review or changed source")
        with self.flow.ws.connection(readonly=True) as db:
            project_closure.require_open(db, self.project)
            _require_review_chain(db,self.project,self.chain,self.number)
            session = db.execute("SELECT document FROM flow_sessions WHERE project_id=?", (self.project,)).fetchone()
            approval = db.execute("SELECT a.plan_hash,a.document,p.document FROM flow_v2_approvals a JOIN flow_v2_plans p "
                                  "USING(project_id,plan_hash) WHERE a.project_id=? AND a.approval_id=?",
                                  (self.project, self.approval)).fetchone()
            state=json.loads(session[0]) if session else {}
            if (state.get("epoch")!=self.epoch
                    or (state.get("plan") or {}).get("plan_hash")!=self.plan_hash
                    or not approval or approval[0] != self.plan_hash
                    or json.loads(approval[1])!=self.approved or json.loads(approval[2])!=self.plan):
                raise ValueError("result projection authorization changed")
            if self.identity:
                row = db.execute("SELECT document FROM flow_v2_starts WHERE approval_id=?", (self.approval,)).fetchone()
                run = json.loads(row[0]) if row else {}
                if (run.get("status") != "succeeded" or run.get("plan_hash") != self.plan_hash
                        or (run.get("attempt_binding") or {}).get("attempt_id") != self.identity["attempt_id"]):
                    raise ValueError("bound successful result required")
        if self.identity and isinstance(self.consent,TableProjectionConsent):
            detail=self._table_result()
            if (getattr(self,'table_result_ref',None) is not None
                    and seal(detail)!=self.table_result_ref):
                raise ValueError('verified table result changed before send')

    def _send(self, slot, projection, instruction, schema):
        if not self.completed or (self.calls is not None and self.stage >= self.calls):
            raise ValueError("unauthorized result review slot")
        if self.stage < 3:
            if slot != ("data","method","summary")[self.stage]:
                raise ValueError("unauthorized result review slot")
        elif (not self.allow_ref_correction or slot in self.extra_slots or slot not in
              {r+s for r in ("data","method") for s in ("_ref_correction","_signoff")}
              or (slot.endswith("_signoff") and slot.split("_")[0]+"_ref_correction" not in self.extra_slots)):
            raise ValueError("unauthorized supplementary review")
        else:
            self.extra_slots.add(slot)
        self._guard(None)
        protocol = _Wire(slot, instruction, schema, seal(projection))
        route = self.flow.access.route
        output = tokens = cost = None
        if not self.observed:
            output = route["max_output"]
            tokens, cost = estimate(route, projection, output, build_messages=protocol.messages)
            if cost is None or cost > min(self.cost, 3213312) or tokens > min(self.tokens, 427008):
                raise ValueError("result review budget insufficient")
            self.tokens -= tokens
            self.cost -= cost
        self.stage += 1
        self.completed = False
        # deliver() commits its journal reservation/collect before calling the provider.
        # No review writer is held here. Charge the original chain, not an unmetered side ledger.
        access = ModelAccess(self.flow.ws, route, live_enabled=True, protocol=protocol, guard=self._guard,
                             chain_id=self.chain, round_number=self.number)
        grant = access.authorize(self.project, projection, approved_by=self.flow.owner, max_calls=1,
                                 max_tokens=tokens, max_cost_micros=cost, output_tokens=output, ttl_seconds=600,
                                 live_authorized=True, external_allowed=True)
        try:
            receipt = access.invoke(grant, projection, seal([self.identity, slot, protocol.bound]))
        finally:
            access.revoke(grant)
        if receipt["status"] != "returned" or receipt["budget_breach"]:
            raise ValueError("unsettled result review receipt")
        self.completed = True
        if slot in ("data","method"):
            self.role_grants[slot]=grant
        return receipt["understanding"]

    def correct_refs(self, role, order):
        from app.research_lab.result_team_review import Receipt
        schema=Receipt.model_json_schema()
        schema["properties"]["refs"]["items"]["enum"]=order["allowed_refs"]
        payload={k:order[k] for k in ("original","allowed_refs","invalid_positions")}
        return self._send(role+"_ref_correction",payload,order["instruction"],schema)

    def review_signoff(self, role, packet):
        schema=dict(type="object",additionalProperties=False,required=["decision"],
                    properties=dict(decision=dict(enum=["accept","retain"])))
        return self._send(role+"_signoff",packet,"你是负责人，仅审阅本次补正是否足以采纳该角色签核。不可批准或结项。",schema)

    def _table_result(self):
        from app.research_lab import result_review_handoff
        self.flow.ws._snapshot(self.source)
        checked=result_review_handoff.trusted_result(self.flow.ws.root,self.project,self.approval,self.identity['attempt_id'])
        if any(checked[key]!=value for key,value in self.identity.items()):
            raise ValueError('foreign table result')
        return checked['result']

    def _require_table_scope(self):
        if not isinstance(self.consent,TableProjectionConsent):
            raise ValueError('table projection not authorized; explicit plan, program, columns and row limit required')
        self._guard(None)
        detail=self._table_result()
        if detail['result']['program_hash']!=self.consent.program_hash:
            raise ValueError('table result differs from its reviewed binding')
        output=detail['result']['output']
        if (output['rows']>self.consent.table_row_limit
                or set(self.consent.table_columns)-{column['name'] for column in output['columns']}):
            raise ValueError('table projection exceeds explicit column or complete-row scope')
        self.table_result_ref=seal(detail)
        return detail

    def _table_projection(self,evidence):
        from app.research_lab.assets import _file
        import pyarrow.parquet as pq
        detail=self._require_table_scope()
        if seal(detail)!=evidence['result_ref']:
            raise ValueError('table result differs from its reviewed binding')
        output=detail['result']['output']
        path=_file(self.flow.ws.root,f"runs/{self.identity['attempt_id']}/published/result_table.parquet")
        values=pq.read_table(path,columns=self.consent.table_columns).to_pylist()
        if len(values)!=output['rows']:raise ValueError('table projection is not the complete approved row set')
        projection=deepcopy(evidence['facts'])
        projection['output'].update(projected_columns=list(self.consent.table_columns),values=values)
        self.table_result_ref=seal(detail)
        return projection

    def role(self, role, packet):
        evidence = packet["evidence"]
        identity = evidence["identity"]
        if (role not in ("data","method") or packet["role"] != role
                or packet["binding"] != seal({k:v for k,v in packet.items() if k != "binding"})
                or identity["project_id"] != self.project or identity["approval_id"] != self.approval
                or identity["plan_hash"] != self.plan_hash or self.identity not in (None, identity)
                or evidence["provenance"]["snapshot_sha256"] != self.source.sha256):
            raise ValueError("foreign result packet")
        self.identity = identity
        facts = evidence["facts"]
        from app.research_lab.registered_table_execution import METHOD
        if facts['source']['method']==METHOD:
            projection=self._table_projection(evidence)
            task=('核对批准来源、程序及派生结果的完整行数与列范围；完整refs须含source、output。' if role=='data' else
                  '对照原问题和获批程序阅读收到的派生结果，保留实际判断和未决；完整refs须含program、output、limitations。')
            schema=deepcopy(packet['reply_schema'])
            schema['properties']['refs']['items']['enum']=list(projection)
            return self._send(role,projection,'原问题：'+evidence['question']+'\n'+task+'refs仅填收到的顶层字段名；意见写opinion，不批准或结项。',schema)
        projection = {k:facts[k] for k in ("limitations","reading")}
        projection["source"] = {k:facts["source"][k] for k in ("method","start","end","calendar_count","symbols")}
        projection["sample_footer"] = {"rows": facts["sample_footer"]["rows"]}
        coverage = facts["coverage"]
        if facts["source"]["method"] == DESCRIPTION:
            self.interval_only = True
            projection = dict(limitations=facts["limitations"], source={"symbols":facts["source"]["symbols"]})
            projection["coverage"] = [dict(stock_code=c["stock_code"],
                valid_count=c["valid_count"], excluded={k:c["excluded"][k] for k in
                ("insufficient_history","invalid_volume_window")}) for c in coverage]
            fields = ("stock_code","q25","q75")
        elif facts["source"]["method"] == ASSOCIATION:
            exc = coverage["excluded"]
            projection["coverage"] = dict(valid=coverage["valid"], excluded=None if exc is None else
                                          {k:exc[k] for k in ("boundary","invalid_window")})
            projection["findings"] = [{k:f[k] for k in ("value","unit","interval")} for f in facts["findings"]]
            fields = ("stock_code","event","n","mean_pct")
        else:
            raise ValueError("no authorized projection for method")
        projection["statistics"] = [{k:s[k] for k in fields} for s in facts["statistics"]]
        task = ("核对汇总覆盖、排除和样本行数；完整回执 refs 须含 source、coverage。" if role=="data" else
                "按既有统计解释描述或关联范围，保留未决；完整回执 refs 须含 statistics、limitations。")
        if role == "method" and facts["source"]["method"] == DESCRIPTION:
            task += ("逐股报告已发布的 Q25 和 Q75（倍），判断 1 倍是否落在量比中间一半："
                     "Q25 ≤ 1 ≤ Q75 时为区间内，两端均包含。无有效样本或缺分位数不判定；"
                     "极小样本说明局限，不据此预测收益。")
        if role == "method" and facts["source"]["method"] == ASSOCIATION:
            task += ("以 findings 的已发布组间均值差、探索区间与所标单位为准，"
                     "组均值用百分比，差与区间用百分点。空值表示未形成结果，不补零，不用组均值另算区间。")
        schema = deepcopy(packet["reply_schema"])
        schema["properties"]["refs"]["items"]["enum"] = list(projection)
        return self._send(role, projection, task + "refs 仅填收到的顶层字段名；读数和解释放在 opinion。不计算、批准或结项。", schema)

    def summary(self, packet):
        from app.research_lab.result_review_handoff import trusted_result
        if self.identity is None:
            raise ValueError('bound result identity required before summary')
        question = trusted_result(self.flow.ws.root, self.project, self.approval,
                                  self.identity['attempt_id'])['question']
        if packet['question'] != question:
            raise ValueError('result summary question differs from the original study')
        choices = packet["choices"]
        if getattr(self,"interval_only",False):
            # The local narrative may contain statistics outside the interval grant.
            choices = dict(choices, answered={k:v for k,v in choices["answered"].items()
                if k.startswith(("statistics.","coverage."))})
        schema = dict(type="object", additionalProperties=False, required=list(choices), properties={
            k:dict(type="array", uniqueItems=True, items=dict(enum=list(v)) if v else False) for k,v in choices.items()})
        if packet["required"].get("answered"):
            schema["properties"]["answered"]["allOf"] = [
                dict(contains=dict(const=key)) for key in packet["required"]["answered"]]
        if "next_step" in choices:
            schema["properties"]["next_step"].update(minItems=1, maxItems=1)
        return self._send("summary", dict(question=question, choices=choices, required=packet["required"]),
                          "按已核实条目键汇总已回答、未决和限制，保留所有 required 项，不编造读数或结项。", schema)


class ResultReviewScopeConflict(ValueError):
    """An original review release already owns this successful attempt."""


def _published_record(db,root,project,approval):
    from app.research_lab.run_results import bound_run
    record,plan=bound_run(db,root,project,approval)
    receipt=record.get('run_receipt') or {}
    identity=dict(project_id=project,approval_id=approval,attempt_id=receipt.get('attempt_id'),plan_hash=plan['plan_hash'])
    if (record.get('status')!='succeeded' or receipt.get('status')!='succeeded'
            or not identity['attempt_id'] or record.get('attempt_binding')!={key:receipt.get(key) for key in ('attempt_id','fingerprint','inputs')}):
        raise ValueError('original successful published attempt required')
    row=db.execute('SELECT project_id,attempt_id,plan_hash,state FROM result_review_handoffs WHERE approval_id=?',(approval,)).fetchone()
    if row is not None and tuple(row[:3])!=(project,identity['attempt_id'],identity['plan_hash']):
        raise ValueError('original result review handoff differs from successful attempt')
    return record,plan,identity,row


def _authorization(record,row,*,eligible=False,blocked_reason=None):
    released='result_review_release' in record
    envelope=record.get('result_review_release')
    digest=envelope.get('digest') if isinstance(envelope,dict) else None
    if not isinstance(digest,str) or len(digest)!=64 or set(digest)-set('0123456789abcdef'):digest=None
    return dict(released=released,can_authorize=bool(eligible and not released),
                handoff_state=row[3] if row else None,release_hash=digest,blocked_reason=blocked_reason)


def published_result_review_authorization(root,project,approval,*,snapshot=None):
    """Pure eligibility/status view. Never refresh an old release or enqueue work."""
    from types import SimpleNamespace
    from app.research_lab import dialogue,result_review_handoff
    from app.research_lab.planning import DatasetCapability,ResearchWorkspace
    dialogue.read_dialogue(root,project)
    with (nullcontext(snapshot) if snapshot is not None else dialogue.connection(root)) as db:
        if not db.in_transaction:
            db.execute('BEGIN')
        from app.research_lab.run_results import bound_run
        original,_=bound_run(db,root,project,approval)
        if original.get('status')!='succeeded':
            return _authorization(original,None)
        record,plan,identity,row=_published_record(db,root,project,approval)
        eligible=False
        blocked_reason=None
        try:_require_review_chain(db,project,record.get('chain_id'),record.get('round_number'))
        except ResultReviewChainUnavailable as error:blocked_reason=str(error)
        from app.research_lab.registered_table_execution import METHOD
        if blocked_reason is None and plan['execution_spec']['method']==METHOD:
            chain=record.get('chain_id')
            if chain is None or not chain_budget._document(db,chain).get('team_authorization'):
                blocked_reason='result_review_chain_authorization_required'
        if blocked_reason is None and 'result_review_release' not in record and row is not None and row[3]=='unavailable':
            try:
                project_closure.require_open(db,project)
                session=json.loads(db.execute('SELECT document FROM flow_sessions WHERE project_id=?',(project,)).fetchone()[0])
                raw=db.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(plan['dataset_id'],)).fetchone()
                source=DatasetCapability.model_validate_json(raw[0]) if raw else None
                if (source is not None and source.research_allowed and seal(source.model_dump())==plan['source_hash']
                        and session['epoch']==plan['epoch'] and (session.get('plan') or {}).get('plan_hash')==plan['plan_hash']):
                    ResearchWorkspace._snapshot(SimpleNamespace(root=Path(root)),source)
                    result_review_handoff.trusted_result(root,project,approval,identity['attempt_id'])
                    eligible=True
            except (ValueError,KeyError,TypeError,PermissionError,FileNotFoundError):
                eligible=False
        return _authorization(record,row,eligible=eligible,blocked_reason=blocked_reason)


def _same_review_scope(record,identity,consent):
    envelope=record.get('result_review_release')
    doc=envelope.get('document') if isinstance(envelope,dict) else None
    if (not isinstance(doc,dict) or seal(doc)!=envelope.get('digest')
            or doc.get('project')!=identity['project_id'] or doc.get('approval')!=identity['approval_id']
            or doc.get('plan')!=identity['plan_hash'] or doc.get('attempt')!=record['attempt_binding']):
        raise ValueError('original result review release cannot be verified')
    if doc.get('consent')!=consent.model_dump():
        raise ResultReviewScopeConflict('result_review_scope_conflict')


def authorize_published_result_review(flow,project,approval,consent):
    """Bind explicit review permission to an existing success; never calculate or restart it."""
    from app.research_lab import result_review_handoff
    root=flow.ws.root
    flow.read(project)
    with flow.ws.connection(readonly=True) as db:
        record,plan,identity,row=_published_record(db,root,project,approval)
    if 'result_review_release' in record:
        _same_review_scope(record,identity,consent)
        return dict(identity,created=False,authorization=published_result_review_authorization(root,project,approval))
    with project_closure.project_write(root,project):
        if row is None or row[3]!='unavailable':raise ValueError('original unavailable handoff required; no automatic retry')
        provider=ResultTransport(flow,project,approval,consent,record.get('chain_id'),record.get('round_number'))
        provider.identity=identity
        result_review_handoff.trusted_result(root,project,approval,identity['attempt_id'])
        from app.research_lab.registered_table_execution import METHOD
        if plan['execution_spec']['method']==METHOD:provider._require_table_scope()
        else:provider._guard(None)
        with project_closure._transaction(root) as db:
            project_closure.require_open(db,project)
            current,current_plan,current_identity,current_row=_published_record(db,root,project,approval)
            if 'result_review_release' in current:
                _same_review_scope(current,current_identity,consent)
                return dict(current_identity,created=False,authorization=published_result_review_authorization(root,project,approval))
            if current!=record or current_plan!=plan or current_identity!=identity or current_row is None or current_row[3]!='unavailable':
                raise ValueError('published result or original handoff changed')
            # Recheck the approved source and original result under the same metadata writer.
            if plan['execution_spec']['method']==METHOD:provider._require_table_scope()
            else:provider._guard(None)
            release=dict(provider.release(),attempt=record['attempt_binding'])
            updated=dict(record,result_review_release=dict(document=release,digest=seal(release)))
            db.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(canonical(updated),approval))
            if db.execute("UPDATE result_review_handoffs SET state='pending' WHERE approval_id=? AND project_id=? AND attempt_id=? AND plan_hash=? AND state='unavailable'",
                    (approval,project,identity['attempt_id'],identity['plan_hash'])).rowcount!=1:
                raise ValueError('original result handoff changed during authorization')
            pending=(*current_row[:3],'pending')
            return dict(identity,created=True,authorization=_authorization(updated,pending))


def authorized_table_projection(root,project,approval,*,route):
    """Read persistent user scope for a fresh dialogue turn; never renew its release."""
    from types import SimpleNamespace
    from app.research_lab import dialogue,result_review_handoff
    from app.research_lab.flow import ResearchFlow
    from app.research_lab.flow_v2 import ResearchFlowV2
    from app.research_lab.planning import ResearchWorkspace

    class ReadContext:
        read=ResearchFlow.read
        _source=ResearchFlow._source
        _approval_fields=ResearchFlowV2._approval_fields

    flow=ReadContext()
    flow.owner=getpass.getuser()
    flow.ws=SimpleNamespace(root=Path(root).resolve(),connection=lambda readonly=False:dialogue.connection(root))
    flow.ws._snapshot=lambda source:ResearchWorkspace._snapshot(flow.ws,source)
    flow.access=SimpleNamespace(route=route,live_enabled=True)
    flow.read(project)
    with dialogue.connection(root) as db:
        record,plan,identity,row=_published_record(db,root,project,approval)
    envelope=record.get('result_review_release')
    doc=envelope.get('document') if isinstance(envelope,dict) else None
    if not isinstance(doc,dict):raise ValueError('explicit published table projection permission required')
    consent=TypeAdapter(ResultProjectionConsent).validate_python(doc.get('consent'))
    if not isinstance(consent,TableProjectionConsent):raise ValueError('explicit published table projection permission required')
    _same_review_scope(record,identity,consent)
    provider=ResultTransport(flow,project,approval,consent,record.get('chain_id'),record.get('round_number'))
    if (doc.get('protocol')!='published-result/v1' or doc.get('owner')!=flow.owner
            or doc.get('workspace')!=str(flow.ws.root) or doc.get('dataset')!=provider.dataset
            or doc.get('source')!=seal(provider.source.model_dump())
            or doc.get('chain')!=provider.chain or doc.get('number')!=provider.number):
        raise ValueError('published table permission differs from current owner or source')
    from app.research_lab.result_team_review import _load
    current,evidence,state=_load(root,project,approval,dict(identity))
    if state!='succeeded' or current!=identity:raise ValueError('published table result identity changed')
    provider.identity=identity
    projection=provider._table_projection(evidence)
    projection['question']=evidence['question']
    from .research_run_review import read as review_status
    actual_review=review_status(root,project,approval)
    return dict(identity=identity,scope_binding=dict(plan_hash=consent.plan_hash,program_hash=consent.program_hash,
        table_columns=list(consent.table_columns),table_row_limit=consent.table_row_limit),
        projection=projection,permission_ref=envelope['digest'],chain_id=provider.chain,
        round_number=provider.number,review_state=actual_review['state'],
        handoff_state=row[3] if row else None)


def consume_one(root):
    """Claim at most one explicitly released handoff. Never replay a claimed slot."""
    from app.research_lab import dialogue, result_review_handoff as handoff
    from .research_lab import configured_route
    select = """SELECT h.project_id,h.approval_id,h.attempt_id,h.plan_hash,s.document
        FROM result_review_handoffs h JOIN flow_v2_starts s USING(approval_id)
        JOIN flow_sessions f ON f.project_id=h.project_id
        WHERE h.state='pending' AND f.owner=?
        ORDER BY h.rowid LIMIT 1"""
    owner=getpass.getuser()
    try:
        with dialogue.connection(root) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='result_review_handoffs'").fetchone():
                return False
            if not db.execute(select,(owner,)).fetchone():
                return False
    except FileNotFoundError:
        return False
    with project_closure._transaction(root) as db:
        row=db.execute(select,(owner,)).fetchone()
        if not row:
            return False
        project,approval,attempt,plan,raw=row
        keys=(project,approval,attempt,plan)
        where=" WHERE project_id=? AND approval_id=? AND attempt_id=? AND plan_hash=?"
        db.execute("UPDATE result_review_handoffs SET state='claimed'"+where+" AND state='pending'",keys)
    try:
        run=json.loads(raw)
        envelope=run["result_review_release"]
        doc=envelope["document"]
        now=time.time()
        if (seal(doc)!=envelope["digest"] or "scope_grant" in run or run["status"]!="succeeded"
                or run["approval_id"]!=approval or run["plan_hash"]!=plan or run.get("chain_id")!=doc["chain"]
                or run.get("round_number")!=doc["number"] or run["attempt_binding"]!=doc["attempt"]
                or doc["attempt"]["attempt_id"]!=attempt or type(doc["issued"]) is not int
                or not doc["issued"]<=now<doc["issued"]+600):
            raise ValueError("stale result review release")
        with project_closure.project_write(root,project):
            flow=dialogue.open_flow(root,configured_route())
            consent=TypeAdapter(ResultProjectionConsent).validate_python(doc["consent"])
            provider=ResultTransport(flow,project,approval,consent,doc["chain"],doc["number"])
            expected=dict(provider.release(),issued=doc["issued"],attempt=run["attempt_binding"])
            if expected!=doc:
                raise ValueError("result review release changed")
            provider.expires=min(provider.expires,time.monotonic()+doc["issued"]+600-time.time())
            handoff.deliver_claimed(flow.ws,keys,provider)
    except (ValueError,KeyError,TypeError,PermissionError,FileNotFoundError):
        with project_closure._transaction(root) as db:
            db.execute("UPDATE result_review_handoffs SET state='unavailable'"+where+" AND state='claimed'",keys)
    return True

