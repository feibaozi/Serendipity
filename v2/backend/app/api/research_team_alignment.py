"""Authenticated local alignment and durable polling under existing team consent."""
import sqlite3

from fastapi import APIRouter, Depends, Response

from app.research_lab import chain_budget, team_alignment
from . import research_lab as api


router = APIRouter(prefix="/research-lab", tags=["research-lab"],
                   dependencies=[Depends(api.require_local_operator), Depends(api.project_lifecycle_guard)])


def approved_materials(root, project):
    from . import research_team_round
    question, materials, _, _ = research_team_round.context(root, project)
    return dict({key: value for key, value in materials.items()
                 if key not in {"answers", "alignment", "alignment_pending"}}, _question=question)


def enqueue(root, project):
    return team_alignment.enqueue(root, project, approved_materials(root, project))


def consume_one(root, *, local_review):
    if not callable(local_review):
        return False
    from . import research_team_round, research_team_worker, research_role_transport
    for project in team_alignment.pending_projects(root):
        try:
            materials = approved_materials(root, project)
            team_alignment.enqueue(root, project, materials)
            worked = team_alignment.consume(root, project, materials, local_review)
            if team_alignment.projection(root, project, materials) is None:
                if worked:
                    return True
                continue
            chain = chain_budget.project_status(root, project)["chain"]
            if not chain or not chain.get("team_authorization") or chain["effective_state"] != "active":
                if worked:
                    return True
                continue
            _, _, version, _ = research_team_round.context(root, project)
            if any(job.review_version == version for job in research_team_worker.jobs(root, project)):
                if worked:
                    return True
                continue
            research_team_worker.enqueue(root, project, version, lambda **kwargs:
                research_role_transport.team_provider(root, project, **kwargs))
            return True
        except (ValueError, KeyError, FileNotFoundError, PermissionError, sqlite3.DatabaseError):
            # A stale or unprojectable local task does not suspend other projects.
            continue
    return False


@router.get("/projects/{project}/team-alignment")
def alignment_status(project: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return api._read(lambda: team_alignment.status(api.WORKSPACE_ROOT, project,
                    approved_materials(api.WORKSPACE_ROOT, project)))


@router.post("/projects/{project}/team-alignment", dependencies=[Depends(api.json_only)], status_code=202)
def request_alignment(project: str):
    return api._read(enqueue, api.WORKSPACE_ROOT, project)
