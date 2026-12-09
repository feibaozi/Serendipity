"""One references-only correction per rejected work order. No transport or approval."""
import json

from pydantic import ValidationError

from . import result_team_review as review
from .planning import seal


def _order(db, root, project, approval, role, grant_id):
    view, evidence, rows, _ = review._read(db, root, project, approval)
    rejects = [r for r in rows if r["event"]["op"] == "reject" and r["event"]["role"] == role]
    if view["state"] == "conflict" or len(rejects) != 1 or rejects[0]["event"]["reason"] != "refs":
        raise ValueError("bound references rejection required")
    event = rejects[0]["event"]
    stored = db.execute("""SELECT g.document,r.request_key,r.input_document,r.result FROM model_receipts r
        JOIN model_grants g USING(grant_id) WHERE grant_id=?""", (grant_id,)).fetchall()
    if len(stored) != 1:
        raise ValueError("single original receipt required")
    grant, key, projection, receipt = stored[0]
    grant, projection, receipt = map(json.loads, (grant, projection, receipt))
    raw = json.loads(receipt["content"])
    if (grant["project_id"] != project or grant["purpose"] != "published_result_review_v1:"+role
            or grant["packet_hash"] != seal(projection)
            or key != seal([evidence["identity"], role, seal(projection)])
            or key != receipt["request_key"] or receipt["status"] != "returned" or receipt["budget_breach"]
            or raw != receipt["understanding"] or seal(raw) != event["reply_hash"]):
        raise ValueError("original transport or evidence mismatch")
    allowed = sorted(projection)
    return dict(rejection=rejects[0]["binding"], role=role, original=raw, allowed_refs=allowed,
                required_refs=sorted(review.required_refs(projection,role)),
                invalid_positions=[i for i,k in enumerate(raw["refs"]) if k not in allowed],
                instruction="只补正 refs，使用本工单原投影的顶层字段名，不改变其他字段。")


def reserve(db, root, project, approval, role, grant_id):
    with review._write(db):
        order = _order(db, root, project, approval, role, grant_id)
        subject = ["result_ref_correction", project, approval, role]
        rows = review._history(db, subject)
        if rows:
            raise ValueError("correction already reserved; no resend")
        binding = seal(order)
        review._append(db, subject, rows, dict(op="reserve", binding=binding))
        return dict(order, binding=binding)


def receive(db, root, project, approval, role, grant_id, binding, reply):
    with review._write(db):
        order = _order(db, root, project, approval, role, grant_id)
        subject = ["result_ref_correction", project, approval, role]
        rows = review._history(db, subject)
        if not rows or seal(order) != binding or rows[0]["event"]["binding"] != binding:
            raise ValueError("unbound correction")
        original = order["original"]
        changed = sorted(k for k in (reply.keys() | original.keys()) - {"refs"}
                         if k not in reply or k not in original or reply[k] != original[k]) if isinstance(reply, dict) else []
        try:
            record = review.Receipt.model_validate(reply)
        except ValidationError:
            disposition = "invalid"
        else:
            required = set(order["required_refs"])
            refs = set(record.refs)
            if changed:
                disposition = "needs_lead_review"
            elif (not refs or len(refs) != len(record.refs) or refs - set(order["allowed_refs"])
                  or (record.status == "ok" and not required <= refs)):
                disposition = "invalid"
            else:
                disposition = "accepted_refs_only"
        event = dict(op="receive", binding=binding, disposition=disposition, changed=changed, reply=reply)
        if len(rows) == 1:
            review._append(db, subject, rows, event)
        elif rows[-1]["event"] != event:
            raise ValueError("correction already received")
        return disposition


def signoff(db, root, project, approval, role, grant_id):
    order = _order(db, root, project, approval, role, grant_id)
    corrections = review._history(db, ["result_ref_correction", project, approval, role])
    view, evidence, rows, receipts = review._read(db, root, project, approval)
    if (len(corrections) != 2 or corrections[0]["event"]["binding"] != seal(order)
            or corrections[1]["event"]["binding"] != seal(order)
            or corrections[1]["event"]["disposition"] != "accepted_refs_only"
            or rows[-1]["event"]["op"] != "summary"
            or any(r["event"].get("signoff_role")==role for r in rows)
            or receipts[role]["status"] != "rejected" or role not in rows[-1]["event"]["selection"]["unresolved"]):
        raise ValueError("no open signoff bound to this correction")
    reply = review.Receipt.model_validate(corrections[1]["event"]["reply"]).model_dump()
    projection = json.loads(db.execute("SELECT input_document FROM model_receipts WHERE grant_id=?", (grant_id,)).fetchone()[0])
    field = "coverage" if role == "data" else "statistics"
    packet = dict(corrected_opinion=reply["opinion"], refs=reply["refs"], unresolved=reply.get("unresolved",[]),
                  evidence={field:projection[field]}, former_issue=receipts[role]["opinion"])
    binding = seal([rows[-1]["binding"], corrections[1]["binding"], packet])
    return binding, packet, reply


def apply_signoff(db, root, project, approval, role, grant_id, binding, decision):
    with review._write(db):
        expected, _, reply = signoff(db, root, project, approval, role, grant_id)
        if expected != binding or decision not in ("accept", "retain"):
            raise ValueError("unbound signoff decision")
        view, evidence, rows, receipts = review._read(db, root, project, approval)
        prior = rows[-1]["event"]
        summary = dict(prior["summary"])
        selection = dict(prior["selection"])
        event = dict(op="summary", binding=binding, selection=selection, summary=summary, signoff_decision=decision, signoff_role=role)
        if decision == "accept":
            receipts[role] = reply
            opts = review._lead(view, evidence, rows, receipts)["choices"]
            prefix = "coverage" if role == "data" else "statistics"
            keys = [k for k in opts["answered"] if k == prefix or k.startswith(prefix+".")]
            selection["answered"] = [*selection["answered"], *keys]
            summary["answered"] = [*summary["answered"], *(opts["answered"][k] for k in keys)]
            selection["unresolved"] = list(opts["unresolved"])
            summary["unresolved"] = [opts["unresolved"][k] for k in selection["unresolved"]]
            if not any(r["status"]=="rejected" for r in receipts.values()):
                for part in (summary, selection):
                    part.pop("next_step", None)
            event["accepted_correction"] = dict(role=role, reply=reply)
        review._append(db, review._subject(project, approval), rows, event)
        return review.status(db, root, project, approval)


def dispatch(ws, project, approval, provider):
    """Called once by the claimed successful handoff, never by a read or refresh."""
    args = ws.root, project, approval
    with ws.connection(readonly=True) as db:
        view, _, rows, _ = review._read(db, *args)
        if not view["summary"] or view["state"] != "partial":
            return
        roles = [e["role"] for row in rows if (e:=row["event"])["op"]=="reject" and e["reason"]=="refs"]
    for role in roles:
        owner = (*args, role, provider.role_grants[role])
        with ws.connection() as db:
            order = reserve(db, *owner)
        reply = provider.correct_refs(role, order)
        with ws.connection() as db:
            outcome = receive(db, *owner, order["binding"], reply)
        if outcome != "accepted_refs_only":
            continue
        with ws.connection(readonly=True) as db:
            binding, packet, _ = signoff(db, *owner)
        decision = provider.review_signoff(role, packet)
        if not isinstance(decision,dict) or set(decision)!={"decision"}:
            raise ValueError("invalid signoff receipt")
        with ws.connection() as db:
            apply_signoff(db, *owner, binding, decision["decision"])
