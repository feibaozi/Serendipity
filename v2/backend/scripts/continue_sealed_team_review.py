"""Apply the current model-only authorization to the sealed §54.72 review."""
import argparse
from contextlib import closing
from contextvars import ContextVar
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import shutil
import sqlite3
from unittest.mock import patch

from app.api import research_role_transport as transport, research_team_worker as worker
from app.research_lab import chain_budget
from app.research_lab.planning import ResearchWorkspace, canonical, digest, seal


REPO = Path(__file__).resolve().parents[3]
ORIGINAL = REPO / "_tmp/s54-account-rotation"
FIRST_RUN = ORIGINAL.with_name("s54-account-rotation-current")
PREVIOUS = ORIGINAL.with_name("s54-account-rotation-gap-review")
RUN = ORIGINAL.with_name("s54-account-rotation-reference-repair")
RELEASE = "84513ce818b7f4e1f23caffca4e864877f6a3bbc664020af9abed0f82781a659"
VERSION = "2026-11-27-method-reference-repair-v3"
CHANGED = {
    "api/research_role_transport", "api/research_team_round", "api/research_team_tools",
    "api/research_team_worker",
    "app.api.research_internal_check", "app.api.research_internal_recipe",
    "app.research_lab.model_channel",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def record(path, data):
    with path.open("x", encoding="utf-8") as file:
        file.write(canonical(data))


def verify():
    spec = spec_from_file_location("sealed_water_level_review", ORIGINAL / "prepare.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    frozen = read(ORIGINAL / "release.json")
    if seal(frozen) != RELEASE or read(ORIGINAL / "first-wire.json") != frozen["wire"]:
        raise ValueError("original release or first wire differs")
    current = module.candidate()
    changes = {}
    for key in ("code", "added_code"):
        for name, old in frozen[key].items():
            new = current[key][name]
            if old != new:
                if name not in CHANGED:
                    raise ValueError(f"unexpected code change: {name}")
                changes[name] = dict(previous=old, current=new)
                current[key][name] = old
    if current != frozen:
        raise ValueError("original material, projection or route differs")
    with closing(sqlite3.connect((module.ROOT / "metadata.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        names = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
        for table in ("model_grants", "model_receipts", "chain_model_links", "flow_v2_starts"):
            if table in names and db.execute(f"select 1 from {table} limit 1").fetchone():
                raise ValueError("prior authorization, send or compute requires reconciliation")
    if any(ORIGINAL.glob("send-*.json")) or (ORIGINAL / "started.json").exists():
        raise ValueError("original durable send markers require reconciliation")
    from outbound_guard import validate

    parent = read(PREVIOUS / "authorization.json")
    prior_root = PREVIOUS / "workspace"
    project = frozen["project"]
    prior_job, = worker.jobs(prior_root, project)
    prior_chain = chain_budget.project_status(prior_root, project)["chain"]
    if (parent["prior_release"] != RELEASE or parent["review_version"] != frozen["version"]
            or prior_chain["team_authorization"] != parent["prior_authorization"]
            or prior_job.state != "needs_reconciliation" or prior_job.stage != "plan" or prior_job.plan is not None):
        raise ValueError("no unresolved plan-stage review in the preceding authorization")
    reviewed = dict(version=VERSION, prior_release=RELEASE, project=project, prior_authorization=seal(parent),
                    chain_authorization=prior_chain["team_authorization"], prior_job=seal(prior_job.model_dump()),
                    review_version=frozen["version"], first_wire=seal(frozen["wire"]),
                    snapshot=frozen["snapshot_sha256"], scope=frozen["policy_sha256"],
                    limits=chain_budget.TEAM_OBSERVATION_LIMITS, worker_code_changes=changes,
                    runner=digest(Path(__file__)), chain_code=digest(Path(chain_budget.__file__)),
                    access_code=digest(REPO / "v2/backend/app/research_lab/model_access.py"))
    return frozen, reviewed, validate


def run(frozen, authorization, validate):
    project, version = frozen["project"], frozen["version"]
    root = RUN / "workspace"
    RUN.mkdir(exist_ok=True)
    manifest = RUN / "authorization.json"
    if not manifest.exists():
        record(manifest, authorization)
        shutil.copytree(PREVIOUS / "workspace", root)
        with closing(worker._queue(root, "rw")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous, = worker.jobs(root, project)
            if seal(previous.model_dump()) != authorization["prior_job"]:
                raise ValueError("copied terminal job differs from the reviewed receipt")
            db.execute("UPDATE jobs SET state='queued' WHERE job_id=?", (previous.job_id,))
    if read(manifest) != authorization:
        raise ValueError("derived authorization differs from the recorded run")
    chain = chain_budget.project_status(root, project)["chain"]
    if chain.get("team_authorization") != authorization["chain_authorization"]:
        raise ValueError("chain is not bound to the prior authorization")
    chain_id = chain["chain_id"]

    context = ContextVar("current_work_order", default=None)
    call, send = transport._Provider._call, transport.model_channel.send_once

    def bound_call(provider, slot, packet, *, claim=None):
        token = context.set((provider, slot, packet, claim))
        try:
            return call(provider, slot, packet, claim=claim)
        finally:
            context.reset(token)

    def checked_send(route, packet, output, *, before_send, build_messages):
        provider, slot, request, claim = context.get()
        if ((provider.root, provider.project, provider.version, provider.chain) != (root, project, version, chain_id)
                or output is not None or route["endpoint"].rstrip("/") != "https://api.deepseek.com/v1"
                or build_messages.__self__.purpose != "precompute_team:" + slot):
            raise ValueError("send outside authorized review scope")
        wire = build_messages(packet)
        ticket = claim or provider._slot_ticket(slot)
        if any((parent / f"send-{seal(ticket)}.json").exists() for parent in (FIRST_RUN, PREVIOUS)):
            raise ValueError("a previously sent ticket cannot be repeated")

        def check():
            validate(wire, expected=provider._messages(provider._projected(slot, request, claim)))
            if not any(RUN.glob("send-*.json")) and slot != "internal_review_repair":
                raise ValueError("first new send must return the detected reference mismatch")

        def crossed():
            check()
            before_send()
            record(RUN / f"send-{seal(ticket)}.json", dict(ticket=ticket, slot=slot, wire_hash=seal(wire)))

        check()
        return send(route, packet, output, before_send=crossed, build_messages=build_messages)

    with (patch.object(transport._Provider, "_call", bound_call),
          patch.object(transport.model_channel, "send_once", checked_send)):
        while worker.consume_one(root, allow_internal_transport=True):
            pass
    return report(root, project)


def report(root, project):
    records = []
    with ResearchWorkspace(root).connection(readonly=True) as db:
        for row in db.execute("select g.document, r.result from model_grants g join model_receipts r using(grant_id)"):
            grant, reply = map(json.loads, row)
            marker = f"send-{seal(reply['request_key'])}.json"
            records.append(dict(purpose=grant["purpose"], crossed=any((folder / marker).exists()
                                                                      for folder in (FIRST_RUN, PREVIOUS, RUN)),
                                current_version=not any((folder / marker).exists() for folder in (FIRST_RUN, PREVIOUS)),
                                **{key: reply.get(key) for key in ("status", "usage", "elapsed_ms", "cost_micros",
                                                                  "http_status", "error_type", "finish_reason")}))
    return dict(jobs=[dict(state=j.state, stage=j.stage, reason=j.reason, preview=bool(j.plan))
                      for j in worker.jobs(root, project)], receipts=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "run", "report"))
    args = parser.parse_args()
    if args.command == "report":
        print(canonical(report(RUN / "workspace", read(RUN / "authorization.json")["project"])))
    else:
        frozen, authorization, validate = verify()
        print(canonical(authorization if args.command == "verify" else run(frozen, authorization, validate)))
