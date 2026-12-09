"""Read-only discovery of committed receipts for parked internal team work."""
from contextlib import closing
import sqlite3

from app.research_lab import specialist_rounds, team_dispatch_summary
from app.research_lab.planning import seal
from . import research_internal_check as checks, research_team_round as review
from .research_role_transport import _Provider


def tickets(root, row, chain):
    """Yield one exact wake identity without acquiring a grant or sending a packet."""
    project, version = row["project_id"], row["review_version"]
    if row["stage"] != "plan" or chain["chain_id"] != row["chain_id"]:
        return
    _, _, current, path = review.context(root, project)
    if current != version or not path.is_file():
        return
    reader = _Provider(root, project, version, chain["chain_id"], chain["owner"], None, True)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        saved = team_dispatch_summary.status(db, version)
        if saved["state"] != "summarized":
            return
        decisions = specialist_rounds.history(db, ["team_disposition", project, version, saved["receipt"]])
        if not decisions or decisions[0]["event"].get("action") != "internal_check_pending":
            return
        request = decisions[0]["event"]["internal_check"]
        seen = set()
        parent_ready = None
        while request["binding"] not in seen:
            seen.add(request["binding"])
            subject = checks._subject(project, version, chain["chain_id"], request)
            rows = specialist_rounds.history(db, subject)
            if not rows:
                if parent_ready is not None:
                    yield seal(["internal_local_ready", parent_ready])
                return
            if rows[0]["event"] != dict(op="claim", request=request):
                return
            checks.bound_source_evidence(db, root, project, version, chain["chain_id"], request)
            if "parent_check" in request:
                result = checks.successor_evidence(db, project, version, chain["chain_id"], request)
                checks._current_result(root, project, version, chain["chain_id"], result)
            last = rows[-1]
            event = last["event"]
            op = event["op"]
            if len(rows) >= 2:
                checks._current_result(root, project, version, chain["chain_id"], rows[1]["event"]["result"])
            if op == "claim":
                raw = reader.internal_check(request, recover_only=True)
            elif op in ("review_claim", "review_repair_claim"):
                raw = reader.internal_review(event["packet"], recover_only=True)
            elif op in ("recipe_claim", "recipe_review_claim"):
                slot = "internal_recipe" if op == "recipe_claim" else "internal_recipe_review"
                raw = reader.internal_recipe(slot, event["packet"], event["ticket"], recover_only=True)
            elif op in ("result", "recipe"):
                # The consumer can perform the next locally unclaimed transition.
                yield seal(["internal_local_ready", last["binding"]])
                return
            elif op in ("review", "recipe_review"):
                decision = event["review"] if op == "review" else event["value"]
                if decision.get("next_request") is not None:
                    parent_ready = last["binding"]
                    request = decision["next_request"]
                    continue
                yield seal(["internal_local_ready", last["binding"]])
                return
            else:
                return
            if raw is not None:
                yield seal(["internal_confirmed_receipt", last["binding"], seal(raw)])
            return
