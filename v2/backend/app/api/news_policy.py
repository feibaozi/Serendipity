from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.evidence.repository import latest_news_policy_evidence, persist_news_policy_evidence
from app.catalysts.repository import get_catalyst_event_quality, list_catalyst_events
from app.news_policy.service import build_news_policy_feed
from app.data_sources.news_window import read_news_window
from app.data_history.news_archive import archive_news_records, list_news_archive_index, read_archived_news
from app.data_sources.tushare_relay_client import TushareRelayError


class NewsPolicyResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


class RelayAnnouncementFullTextRequest(BaseModel):
    ann_date: str = Field(min_length=8, max_length=10)
    ts_code: str | None = Field(default=None, max_length=16)
    limit: int = Field(default=10, ge=1, le=50)


router = APIRouter(prefix="/news-policy", tags=["news-policy"])


class ManualNavigateRequest(BaseModel):
    news_ids: list[str] = Field(min_length=1, max_length=50)
    mode: Literal["eod_research"] = "eod_research"
    confirm_paid_llm: bool = False


class RetryFailedNewsRequest(BaseModel):
    news_id: str = Field(min_length=1, max_length=128)
    mode: Literal["eod_research"] = "eod_research"
    confirm_paid_llm: bool = False


class QdcNewsImportRequest(BaseModel):
    target_date: str | None = Field(default=None, max_length=10)
    sources: list[str] | None = None
    limit: int = Field(default=300, ge=1, le=1000)
    apply_noise_filter: bool = True


@router.get("/inbox", response_model=NewsPolicyResponse)
def news_policy_inbox(
    available_date: str | None = None,
    source_id: str | None = None,
    keyword: str | None = None,
    status: str = Query(default="all", pattern="^(all|pending|navigated|failed|blocked)$"),
    bucket: str = Query(default="all", pattern="^(all|direct|graph|macro|rest)$"),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
) -> NewsPolicyResponse:
    """Read-only paginated inbox of ingested news with ADR-14 time scope, four-bucket triage & navigation status."""
    from app.db.connection import get_conn
    from app.news_policy.inbox_service import list_news_inbox

    conn = get_conn()
    try:
        data = list_news_inbox(
            conn,
            available_date=available_date,
            source_id=source_id,
            keyword=keyword,
            status=status if isinstance(status, str) else "all",
            bucket=bucket if isinstance(bucket, str) else "all",
            limit=limit,
            offset=offset,
        )
        return NewsPolicyResponse(ok=True, data=data, error=None)
    finally:
        conn.close()


@router.post("/qdc-import", response_model=NewsPolicyResponse)
def news_policy_qdc_import(request: QdcNewsImportRequest) -> NewsPolicyResponse:
    """Zero-LLM daily QDC imai_news pre-cleaning & four-bucket import into app DB."""
    from app.db.connection import get_conn
    from app.news_policy.qdc_triage import import_qdc_news_day

    conn = get_conn()
    try:
        data = import_qdc_news_day(
            conn,
            target_date=request.target_date,
            sources=request.sources,
            limit=request.limit,
            apply_noise_filter=request.apply_noise_filter,
        )
        return NewsPolicyResponse(ok=True, data=data, error=None)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/inbox/{news_id}/detail", response_model=NewsPolicyResponse)
def news_policy_inbox_detail(news_id: str) -> NewsPolicyResponse:
    """Read-only 0-LLM full detail aggregation for the news deep-read drawer."""
    from app.db.connection import get_conn
    from app.news_policy.inbox_service import get_news_inbox_detail

    conn = get_conn()
    try:
        data = get_news_inbox_detail(conn, news_id)
        return NewsPolicyResponse(ok=True, data=data, error=None)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/unmapped-entity-clues", response_model=NewsPolicyResponse)
def news_policy_unmapped_entity_clues(
    min_news_count: int = Query(default=2, ge=1, le=100),
    exclude_market_only: bool = True,
    limit: int = Query(default=30, ge=1, le=100),
) -> NewsPolicyResponse:
    """Read-only 0-LLM extraction of high-frequency unmapped entity clues for M2 graph growth."""
    from app.db.connection import get_conn
    from app.news_policy.entity_clues import extract_unmapped_entity_clues

    conn = get_conn()
    try:
        data = extract_unmapped_entity_clues(
            conn,
            min_news_count=min_news_count if isinstance(min_news_count, int) else 2,
            exclude_market_only=exclude_market_only if isinstance(exclude_market_only, bool) else True,
            limit=limit if isinstance(limit, int) else 30,
        )
        return NewsPolicyResponse(ok=True, data=data, error=None)
    finally:
        conn.close()


@router.post("/manual-navigate", response_model=NewsPolicyResponse)
def news_policy_manual_navigate(request: ManualNavigateRequest) -> NewsPolicyResponse:
    """Controlled manual EOD light-navigation trigger for 1..5 user-selected news items."""
    from app.db.connection import get_conn
    from app.news_policy.inbox_service import ManualNavigateBusyError, manual_navigate_news

    if request.confirm_paid_llm is not True:
        raise HTTPException(
            status_code=403,
            detail="Explicit confirm_paid_llm=true is required before triggering paid LLM navigation",
        )
    conn = get_conn()
    try:
        data = manual_navigate_news(
            conn,
            news_ids=request.news_ids,
            mode=request.mode,
            confirm_paid_llm=request.confirm_paid_llm,
        )
        return NewsPolicyResponse(ok=True, data=data, error=None)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ManualNavigateBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/retry-failed", response_model=NewsPolicyResponse)
def news_policy_retry_failed(request: RetryFailedNewsRequest) -> NewsPolicyResponse:
    """Checkpoint retry for a single failed news item (reuses completed source_low & screening)."""
    from app.db.connection import get_conn
    from app.news_policy.inbox_service import ManualNavigateBusyError, retry_failed_news

    if request.confirm_paid_llm is not True:
        raise HTTPException(
            status_code=403,
            detail="Explicit confirm_paid_llm=true is required before retrying failed LLM navigation",
        )
    conn = get_conn()
    try:
        data = retry_failed_news(
            conn,
            news_id=request.news_id,
            confirm_paid_llm=request.confirm_paid_llm,
            mode=request.mode,
        )
        return NewsPolicyResponse(ok=True, data=data, error=None)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ManualNavigateBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get('/processing-records', response_model=NewsPolicyResponse)
def processing_records(published_date: str | None = None, source_id: str | None = None,
                       limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0, le=100000)):
    from app.db.connection import get_conn
    from app.news_policy.processing_records import list_processing_records
    conn = get_conn()
    try:
        return NewsPolicyResponse(ok=True, data=list_processing_records(conn,
            published_date=published_date, source_id=source_id, limit=limit, offset=offset))
    except ValueError as exc:
        return NewsPolicyResponse(ok=False, error=str(exc))
    finally:
        conn.close()


@router.get('/processing-records/{run_key}', response_model=NewsPolicyResponse)
def processing_record(run_key: str):
    from fastapi import HTTPException
    from app.db.connection import get_conn
    from app.news_policy.processing_records import get_processing_record
    conn = get_conn()
    try:
        result = get_processing_record(conn, run_key)
        if result is None:
            raise HTTPException(status_code=404, detail='processing_record_not_found')
        return NewsPolicyResponse(ok=True, data=result)
    finally:
        conn.close()


class CollectOriginalRequest(BaseModel):
    expected_version: str = Field(min_length=64, max_length=64)


class RetryOriginalRequest(BaseModel):
    identity: str = Field(min_length=1, max_length=96)
    version: str = Field(min_length=1, max_length=96)


@router.post('/processing-records/{run_key}/collect', response_model=NewsPolicyResponse)
def collect_original(run_key: str, request: CollectOriginalRequest):
    from app.db.connection import get_conn
    from app.news_policy.personal_knowledge import collect
    conn = get_conn()
    try:
        return NewsPolicyResponse(ok=True, data=collect(conn, run_key, request.expected_version))
    except (ValueError, OSError) as exc:
        return NewsPolicyResponse(ok=False, error=str(exc))
    finally:
        conn.close()


@router.post('/personal-library/retry', response_model=NewsPolicyResponse)
def retry_original(request: RetryOriginalRequest):
    from app.news_policy.personal_knowledge import configured_root, retry
    try:
        root = configured_root()
        if root is None:
            raise ValueError('personal_library_not_configured')
        return NewsPolicyResponse(ok=True, data=retry(root, request.identity, request.version))
    except (ValueError, OSError) as exc:
        return NewsPolicyResponse(ok=False, error=str(exc))


@router.post("/relay-announcements/full-text", response_model=NewsPolicyResponse)
def import_relay_announcement_full_text_endpoint(
    request: RelayAnnouncementFullTextRequest,
) -> NewsPolicyResponse:
    """Import selected official announcement PDFs into the existing fact table."""

    try:
        from app.news_policy.tushare_relay_announcements import import_relay_announcement_full_text

        result = import_relay_announcement_full_text(
            ann_date=request.ann_date,
            ts_code=request.ts_code,
            limit=request.limit,
        )
    except (ValueError, OSError, TushareRelayError) as exc:
        return NewsPolicyResponse(ok=False, data=None, error=str(exc))
    return NewsPolicyResponse(ok=True, data=result, error=None)


@router.get("/feed", response_model=NewsPolicyResponse)
def news_policy_feed(
    domain_id: str | None = None,
    symbol: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> NewsPolicyResponse:
    result = build_news_policy_feed(domain_id=domain_id, symbol=symbol, limit=limit)
    return NewsPolicyResponse(**result)


@router.get("/window", response_model=NewsPolicyResponse)
def news_policy_window(
    start_date: str,
    end_date: str | None = None,
    source_id: str | None = None,
    cursor: str | None = None,
    symbol: str | None = None,
    prefer_history: bool = True,
    page_size: int = Query(default=100, ge=1, le=500),
) -> NewsPolicyResponse:
    try:
        result = read_news_window(
            start_date,
            end_date,
            source_id=source_id,
            cursor=cursor,
            page_size=page_size,
            prefer_history=prefer_history,
            symbol=symbol,
        )
    except ValueError as exc:
        return NewsPolicyResponse(ok=False, data=None, error=str(exc))
    return NewsPolicyResponse(ok=True, data=result.to_dict(), error=None)


@router.post("/archive", response_model=NewsPolicyResponse)
def archive_news_policy(
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
) -> NewsPolicyResponse:
    result = archive_news_records(start_date=start_date, end_date=end_date, limit=limit)
    return NewsPolicyResponse(ok=True, data=result, error=None)


@router.get("/archive", response_model=NewsPolicyResponse)
def news_policy_archive_index(
    news_id: str | None = None,
    content_hash: str | None = None,
    limit: int = Query(default=100, ge=1, le=5000),
) -> NewsPolicyResponse:
    rows = list_news_archive_index(news_id=news_id, content_hash=content_hash, limit=limit)
    return NewsPolicyResponse(ok=True, data={"records": rows, "count": len(rows)}, error=None)


@router.get("/archive/{news_id}", response_model=NewsPolicyResponse)
def news_policy_archive_payload(
    news_id: str,
    content_hash: str | None = None,
    limit: int = Query(default=100, ge=1, le=5000),
) -> NewsPolicyResponse:
    result = read_archived_news(news_id=news_id, content_hash=content_hash, limit=limit)
    return NewsPolicyResponse(ok=result.get("status") != "failed", data=result, error=None)


@router.post("/evidence", response_model=NewsPolicyResponse)
def persist_news_policy_evidence_endpoint(
    domain_id: str | None = None,
    symbol: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> NewsPolicyResponse:
    result = build_news_policy_feed(domain_id=domain_id, symbol=symbol, limit=limit)
    if not result.get("ok"):
        return NewsPolicyResponse(**result)
    feed = result.get("data") or {}
    evidence = persist_news_policy_evidence(feed)
    return NewsPolicyResponse(ok=True, data={"feed": feed, "evidence": evidence}, error=None)


@router.get("/evidence", response_model=NewsPolicyResponse)
def latest_news_policy_evidence_endpoint(domain_id: str | None = None, symbol: str | None = None) -> NewsPolicyResponse:
    evidence = latest_news_policy_evidence(domain_id=domain_id, symbol=symbol)
    return NewsPolicyResponse(ok=True, data=evidence, error=None)


@router.get("/catalysts", response_model=NewsPolicyResponse)
def catalyst_events(
    domain_id: str | None = None,
    theme_id: str | None = None,
    event_type: str | None = None,
    direction: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
) -> NewsPolicyResponse:
    events = list_catalyst_events(
        domain_id=domain_id,
        theme_id=theme_id,
        event_type=event_type,
        direction=direction,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )
    return NewsPolicyResponse(
        ok=True,
        data={"events": events, "count": len(events), "quality": get_catalyst_event_quality(domain_id=domain_id)},
        error=None,
    )
