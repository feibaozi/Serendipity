from __future__ import annotations

from datetime import date
import sqlite3
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.evidence.facts import get_fact_evidence
from app.knowledge.market_driver_patch import (
    IMPACT_PATTERN, build_market_driver_patch_preview, accept_market_driver_patch, reject_market_driver_patch,
)
from app.knowledge.obsidian_source import build_obsidian_source_preview, export_obsidian_source
from app.knowledge.obsidian_impact_summary import (
    build_obsidian_impact_summary_preview,
    export_obsidian_impact_summary,
)
from app.knowledge.affected_pages import list_affected_pages
from app.knowledge.vault_lint import scan_vault
from app.knowledge.knowledge_patch import (
    accept_knowledge_patch,
    accept_knowledge_patch_batch,
    build_knowledge_patch_batch_preview,
    build_knowledge_patch_preview,
    reject_knowledge_patch_batch,
    reject_knowledge_patch,
)
from app.knowledge.knowledge_summary import (
    accept_knowledge_summary_patch,
    accept_knowledge_summary_patch_batch,
    build_knowledge_summary_patch_batch_preview,
    build_knowledge_summary_patch_preview,
    reject_knowledge_summary_patch_batch,
    reject_knowledge_summary_patch,
)
from app.knowledge.research_synthesis import (
    accept_research_synthesis_patch,
    build_research_synthesis_patch_preview,
    reject_research_synthesis_patch,
)
from app.knowledge.knowledge_writeback import (
    accept_knowledge_writeback,
    build_knowledge_writeback_preview,
    reject_knowledge_writeback,
)
from app.knowledge.daily_update import run_daily_knowledge_update
from app.knowledge.standard_text_patch import (
    build_standard_text_patch_preview, accept_standard_text_patch, reject_standard_text_patch,
)
from app.knowledge.knowledge_rollback import rollback_knowledge_change_set
from app.knowledge.change_set_repository import list_knowledge_change_sets, register_knowledge_change_set
from app.evidence.repository import get_evidence_relation, get_evidence_relation_context, list_evidence_relation_review_history, get_evidence_relation_stats, get_evidence_text_quality_summary, list_evidence_graph, list_evidence_relations
from app.evidence.impact_summary import build_text_impact_summary


class EvidenceResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


class ObsidianSourceExportRequest(BaseModel):
    relation_id: str = Field(min_length=1, max_length=120)
    vault_path: str = Field(min_length=1, max_length=1000)
    as_of: str | None = Field(default=None, max_length=10)
    overwrite: bool = False


class ObsidianImpactSummaryExportRequest(BaseModel):
    target_type: Literal["domain", "theme", "chain_node", "stock"]
    target_id: str = Field(min_length=1, max_length=200)
    as_of: str = Field(min_length=10, max_length=10)
    vault_path: str = Field(min_length=1, max_length=1000)
    overwrite: bool = False
    limit: int = Field(default=500, ge=1, le=5000)


class KnowledgePatchPreviewRequest(BaseModel):
    relation_id: str = Field(min_length=1, max_length=120)
    vault_path: str = Field(min_length=1, max_length=1000)
    as_of: str | None = Field(default=None, max_length=10)


class KnowledgePatchDecisionRequest(KnowledgePatchPreviewRequest):
    change_set_id: str = Field(min_length=1, max_length=120)
    confirm_write: bool = False


class MarketDriverPatchPreviewRequest(BaseModel):
    impact_id: str = Field(pattern=IMPACT_PATTERN, max_length=120)
    vault_path: str = Field(min_length=1, max_length=1000)
    as_of: str | None = Field(default=None, min_length=10, max_length=64)


class MarketDriverPatchDecisionRequest(MarketDriverPatchPreviewRequest):
    change_set_id: str = Field(min_length=1, max_length=120)
    confirm_write: bool = False


class StandardTextPatchPreviewRequest(KnowledgePatchPreviewRequest):
    relation_id: str = Field(pattern=r'^stdrel_[0-9a-f]{24}$')
    as_of: str | None = Field(default=None, min_length=10, max_length=64)


class StandardTextPatchDecisionRequest(StandardTextPatchPreviewRequest):
    change_set_id: str = Field(min_length=1, max_length=120)
    confirm_write: bool = False


class KnowledgePatchBatchPreviewRequest(BaseModel):
    relation_ids: list[str] = Field(min_length=2, max_length=20)
    vault_path: str = Field(min_length=1, max_length=1000)
    as_of: str | None = Field(default=None, max_length=10)


class KnowledgePatchBatchDecisionRequest(KnowledgePatchBatchPreviewRequest):
    change_set_id: str = Field(min_length=1, max_length=120)
    confirm_write: bool = False


class KnowledgePatchRollbackRequest(BaseModel):
    change_set_id: str = Field(min_length=1, max_length=120)
    vault_path: str = Field(min_length=1, max_length=1000)
    confirm_rollback: bool = False


class KnowledgeSummaryPatchPreviewRequest(BaseModel):
    relation_id: str = Field(min_length=1, max_length=120)
    vault_path: str = Field(min_length=1, max_length=1000)
    as_of: str = Field(min_length=10, max_length=10)
    force_refresh: bool = False


class KnowledgeSummaryPatchDecisionRequest(KnowledgeSummaryPatchPreviewRequest):
    change_set_id: str = Field(min_length=1, max_length=120)
    confirm_write: bool = False


class KnowledgeSummaryPatchBatchPreviewRequest(BaseModel):
    relation_ids: list[str] = Field(min_length=2, max_length=20)
    vault_path: str = Field(min_length=1, max_length=1000)
    as_of: str = Field(min_length=10, max_length=10)
    force_refresh: bool = False


class KnowledgeSummaryPatchBatchDecisionRequest(KnowledgeSummaryPatchBatchPreviewRequest):
    change_set_id: str = Field(min_length=1, max_length=120)
    confirm_write: bool = False


class ResearchSynthesisPatchPreviewRequest(BaseModel):
    target_type: Literal["domain", "theme", "chain_node", "stock"]
    target_id: str = Field(min_length=1, max_length=200)
    domain_id: str | None = Field(default=None, min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=2000)
    as_of: str = Field(min_length=10, max_length=40)
    vault_path: str = Field(min_length=1, max_length=1000)


class ResearchSynthesisPatchDecisionRequest(ResearchSynthesisPatchPreviewRequest):
    change_set_id: str = Field(min_length=1, max_length=120)
    confirm_write: bool = False


class KnowledgeWritebackPreviewRequest(BaseModel):
    relation_id: str = Field(min_length=1, max_length=120)
    vault_path: str = Field(min_length=1, max_length=1000)
    as_of: str = Field(min_length=10, max_length=10)
    aliases: list[str] = Field(default_factory=list, max_length=12)
    relation_edges: list[dict[str, Any]] = Field(default_factory=list, max_length=12)
    user_viewpoint: str | None = Field(default=None, max_length=2000)
    hypotheses: list[str] = Field(default_factory=list, max_length=12)
    review_tags: list[str] = Field(default_factory=list, max_length=12)


class KnowledgeWritebackDecisionRequest(KnowledgeWritebackPreviewRequest):
    change_set_id: str = Field(min_length=1, max_length=120)
    confirm_write: bool = False


class KnowledgeDailyUpdateRequest(BaseModel):
    as_of: str = Field(min_length=10, max_length=10)
    vault_path: str = Field(min_length=1, max_length=1000)
    relation_limit: int = Field(default=20, ge=1, le=20)


router = APIRouter(prefix="/evidence", tags=["evidence"])


def fact_daily_reader():
    return None


def fact_valuation_reader():
    return None


def fact_main_order_flow_reader():
    return None


def financial_disclosure_reader():
    return None


@router.get('/financial-disclosure', response_model=EvidenceResponse)
def financial_disclosure(
    stock_code: str = Query(min_length=9, max_length=12,
        pattern=r'(?i)^\d{6}\.(?:SH|SZ|BJ|XSHG|XSHE|XBSE)$'),
    report_period: str = Query(min_length=10, max_length=10, pattern=r'^\d{4}-\d{2}-\d{2}$'),
    published_financial_reader=Depends(financial_disclosure_reader),
) -> EvidenceResponse:
    try:
        date.fromisoformat(report_period)
        if published_financial_reader is None:
            return EvidenceResponse(ok=False, data={'status': 'unavailable'},
                                    error='Fixed financial publication is not configured')
        data = published_financial_reader(stock_code.upper(), report_period)
    except (ValueError, TypeError, OSError, sqlite3.Error) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data)


@router.get("/facts", response_model=EvidenceResponse)
def fact_evidence(
    trade_date: str | None = Query(default=None, max_length=10),
    stock_code: str | None = Query(default=None, min_length=6, max_length=12,
        pattern=r'(?i)^\d{6}(?:\.(?:SH|SZ|BJ|XSHG|XSHE|XBSE))?$'),
    stock_limit: int = Query(default=20, ge=1, le=200),
    published_daily_reader=Depends(fact_daily_reader),
    published_valuation_reader=Depends(fact_valuation_reader),
    published_main_order_flow_reader=Depends(fact_main_order_flow_reader),
) -> EvidenceResponse:
    try:
        data = get_fact_evidence(trade_date=trade_date, stock_code=stock_code, stock_limit=stock_limit,
                                 published_daily_reader=published_daily_reader,
                                 published_valuation_reader=published_valuation_reader,
                                 published_main_order_flow_reader=published_main_order_flow_reader)
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/relations", response_model=EvidenceResponse)
def evidence_relations(
    evidence_id: str | None = Query(default=None, max_length=120),
    target_type: str | None = Query(default=None, max_length=40),
    target_id: str | None = Query(default=None, max_length=200),
    review_status: str | None = Query(default=None, max_length=20),
    match_method: str | None = Query(default=None, max_length=20),
    confidence_lt: float | None = Query(default=None, ge=0.0, le=1.0),
    as_of: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=100, ge=1, le=5000),
    offset: int = Query(default=0, ge=0, le=100000),
) -> EvidenceResponse:
    try:
        data = list_evidence_relations(
            evidence_id=evidence_id,
            target_type=target_type,
            target_id=target_id,
            review_status=review_status,
            match_method=match_method,
            confidence_lt=confidence_lt,
            as_of=as_of,
            limit=limit,
            offset=offset,
        )
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/relations/stats", response_model=EvidenceResponse)
def evidence_relation_stats(
    target_type: str | None = Query(default=None, max_length=40),
    match_method: str | None = Query(default=None, max_length=20),
    as_of: str | None = Query(default=None, max_length=10),
) -> EvidenceResponse:
    try:
        data = get_evidence_relation_stats(
            target_type=target_type,
            match_method=match_method,
            as_of=as_of,
        )
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/graph", response_model=EvidenceResponse)
def evidence_graph(
    target_type: str | None = Query(default=None, max_length=40),
    target_id: str | None = Query(default=None, max_length=200),
    review_status: str | None = Query(default=None, max_length=20),
    match_method: str | None = Query(default=None, max_length=20),
    as_of: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=100000),
) -> EvidenceResponse:
    try:
        data = list_evidence_graph(
            target_type=target_type,
            target_id=target_id,
            review_status=review_status,
            match_method=match_method,
            as_of=as_of,
            limit=limit,
            offset=offset,
        )
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/relations/{relation_id}/context", response_model=EvidenceResponse)
def evidence_relation_context(
    relation_id: str,
    as_of: str | None = Query(default=None, max_length=40),
) -> EvidenceResponse:
    try:
        data = get_evidence_relation_context(relation_id, as_of=as_of)
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    if data is None:
        return EvidenceResponse(ok=False, data=None, error=f"relation_id does not exist: {relation_id}")
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/text-quality", response_model=EvidenceResponse)
def evidence_text_quality(
    as_of: str | None = Query(default=None, max_length=10),
) -> EvidenceResponse:
    try:
        data = get_evidence_text_quality_summary(as_of=as_of)
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/impact-summary", response_model=EvidenceResponse)
def evidence_impact_summary(
    as_of: str = Query(..., min_length=10, max_length=10),
    target_type: str = Query(..., min_length=1, max_length=40),
    target_id: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(default=5000, ge=1, le=5000),
) -> EvidenceResponse:
    try:
        data = build_text_impact_summary(
            as_of=as_of,
            target_type=target_type,
            target_id=target_id,
            limit=limit,
        )
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/obsidian-source-preview", response_model=EvidenceResponse)
def evidence_obsidian_source_preview(
    relation_id: str = Query(min_length=1, max_length=120),
    as_of: str | None = Query(default=None, max_length=10),
) -> EvidenceResponse:
    try:
        data = build_obsidian_source_preview(relation_id=relation_id, as_of=as_of)
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/obsidian-source-export", response_model=EvidenceResponse)
def evidence_obsidian_source_export(payload: ObsidianSourceExportRequest) -> EvidenceResponse:
    try:
        data = export_obsidian_source(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/obsidian-impact-summary-preview", response_model=EvidenceResponse)
def evidence_obsidian_impact_summary_preview(
    target_type: Literal["domain", "theme", "chain_node", "stock"] = Query(...),
    target_id: str = Query(..., min_length=1, max_length=200),
    as_of: str = Query(..., min_length=10, max_length=10),
    limit: int = Query(default=500, ge=1, le=5000),
) -> EvidenceResponse:
    try:
        data = build_obsidian_impact_summary_preview(
            target_type=target_type,
            target_id=target_id,
            as_of=as_of,
            limit=limit,
        )
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/obsidian-impact-summary-export", response_model=EvidenceResponse)
def evidence_obsidian_impact_summary_export(
    payload: ObsidianImpactSummaryExportRequest,
) -> EvidenceResponse:
    try:
        data = export_obsidian_impact_summary(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/affected-pages", response_model=EvidenceResponse)
def evidence_affected_pages(
    relation_id: str = Query(min_length=1, max_length=120),
    as_of: str | None = Query(default=None, max_length=10),
    vault_path: str | None = Query(default=None, max_length=1000),
) -> EvidenceResponse:
    try:
        data = list_affected_pages(relation_id=relation_id, as_of=as_of, vault_path=vault_path)
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/vault-lint", response_model=EvidenceResponse)
def evidence_vault_lint(
    vault_path: str = Query(min_length=1, max_length=1000),
    as_of: str | None = Query(default=None, max_length=10),
) -> EvidenceResponse:
    try:
        data = scan_vault(vault_path=vault_path, as_of=as_of)
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-patch-preview", response_model=EvidenceResponse)
def evidence_knowledge_patch_preview(payload: KnowledgePatchPreviewRequest) -> EvidenceResponse:
    try:
        data = build_knowledge_patch_preview(**payload.model_dump())
        if data.get("change_set_id"):
            register_knowledge_change_set(data, payload.vault_path)
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post('/market-driver-knowledge-patch-preview', response_model=EvidenceResponse)
def market_driver_knowledge_patch_preview(payload: MarketDriverPatchPreviewRequest) -> EvidenceResponse:
    try:
        data = build_market_driver_patch_preview(**payload.model_dump())
        register_knowledge_change_set(data, payload.vault_path)
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, error=str(exc))
    return EvidenceResponse(ok=True, data=data)


@router.post('/market-driver-knowledge-patch-accept', response_model=EvidenceResponse)
def market_driver_knowledge_patch_accept(payload: MarketDriverPatchDecisionRequest) -> EvidenceResponse:
    try:
        data = accept_market_driver_patch(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, error=str(exc))
    return EvidenceResponse(ok=True, data=data)


@router.post('/market-driver-knowledge-patch-reject', response_model=EvidenceResponse)
def market_driver_knowledge_patch_reject(payload: MarketDriverPatchDecisionRequest) -> EvidenceResponse:
    try:
        data = reject_market_driver_patch(**payload.model_dump(exclude={'confirm_write'}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, error=str(exc))
    return EvidenceResponse(ok=True, data=data)


@router.post('/standard-text-knowledge-patch-preview', response_model=EvidenceResponse)
def standard_text_knowledge_patch_preview(payload: StandardTextPatchPreviewRequest) -> EvidenceResponse:
    try:
        data = build_standard_text_patch_preview(**payload.model_dump())
        register_knowledge_change_set(data, payload.vault_path)
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, error=str(exc))
    return EvidenceResponse(ok=True, data=data)


@router.post('/standard-text-knowledge-patch-accept', response_model=EvidenceResponse)
def standard_text_knowledge_patch_accept(payload: StandardTextPatchDecisionRequest) -> EvidenceResponse:
    try:
        data = accept_standard_text_patch(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, error=str(exc))
    return EvidenceResponse(ok=True, data=data)


@router.post('/standard-text-knowledge-patch-reject', response_model=EvidenceResponse)
def standard_text_knowledge_patch_reject(payload: StandardTextPatchDecisionRequest) -> EvidenceResponse:
    try:
        data = reject_standard_text_patch(**payload.model_dump(exclude={'confirm_write'}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, error=str(exc))
    return EvidenceResponse(ok=True, data=data)


@router.post("/knowledge-batch-patch-preview", response_model=EvidenceResponse)
def evidence_knowledge_batch_patch_preview(payload: KnowledgePatchBatchPreviewRequest) -> EvidenceResponse:
    try:
        data = build_knowledge_patch_batch_preview(**payload.model_dump())
        if data.get("change_set_id"):
            register_knowledge_change_set(data, payload.vault_path)
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/knowledge-change-sets", response_model=EvidenceResponse)
def evidence_knowledge_change_sets(
    status: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
) -> EvidenceResponse:
    try:
        data = list_knowledge_change_sets(status=status, limit=limit, offset=offset)
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-patch-accept", response_model=EvidenceResponse)
def evidence_knowledge_patch_accept(payload: KnowledgePatchDecisionRequest) -> EvidenceResponse:
    try:
        data = accept_knowledge_patch(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-patch-reject", response_model=EvidenceResponse)
def evidence_knowledge_patch_reject(payload: KnowledgePatchDecisionRequest) -> EvidenceResponse:
    try:
        data = reject_knowledge_patch(**payload.model_dump(exclude={"confirm_write"}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-batch-patch-accept", response_model=EvidenceResponse)
def evidence_knowledge_batch_patch_accept(payload: KnowledgePatchBatchDecisionRequest) -> EvidenceResponse:
    try:
        data = accept_knowledge_patch_batch(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-batch-patch-reject", response_model=EvidenceResponse)
def evidence_knowledge_batch_patch_reject(payload: KnowledgePatchBatchDecisionRequest) -> EvidenceResponse:
    try:
        data = reject_knowledge_patch_batch(**payload.model_dump(exclude={"confirm_write"}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-patch-rollback", response_model=EvidenceResponse)
def evidence_knowledge_patch_rollback(payload: KnowledgePatchRollbackRequest) -> EvidenceResponse:
    try:
        data = rollback_knowledge_change_set(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-summary-patch-preview", response_model=EvidenceResponse)
def evidence_knowledge_summary_patch_preview(
    payload: KnowledgeSummaryPatchPreviewRequest,
) -> EvidenceResponse:
    try:
        data = build_knowledge_summary_patch_preview(**payload.model_dump())
        if data.get("change_set_id"):
            register_knowledge_change_set(data, payload.vault_path)
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-summary-patch-accept", response_model=EvidenceResponse)
def evidence_knowledge_summary_patch_accept(
    payload: KnowledgeSummaryPatchDecisionRequest,
) -> EvidenceResponse:
    try:
        data = accept_knowledge_summary_patch(**payload.model_dump(exclude={"force_refresh"}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-summary-patch-reject", response_model=EvidenceResponse)
def evidence_knowledge_summary_patch_reject(
    payload: KnowledgeSummaryPatchDecisionRequest,
) -> EvidenceResponse:
    try:
        data = reject_knowledge_summary_patch(**payload.model_dump(exclude={"confirm_write", "force_refresh"}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-summary-batch-patch-preview", response_model=EvidenceResponse)
def evidence_knowledge_summary_batch_patch_preview(
    payload: KnowledgeSummaryPatchBatchPreviewRequest,
) -> EvidenceResponse:
    try:
        data = build_knowledge_summary_patch_batch_preview(**payload.model_dump())
        if data.get("change_set_id"):
            register_knowledge_change_set(data, payload.vault_path)
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-summary-batch-patch-accept", response_model=EvidenceResponse)
def evidence_knowledge_summary_batch_patch_accept(
    payload: KnowledgeSummaryPatchBatchDecisionRequest,
) -> EvidenceResponse:
    try:
        data = accept_knowledge_summary_patch_batch(**payload.model_dump(exclude={"force_refresh"}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-summary-batch-patch-reject", response_model=EvidenceResponse)
def evidence_knowledge_summary_batch_patch_reject(
    payload: KnowledgeSummaryPatchBatchDecisionRequest,
) -> EvidenceResponse:
    try:
        data = reject_knowledge_summary_patch_batch(
            **payload.model_dump(exclude={"confirm_write", "force_refresh"})
        )
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/research-synthesis-patch-preview", response_model=EvidenceResponse)
def evidence_research_synthesis_patch_preview(
    payload: ResearchSynthesisPatchPreviewRequest,
) -> EvidenceResponse:
    try:
        data = build_research_synthesis_patch_preview(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/research-synthesis-patch-accept", response_model=EvidenceResponse)
def evidence_research_synthesis_patch_accept(
    payload: ResearchSynthesisPatchDecisionRequest,
) -> EvidenceResponse:
    try:
        data = accept_research_synthesis_patch(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/research-synthesis-patch-reject", response_model=EvidenceResponse)
def evidence_research_synthesis_patch_reject(
    payload: ResearchSynthesisPatchDecisionRequest,
) -> EvidenceResponse:
    try:
        data = reject_research_synthesis_patch(**payload.model_dump(exclude={"confirm_write"}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-writeback-preview", response_model=EvidenceResponse)
def evidence_knowledge_writeback_preview(payload: KnowledgeWritebackPreviewRequest) -> EvidenceResponse:
    try:
        data = build_knowledge_writeback_preview(**payload.model_dump())
        if data.get("change_set_id"):
            register_knowledge_change_set(data, payload.vault_path)
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-writeback-accept", response_model=EvidenceResponse)
def evidence_knowledge_writeback_accept(payload: KnowledgeWritebackDecisionRequest) -> EvidenceResponse:
    try:
        data = accept_knowledge_writeback(**payload.model_dump(exclude={"confirm_write"}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-writeback-reject", response_model=EvidenceResponse)
def evidence_knowledge_writeback_reject(payload: KnowledgeWritebackDecisionRequest) -> EvidenceResponse:
    try:
        data = reject_knowledge_writeback(**payload.model_dump(exclude={"confirm_write"}))
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.post("/knowledge-daily-update", response_model=EvidenceResponse)
def evidence_knowledge_daily_update(payload: KnowledgeDailyUpdateRequest) -> EvidenceResponse:
    try:
        data = run_daily_knowledge_update(**payload.model_dump())
    except (OSError, ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/relations/{relation_id}", response_model=EvidenceResponse)
def evidence_relation_detail(relation_id: str) -> EvidenceResponse:
    data = get_evidence_relation(relation_id)
    if data is None:
        return EvidenceResponse(ok=False, data=None, error=f"relation_id does not exist: {relation_id}")
    return EvidenceResponse(ok=True, data=data, error=None)


@router.get("/relations/{relation_id}/review-history", response_model=EvidenceResponse)
def evidence_relation_review_history(relation_id: str) -> EvidenceResponse:
    try:
        data = list_evidence_relation_review_history(relation_id)
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)


__all__ = ["router"]
