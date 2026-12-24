"""Personal Research Notes & External Influence Signal Links REST API (/api/v2/research-notes/*).

Exposes 4 local-only, 0-LLM endpoints (Package E0):
- GET    /api/v2/research-notes/{subject_type}/{subject_key}
- PUT    /api/v2/research-notes/{subject_type}/{subject_key}
- POST   /api/v2/research-notes/{subject_type}/{subject_key}/signals
- DELETE /api/v2/research-notes/{subject_type}/{subject_key}/signals/{link_id}
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Path as FastAPIPath
from pydantic import BaseModel, ConfigDict, Field

from app.research_notes.service import (
    delete_external_signal_link,
    get_subject_research_notes,
    upsert_external_signal_link,
    upsert_subject_note,
)

SubjectTypeLiteral = Literal[
    "domain",
    "chain_node",
    "standard_object",
    "stock",
    "research_event",
]
SourceCategoryLiteral = Literal[
    "commodity",
    "shipping_energy",
    "us_equity",
    "hk_ccass",
    "tariff_sanction",
    "macro_rate",
]

router = APIRouter(prefix="/research-notes", tags=["research-notes"])


class ResearchNotesResponse(BaseModel):
    ok: bool
    data: dict[str, Any] | None = None
    error: str | None = None


class StructuredThesisPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    core_thesis: list[str] = Field(default_factory=list, max_length=20)
    tracking_metrics: list[str] = Field(default_factory=list, max_length=20)
    target_valuation: str = Field(default="", max_length=300)
    kill_criteria: list[str] = Field(default_factory=list, max_length=20)
    status: Literal["tracking", "validated", "invalidated"] = "tracking"


class NoteUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note_markdown: str | None = Field(default=None, max_length=50000)
    thesis: StructuredThesisPayload | None = None


class SignalLinkUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_category: SourceCategoryLiteral
    source_key: str = Field(min_length=1, max_length=120)
    display_label: str = Field(min_length=1, max_length=120)
    rationale_note: str = Field(default="", max_length=500)
    sort_order: int = Field(default=0, ge=-10000, le=100000)


@router.get("/{subject_type}/{subject_key}", response_model=ResearchNotesResponse)
def api_get_subject_research_notes(
    subject_type: SubjectTypeLiteral,
    subject_key: str = FastAPIPath(min_length=1, max_length=200),
) -> ResearchNotesResponse:
    try:
        data = get_subject_research_notes(subject_type, subject_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ResearchNotesResponse(ok=True, data=data, error=None)


@router.put("/{subject_type}/{subject_key}", response_model=ResearchNotesResponse)
def api_put_subject_research_note(
    subject_type: SubjectTypeLiteral,
    payload: NoteUpsertRequest,
    subject_key: str = FastAPIPath(min_length=1, max_length=200),
) -> ResearchNotesResponse:
    try:
        kwargs: dict[str, Any] = {}
        if "thesis" in payload.model_fields_set:
            kwargs["thesis"] = payload.thesis.model_dump() if payload.thesis is not None else None
        data = upsert_subject_note(
            subject_type,
            subject_key,
            payload.note_markdown if "note_markdown" in payload.model_fields_set else None,
            **kwargs,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ResearchNotesResponse(ok=True, data=data, error=None)


@router.post("/{subject_type}/{subject_key}/signals", response_model=ResearchNotesResponse)
def api_post_external_signal_link(
    subject_type: SubjectTypeLiteral,
    payload: SignalLinkUpsertRequest,
    subject_key: str = FastAPIPath(min_length=1, max_length=200),
) -> ResearchNotesResponse:
    try:
        data = upsert_external_signal_link(
            subject_type,
            subject_key,
            source_category=payload.source_category,
            source_key=payload.source_key,
            display_label=payload.display_label,
            rationale_note=payload.rationale_note,
            sort_order=payload.sort_order,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ResearchNotesResponse(ok=True, data=data, error=None)


@router.delete(
    "/{subject_type}/{subject_key}/signals/{link_id}",
    response_model=ResearchNotesResponse,
)
def api_delete_external_signal_link(
    subject_type: SubjectTypeLiteral,
    subject_key: str = FastAPIPath(min_length=1, max_length=200),
    link_id: int = FastAPIPath(ge=1),
) -> ResearchNotesResponse:
    try:
        data = delete_external_signal_link(subject_type, subject_key, link_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ResearchNotesResponse(ok=True, data=data, error=None)
