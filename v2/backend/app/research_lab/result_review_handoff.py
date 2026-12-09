"""Local handoff from a committed terminal receipt. Reads never claim work."""
import json
import re

TABLE = """CREATE TABLE IF NOT EXISTS result_review_handoffs(
    project_id TEXT NOT NULL, approval_id TEXT PRIMARY KEY, attempt_id TEXT NOT NULL,
    plan_hash TEXT NOT NULL, state TEXT NOT NULL)"""


def enqueue(conn, project, record, *, enabled):
    receipt = record.get("run_receipt", {})
    binding = record.get("attempt_binding")
    if (record["status"] != "succeeded" or receipt.get("status") != "succeeded" or not binding
            or binding != {k: receipt.get(k) for k in ("attempt_id", "fingerprint", "inputs")}):
        return None
    attempt = binding["attempt_id"]
    conn.execute("INSERT INTO result_review_handoffs VALUES (?,?,?,?,?)",
                 (project, record["approval_id"], attempt, record["plan_hash"], "pending" if enabled else "unavailable"))
    return attempt


def _bound(root, project, approval_id, attempt_id):
    from .run_results import bound_run
    from .dialogue import connection, read_dialogue
    read_dialogue(root, project)  # Local OS owner, never an identity supplied by the client.
    if not all(isinstance(i, str) and re.fullmatch("[0-9a-f]{32}", i) for i in (approval_id, attempt_id)):
        raise ValueError("invalid result locator")
    with connection(root) as db:
        run, plan = bound_run(db,root,project,approval_id)
        receipt = run.get("run_receipt") or {}
        if (run["status"] != "succeeded" or receipt.get("status") != "succeeded"
                or run["approval_id"] != approval_id or receipt.get("attempt_id") != attempt_id
                or run.get("attempt_binding") != {k: receipt.get(k) for k in ("attempt_id","inputs","fingerprint")}):
            raise ValueError("successful result binding required")
        proposal = db.execute("SELECT document FROM flow_proposals WHERE project_id=? AND proposal_id=? AND epoch=?",
                              (project, plan["proposal_id"], plan["epoch"])).fetchone()
        if not proposal:
            raise ValueError("frozen proposal missing")
        question = json.loads(proposal[0])["understanding"]["original_text"]
        if not isinstance(question, str) or not question.strip():
            raise ValueError("frozen question missing")
    return plan, question


def trusted_result(root, project, approval_id, attempt_id):
    from .run_results import read_result
    plan, question = _bound(root, project, approval_id, attempt_id)
    detail = read_result(root, project, approval_id)
    locator = dict(project_id=project, approval_id=approval_id, attempt_id=attempt_id, plan_hash=plan["plan_hash"])
    if any(detail["provenance"].get(k) != v for k,v in locator.items()):
        raise ValueError("verified result belongs to another run")
    return dict(**locator, question=question, result=detail)


def read_handoff(root, project, approval_id, attempt_id):
    from .dialogue import connection
    plan, _ = _bound(root, project, approval_id, attempt_id)
    with connection(root) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='result_review_handoffs'").fetchone():
            return None
        row = db.execute("SELECT * FROM result_review_handoffs WHERE approval_id=?", (approval_id,)).fetchone()
        if row is None:
            return None
        if (row["project_id"],row["attempt_id"],row["plan_hash"]) != (project,attempt_id,plan["plan_hash"]):
            raise ValueError("result review binding mismatch")
        return dict(project_id=project, approval_id=approval_id, attempt_id=attempt_id, plan_hash=plan["plan_hash"],
                    state=row["state"])


def deliver(ws, project, approval_id, attempt_id, provider):
    if provider is None:
        return
    locator = (project, approval_id, attempt_id)
    plan, _ = _bound(ws.root, *locator)
    with ws.connection() as db:
        changed = db.execute("""UPDATE result_review_handoffs SET state='claimed'
            WHERE project_id=? AND approval_id=? AND attempt_id=? AND state='pending'
            AND plan_hash=? AND NOT EXISTS (SELECT 1 FROM flow_v2_starts s
                WHERE s.approval_id=result_review_handoffs.approval_id
                AND json_type(s.document,'$.result_review_release') IS NOT NULL)
            RETURNING plan_hash""", (*locator, plan["plan_hash"])).fetchone()
        if not changed:
            return
        keys = (*locator, changed[0])
    deliver_claimed(ws, keys, provider)


def deliver_claimed(ws, keys, provider):
    from . import result_team_review as core
    project, approval_id, attempt_id, _ = keys
    locator = keys[:3]
    where = " WHERE project_id=? AND approval_id=? AND attempt_id=? AND plan_hash=?"
    try:
        source = trusted_result(ws.root, *locator)
        with ws.connection() as db:
            event = core.trigger_handoff(db, ws.root, source)
        if not event["created"] or set(event["packets"]) != set(core.ROLES):
            raise ValueError("unbound result review packets")
        args = (ws.root, project, approval_id)
        # The transport reserves and settles on the same chain using its own writer.
        for role, packet in event["packets"].items():
            binding = packet["binding"]
            try:
                reply = provider.role(role, packet)
            except RuntimeError:
                reply = dict(status="failed", opinion="专员调用失败，未取得意见。", refs=[])
            with ws.connection() as db:
                view = core.collect(db, *args, role=role, binding=binding, reply=reply, journal_rejection=True)
            if view["state"] == "conflict":
                raise ValueError("conflicting result evidence; summary withheld")
        with ws.connection(readonly=True) as db:
            packet = core.summary_packet(db, *args)
        binding = packet["binding"]
        reply = provider.summary(packet)
        with ws.connection() as db:
            core.summarize(db, *args, binding=binding, reply=reply, claimed_handoff=keys)
        status = "returned"
        if getattr(provider, "allow_ref_correction", False):
            from .result_ref_correction import dispatch
            dispatch(ws, project, approval_id, provider)
    except Exception:
        # A supplementary transport failure cannot revoke the committed first summary.
        with ws.connection(readonly=True) as db:
            current = core.status(db,ws.root,project,approval_id)
        status = "returned" if current["summary"] else "failed"
    with ws.connection() as db:
        db.execute("UPDATE result_review_handoffs SET state=?"+where+" AND state='claimed'", (status, *keys))
