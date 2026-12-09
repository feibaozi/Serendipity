from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel


class HealthResponse(BaseModel):
    ok: bool
    service: str
    version: str
    timestamp: str


router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    return HealthResponse(
        ok=True,
        service="serendipity-v2-api",
        version="0.1.0",
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
