"""Single lead adjudication of a bound mutual dependency. No provider or dispatch."""
from typing import Annotated, Literal
from contextlib import closing
import sqlite3

from pydantic import StringConstraints, TypeAdapter

from app.research_lab import specialist_rounds, team_dispatch
from app.research_lab.planning import Contract, canonical, seal
from .research_metadata_jobs import MetadataDecision, MetadataDependencyCycle, compile_jobs


Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class CycleNotReleased(ValueError):
    """Definitive pre-send denial, not a claim about an unknown model response."""


class First(Contract):
    action: Literal["first_check"]
    task_ref: Note
    reason: Note


class Blocked(Contract):
    action: Literal["blocked"]
    missing_premise: Note


_REPLY = TypeAdapter(First | Blocked)


def _subject(project, version, receipt):
    if not all(isinstance(s, str) and s.strip() for s in (project, version, receipt)):
        raise ValueError("project, question version and original lead receipt required")
    return ["metadata_cycle", project, version, receipt]


def _append(db, subject, rows, event):
    body = dict(decision=dict(subject=subject), parent=rows[-1]["binding"] if rows else None, event=event)
    binding = seal(body)
    db.execute("INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES (?,?,?,?)",
               (seal(subject), len(rows)+1, binding, canonical(body)))
    return binding


def _cycle(question, raw, materials, version):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("original question required")
    from .research_metadata_jobs import decision_contract
    decision = decision_contract(materials).model_validate(raw)
    try:
        compile_jobs(question, raw, review_version=version, allowed_refs=materials)
    except MetadataDependencyCycle:
        return decision
    raise ValueError("no cycle to adjudicate")


def claim_event(question, raw, materials, version):
    decision = _cycle(question, raw, materials, version)
    assignments = [a.model_dump() for a in decision.assignments]
    refs = sorted({ref for a in decision.assignments for ref in a.refs} - {"_question"})
    packet = dict(question=question, assignments=assignments,
                  instruction="只裁决原派工互等。若某一整项任务无需前置答复即可先做，选择该 task_ref 并说明依据；"
                              "否则返回 blocked 与缺少的前提。不得换题、改变交付、添加来源或授权执行。",
                  schema=_REPLY.json_schema())
    first = packet["schema"]["$defs"]["First"]
    first["properties"]["task_ref"]["enum"] = [a.task_ref for a in decision.assignments]
    return dict(packet=packet, raw=raw, material_hash=seal({ref:materials[ref] for ref in refs}))


def claim(db, project, *, version, receipt, question, raw, materials):
    """Caller verifies receipt/raw against original ledger and commits BEFORE transport."""
    subject = _subject(project, version, receipt)
    event = claim_event(question, raw, materials, version)
    with team_dispatch._write(db):
        specialist_rounds.initialize(db)
        rows = specialist_rounds.history(db, subject)
        if rows:
            if rows[0]["event"] != event:
                raise ValueError("original receipt or permitted materials changed")
            return dict(state="resolved" if len(rows)>1 else "await_reconciliation",
                        ticket=rows[0]["binding"], packet=None,
                        result=rows[-1]["event"]["result"] if len(rows)>1 else None)
        ticket = _append(db, subject, rows, event)
        return dict(state="claimed", ticket=ticket, packet=event["packet"], result=None)


def receive(db, project, *, version, receipt, ticket, materials, reply):
    """Caller verifies current version, permissions and actual reply/ticket before import."""
    subject = _subject(project, version, receipt)
    parsed = _REPLY.validate_python(reply)
    with team_dispatch._write(db):
        rows = specialist_rounds.history(db, subject)
        if not rows or rows[0]["binding"] != ticket:
            raise ValueError("not the claimed adjudication ticket")
        frozen = rows[0]["event"]
        jobs = frozen["packet"]["assignments"]
        refs = {ref for a in jobs for ref in a["refs"]} - {"_question"}
        if refs - materials.keys() or seal({k:materials[k] for k in refs}) != frozen["material_hash"]:
            raise ValueError("permitted materials changed")
        if isinstance(parsed, First) and parsed.task_ref not in {job["task_ref"] for job in jobs}:
            raise ValueError("unassigned first task")
        first = next((dict(job, depends_on=[]) for job in jobs
                      if isinstance(parsed, First) and job["task_ref"] == parsed.task_ref), None)
        pending = [job for job in jobs if first is None or job["task_ref"] != first["task_ref"]]
        result = dict(question=frozen["packet"]["question"], verdict=parsed.model_dump(),
                      first=first, pending=pending, authorized_to_execute=False)
        event = dict(result=result)
        if len(rows) == 1:
            _append(db, subject, rows, event)
        elif rows[-1]["event"] != event:
            raise ValueError("conflicting adjudication")
        return result


def lead_ticket(project, version):
    return seal(["precompute_team", project, version, "lead"])


def journal(review_path):
    path = review_path.with_suffix(".cycle.sqlite")
    if path.is_symlink():
        raise ValueError("unexpected cycle journal")
    return path


def saved(review_path, project, version):
    path = journal(review_path)
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
            return []
        return specialist_rounds.history(db, _subject(project, version, lead_ticket(project, version)))


def resolve(review_path, project, version, question, materials, raw, provider):
    receipt = lead_ticket(project, version)
    with closing(sqlite3.connect(journal(review_path))) as db:
        with db:
            c = claim(db, project, version=version, receipt=receipt, question=question, raw=raw, materials=materials)
        def local_block(reason):
            subject = _subject(project, version, receipt)
            with db, team_dispatch._write(db):
                rows = specialist_rounds.history(db, subject)
                if len(rows) != 1 or rows[0]["binding"] != c["ticket"]:
                    raise ValueError("cycle claim already disposed")
                result = dict(question=question, first=None, pending=raw["assignments"],
                              verdict=dict(action="local_block", missing_premise=reason), authorized_to_execute=False)
                _append(db, subject, rows, dict(result=result))
            return None, "cycle_blocked", reason
        result = c["result"]
        if result is None:
            if c["packet"] is None:
                read = getattr(provider, "known_cycle", None)
                reply = read(c["ticket"]) if callable(read) else None
                if reply is None:
                    return None, "cycle_pending", "负责人裁决已领取，等待原回执对账。"
            else:
                send = getattr(provider, "adjudicate", None)
                if not callable(send):
                    return local_block("当前许可不含依赖环裁决。")
                try:
                    reply = send(c["ticket"], c["packet"])
                except CycleNotReleased as exc:
                    return local_block(str(exc))
            try:
                with db:
                    result = receive(db, project, version=version, receipt=receipt, ticket=c["ticket"],
                                     materials=materials, reply=reply)
            except ValueError:
                return local_block("裁决回执与原检查、范围或版本不符，不重复询问。")
        if result["first"] is None:
            return None, "cycle_blocked", result["verdict"]["missing_premise"]
        revised = dict(raw, assignments=[result["first"], *result["pending"]])
        try:
            compiled = compile_jobs(question, revised, review_version=version, allowed_refs=materials)
        except MetadataDependencyCycle:
            return None, "cycle_blocked", "裁决后仍有任务循环依赖，保留原任务和负责人裁决。"
        return compiled, None, None
