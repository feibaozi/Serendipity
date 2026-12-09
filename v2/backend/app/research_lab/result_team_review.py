"""Local, once-reserved review of an existing result. No transport or execution."""
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
from typing import Literal

import pyarrow.parquet as pq
from pydantic import Field, ValidationError

from . import result_review_handoff, specialist_rounds
from .admission import ASSOCIATION, DESCRIPTION
from .assets import _file
from .dialogue import connection, read_dialogue
from .planning import Contract, canonical, seal
from .run_results import bound_run


ROLES = ("data", "method")
REJECTIONS = {"schema": "回执结构不符合合同。", "refs": "引用缺失、重复或不是已交付的证据键。",
              "complete": "完整意见缺少本角色必需的证据键。", "text": "意见或未决事项文本无效。"}


class Receipt(Contract):
    status: Literal["ok", "partial", "failed", "conflict"]
    opinion: str = Field(min_length=1, max_length=2000)
    refs: list[str]
    unresolved: list[str] = Field(default_factory=list, max_length=32)


def _load(root, project, approval, identity):
    session = read_dialogue(root, project)
    with connection(root) as c:
        run, plan = bound_run(c,root,project,approval)
        identity.update(plan_hash=plan["plan_hash"], attempt_id=(run.get("run_receipt") or {}).get("attempt_id"))
        if run["status"] != "succeeded":
            if run["status"] not in ("failed", "cancelled", "dispatching"):
                raise ValueError("unknown run status")
            return identity, None, run["status"]
        source = c.execute("SELECT document FROM flow_sources WHERE dataset_id=?",
                           (plan["dataset_id"],)).fetchone()
    if not source:
        raise ValueError("registered source missing")
    source = json.loads(source[0])
    packet = result_review_handoff.trusted_result(root, project, approval, identity["attempt_id"])
    detail = packet["result"]
    p, d = detail["provenance"], detail["dataset"]
    from .registered_table_execution import METHOD
    if (any(identity[k]!=p[k] or packet[k]!=p[k] for k in identity)
            or source['sha256']!=p['snapshot_sha256'] or seal(source)!=p['source_hash']):
        raise ValueError('run and registered source disagree')
    if d['method']==METHOD:
        if source['dataset_id']!=plan['dataset_id'] or detail['result']['source']!=plan['execution_spec']['source']:
            raise ValueError('registered table source differs from approved plan')
        name,count='result_table.parquet',detail['result']['output']['rows']
    else:
        if (set(source['symbols'])!=set(d['symbols']) or len(source['calendar'])!=d['calendar_count']
                or source['calendar'][0]!=d['start'] or source['calendar'][-1]!=d['end']):
            raise ValueError('run and registered source disagree')
        name,count=(('observations.parquet',detail['result']['observation_count']) if d['method']==DESCRIPTION
                    else ('samples.parquet',detail['result']['sample_count']))
    facts=_facts(detail)
    if d['method']==METHOD:
        facts['program']['definition']=deepcopy(plan['execution_spec']['program'])
    if name not in p["artifacts"]:
        raise ValueError("missing verified sample artifact")
    path = _file(Path(root), f'runs/{identity["attempt_id"]}/published/{name}')
    try:
        rows = pq.read_metadata(path).num_rows
    except OSError as exc:
        raise ValueError("unreadable sample footer") from exc
    if type(count) is not int or rows != count:
        raise ValueError("sample footer and structured count disagree")
    facts["sample_footer"] = dict(artifact=name, sha256=p["artifacts"][name], rows=rows)
    return identity, dict(identity=identity, question=packet["question"], provenance=p,
                          dataset=d, facts=facts, result_ref=seal(detail), handoff_ref=seal(packet)), "succeeded"


def _facts(detail):
    r, b, d = (detail[k] for k in ("result", "bundle", "dataset"))
    refs = detail["metric_observation_refs"]
    if not refs or any(i["artifact_sha256"] != detail["provenance"]["artifacts"][i["artifact_name"]]
                       or i["method_id"] != d["method"] for i in refs):
        raise ValueError("observation source conflict")
    from .registered_table_execution import METHOD
    if d['method']==METHOD:
        if (r['source']!=d['source'] or r['program_hash']!=d['program_hash']
                or b['source']!=r['source'] or b['output']!=r['output']):
            raise ValueError('registered table evidence conflict')
        return dict(source=dict(method=METHOD,**deepcopy(r['source'])),
            program=dict(tool_version=r['tool_version'],hash=r['program_hash'],runtime=deepcopy(r['runtime'])),
            output=deepcopy(r['output']),limitations=list(b['limitations']))
    facts = {"source": d, "observation_refs": refs, "limitations": b["limitations"], "reading": b["summary"]}
    if d["method"] == DESCRIPTION:
        # read_result also validates the published bundle against the structured result.
        if (r["scope"]["calendar"][0] != d["start"] or r["scope"]["calendar"][-1] != d["end"]
                or b["coverage"] != r["coverage"] or b["statistics"] != r["statistics"]
                or r["scope"]["symbols"] != sorted(d["symbols"])):
            raise ValueError("description evidence conflict")
        if not all(c["candidate_count"] == d["calendar_count"] == c["valid_count"] + sum(c["excluded"].values())
                   and c["valid_count"] == s["n"] and c["stock_code"] == s["stock_code"]
                   for c, s in zip(r["coverage"], r["statistics"], strict=True)):
            raise ValueError("sample exclusion conflict")
        facts.update(coverage=r["coverage"], statistics=r["statistics"])
    elif d["method"] == ASSOCIATION:
        groups, excluded = r["groups"], r.get("excluded")
        expected_finding = dict(metric_ref="result.json#/difference_pct", unit="percentage_point",
                                value=r["difference_pct"], interval=r["interval_pct"])
        if excluded is not None and (not isinstance(excluded, dict) or set(excluded) != {"boundary", "invalid_window"}
                or any(type(v) is not int or v < 0 for v in excluded.values())
                or r["sample_count"] + sum(excluded.values()) != len(d["symbols"]) * d["calendar_count"]):
            raise ValueError("association exclusion conflict")
        if (any(g["stock_code"] not in d["symbols"] for g in groups)
                or r["sample_count"] != b["sample_count"] or groups != b["groups"]
                or b["findings"] != [expected_finding]):
            raise ValueError("association scope or sample exclusion conflict")
        facts.update(coverage=dict(valid=r["sample_count"], excluded=excluded), statistics=groups,
                     findings=b["findings"])
        if excluded is None:
            facts["limitations"] = [*facts["limitations"], "未记录排除数量，不能认定为零。"]
    else:
        raise ValueError("unsupported result contract")
    return facts


def _subject(project, approval):
    return ["result_team_review_v1", project, approval]


def _history(db, subject):
    if db is None or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                    "AND name='specialist_rounds'").fetchone():
        return []
    return specialist_rounds.history(db, subject)


@contextmanager
def _write(db):
    if db is None or db.in_transaction:
        raise ValueError("dedicated idle journal connection required")
    with db:
        db.execute("BEGIN IMMEDIATE")
        yield


def _append(db, subject, rows, event):
    specialist_rounds.initialize(db)
    body = dict(parent=rows[-1]["binding"] if rows else None, decision=dict(subject=subject), event=event)
    key = seal(body)
    db.execute("INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES (?,?,?,?)",
               (seal(subject), len(rows)+1, key, canonical(body)))
    rows.append(dict(body, binding=key))


def _view(identity, state, reason, receipts=None, summary=None):
    receipts = receipts or {}
    return dict(identity, state=state, reason=reason, roles=[
        dict(role=r, status=receipts[r]["status"] if r in receipts else "pending" if state in ("pending", "partial") else state,
             opinion=receipts.get(r, {}).get("opinion", "")) for r in ROLES], summary=summary)


def _read(db, root, project, approval):
    identity = dict(project_id=project, approval_id=approval, attempt_id=None, plan_hash=None)
    subject = _subject(project, approval)
    try:
        identity, evidence, run_state = _load(root, project, approval, identity)
        rows = _history(db, subject)
        if rows and (not evidence or rows[0]["event"]["evidence_ref"] != seal(evidence)):
            raise ValueError("review evidence changed")
        receipts = {e["role"]: e["reply"] for row in rows if (e := row["event"])["op"] == "collect"}
        for row in rows:
            e = row["event"]
            if e["op"] == "reject":
                receipts[e["role"]] = dict(status="rejected", opinion=REJECTIONS[e["reason"]], unresolved=[])
            if e["op"] == "summary" and "accepted_correction" in e:
                correction = e["accepted_correction"]
                receipts[correction["role"]] = correction["reply"]
        if not evidence:
            view = _view(identity, "not_applicable", "仅复核成功运行：" + run_state)
        elif db is None:
            view = _view(identity, "unavailable", "未配置本地复核账本。")
        elif not rows:
            view = _view(identity, "not_reviewed", "尚未发起复核。")
        elif any(v["status"] == "conflict" for v in receipts.values()):
            view = _view(identity, "conflict", "角色报告证据冲突。", receipts)
        elif rows[-1]["event"]["op"] == "summary":
            ready = all(receipts[r]["status"] == "ok" for r in ROLES) and not rows[-1]["event"]["summary"]["unresolved"]
            view = _view(identity, "reviewed" if ready else "partial", "负责人已汇总。", receipts,
                         rows[-1]["event"]["summary"])
        else:
            state = "partial" if any(v["status"] in ("partial", "failed", "rejected") for v in receipts.values()) else "pending"
            view = _view(identity, state, "已预留复核，等待回执或汇总。", receipts)
        return view, evidence, rows, receipts
    except (ValueError, KeyError, TypeError, IndexError, FileNotFoundError):
        return _view(identity, "conflict", "无法验真运行、结果或复核账本。"), None, [], {}


def status(db, root, project_id, approval_id):
    return _read(db, root, project_id, approval_id)[0]


def trigger(db, root, project_id, approval_id):
    return _trigger(db, root, project_id, approval_id, None)


def trigger_handoff(db, root, packet):
    """Provider for result_review_handoff.deliver; never trust a caller's evidence."""
    return _trigger(db, root, packet["project_id"], packet["approval_id"], seal(packet))


def _trigger(db, root, project_id, approval_id, expected):
    if db is None:
        return dict(created=False, packets={}, view=status(db, root, project_id, approval_id))
    with _write(db):
        view, evidence, rows, _ = _read(db, root, project_id, approval_id)
        if expected is not None and (not evidence or expected != evidence["handoff_ref"]):
            raise ValueError("changed successful result handoff")
        if view["state"] != "not_reviewed":
            return dict(created=False, packets={}, view=view)
        packets = {}
        for role, task in zip(ROLES, ("核对来源、样本覆盖及排除。", "对照原问题和方法边界，阅读已发布结果。")):
            body = dict(role=role, task=task, evidence=evidence, reply_schema=Receipt.model_json_schema())
            packets[role] = dict(body, binding=seal(body))
        _append(db, _subject(project_id, approval_id), rows, dict(op="reserve", evidence_ref=seal(evidence),
                bindings={r: p["binding"] for r, p in packets.items()}))
        return dict(created=True, packets=packets,
                    view=_view(evidence["identity"], "pending", "角色包已预留，不自动重派。"))


def required_refs(facts,role):
    from .registered_table_execution import METHOD
    if facts.get('source',{}).get('method')==METHOD:
        return {'source','output'} if role=='data' else {'program','output','limitations'}
    return {'source','coverage'} if role=='data' else {'statistics','limitations'}


def collect(db, root, project_id, approval_id, *, role, binding, reply, journal_rejection=False):
    with _write(db):
        view, evidence, rows, receipts = _read(db, root, project_id, approval_id)
        if not rows or view["state"] == "conflict" or role not in ROLES or rows[0]["event"]["bindings"][role] != binding:
            raise ValueError("unbound result review")
        reason = None
        try:
            record = Receipt.model_validate(reply).model_dump()
        except ValidationError:
            reason = "schema"
        else:
            refs = record["refs"]
            required = required_refs(evidence["facts"],role)
            if not record["opinion"].strip() or any(not t.strip() or len(t)>2000 for t in record["unresolved"]):
                reason = "text"
            elif len(refs) != len(set(refs)) or set(refs)-evidence["facts"].keys() or (record["status"] != "failed" and not refs):
                reason = "refs"
            elif record["status"] == "ok" and not required.issubset(refs):
                reason = "complete"
        if reason:
            if not journal_rejection or (isinstance(reply, dict) and reply.get("status") == "conflict"):
                raise ValueError(REJECTIONS[reason])
            event = dict(op="reject", role=role, binding=binding, reason=reason, reply_hash=seal(reply))
            if role in receipts:
                if not any(row["event"] == event for row in rows):
                    raise ValueError("conflicting role receipt")
                return view
            _append(db, _subject(project_id, approval_id), rows, event)
            return status(db, root, project_id, approval_id)
        if role in receipts:
            if receipts[role] != record:
                raise ValueError("conflicting role receipt")
            return view
        _append(db, _subject(project_id, approval_id), rows, dict(op="collect", role=role, binding=binding, reply=record))
        return status(db, root, project_id, approval_id)


def _lead(view, evidence, rows, receipts):
    if not evidence or set(receipts) != set(ROLES) or view["state"] == "conflict":
        raise ValueError("both bound receipts and consistent evidence required")
    facts = evidence["facts"]
    choices = dict(answered={}, unresolved={}, limitations={
        f"limit.{n}": text for n, text in enumerate(facts["limitations"])})
    for role, receipt in receipts.items():
        for n, text in enumerate(receipt["unresolved"]):
            choices["unresolved"][f"{role}.{n}"] = role + "：" + text
        if receipt["status"] != "ok":
            choices["unresolved"][role] = role + "：" + receipt["opinion"]
    from .registered_table_execution import METHOD
    if facts['source']['method']==METHOD:
        for role,receipt in receipts.items():
            if receipt['status']=='ok':
                choices['answered']['opinion.'+role]=role+'：'+receipt['opinion']
        required={key:list(choices[key]) for key in ('answered','limitations','unresolved')}
        return _lead_packet(view,rows,receipts,choices,required,evidence["question"])
    if receipts["method"]["status"] == "ok":
        if receipts["data"]["status"] == "ok":
            choices["answered"]["reading"] = facts["reading"]
            if facts["source"]["method"] == ASSOCIATION:
                finding, = facts["findings"]
                effect, interval = finding["value"], finding["interval"]
                if effect is not None:
                    bound = ("未形成 95% 探索区间。" if interval is None else
                             f"95% 探索区间：{interval[0]} 至 {interval[1]} 个百分点。")
                    choices["answered"]["effect"] = f"等权平均收益差（放量组减对照组）：{effect} 个百分点。{bound}"
                else:
                    choices["unresolved"]["effect"] = "发布结果未形成可报告的组间均值差。"
        for n, row in enumerate(facts["statistics"]):
            if "q25" in row and row["n"]:
                choices["answered"][f"statistics.{n}"] = (
                    f'{row["stock_code"]}：量比中间一半为 {row["q25"]} 至 {row["q75"]} 倍。')
            elif "mean_pct" in row:
                choices["answered"][f"statistics.{n}"] = (
                    f'{row["stock_code"]}，事件组={row["event"]}：有效 {row["n"]}，已发布均值 {row["mean_pct"]}%。')
    coverage = facts["coverage"]
    if isinstance(coverage, list):
        empty = [row["stock_code"] for row in coverage if not row["valid_count"]]
    else:
        seen = {row["stock_code"] for row in facts["statistics"] if row["n"] > 0}
        empty = [code for code in facts["source"]["symbols"] if code not in seen]
        if coverage["excluded"] is None:
            choices["unresolved"]["excluded"] = "未记录排除数。"
    for code in empty:
        choices["unresolved"]["empty." + code] = code + " 无有效观测，无法回答该股的结果。"
    if receipts["data"]["status"] == "ok":
        if isinstance(coverage, list):
            for n, row in enumerate(coverage):
                choices["answered"][f"coverage.{n}"] = (
                    f'{row["stock_code"]}：有效 {row["valid_count"]}；历史不足 '
                    f'{row["excluded"]["insufficient_history"]}，量窗口无效 {row["excluded"]["invalid_volume_window"]}。')
        else:
            choices["answered"]["coverage"] = f'交集样本有效数：{coverage["valid"]}。'
    required = {k: list(choices[k]) for k in ("limitations", "unresolved")}
    if "effect" in choices["answered"]:
        required["answered"] = ["effect"]
    return _lead_packet(view,rows,receipts,choices,required,evidence["question"])


def _lead_packet(view,rows,receipts,choices,required,question):
    if any(r["status"] == "rejected" for r in receipts.values()):
        choices["next_step"] = dict(review="单独审阅拒收原因，未经授权不重发。", stop="本轮停止，保留未决事项。")
    parent = next(r["binding"] for r in reversed(rows) if r["event"]["op"] in ("collect", "reject"))
    return dict(binding=seal([parent, choices, required, question]), question=question, choices=choices, required=required,
                candidate={k: list(v) for k, v in choices.items()}, roles=view["roles"])


def summary_packet(db, root, project_id, approval_id):
    return _lead(*_read(db, root, project_id, approval_id))


def summarize(db, root, project_id, approval_id, *, binding, reply, claimed_handoff=None):
    with _write(db):
        view, evidence, rows, receipts = _read(db, root, project_id, approval_id)
        packet = _lead(view, evidence, rows, receipts)
        choices = packet["choices"]
        if binding != packet["binding"] or not isinstance(reply, dict) or set(reply) != set(choices):
            raise ValueError("unbound summary selection")
        result = {}
        for group, opts in choices.items():
            keys = reply[group]
            if (not isinstance(keys, list) or not all(isinstance(k, str) for k in keys)
                    or len(set(keys)) != len(keys) or set(keys)-opts.keys()
                    or set(packet["required"].get(group, []))-set(keys)
                    or (group == "answered" and opts and not keys) or (group == "next_step" and len(keys) != 1)):
                raise ValueError("invalid summary references or missing mandatory evidence")
            result[group] = [opts[k] for k in keys]
        if rows[-1]["event"]["op"] != "summary":
            _append(db, _subject(project_id, approval_id), rows, dict(op="summary", binding=binding, selection=reply,
                                                                    summary=result))
        elif rows[-1]["event"]["selection"] != reply:
            raise ValueError("conflicting saved summary")
        if claimed_handoff is not None:
            expected = (project_id, approval_id, evidence["identity"]["attempt_id"], evidence["identity"]["plan_hash"])
            if claimed_handoff != expected or db.execute(
                """UPDATE result_review_handoffs SET state='returned'
                   WHERE project_id=? AND approval_id=? AND attempt_id=? AND plan_hash=? AND state='claimed'""",
                expected,
            ).rowcount != 1:
                raise ValueError("result review claim no longer matches the saved summary")
        return status(db, root, project_id, approval_id)
