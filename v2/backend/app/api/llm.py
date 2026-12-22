from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.llm.preview import run_theme_preview_chat


class PreviewMessage(BaseModel):
    role: str = Field(min_length=1, max_length=20)
    content: str = Field(min_length=1, max_length=1000000)


class ThemePreviewChatRequest(BaseModel):
    domain_id: str = Field(min_length=1, max_length=120)
    theme_id: str = Field(min_length=1, max_length=120)
    user_message: str = Field(min_length=1, max_length=100000)
    conversation_history: list[PreviewMessage] = Field(default_factory=list, max_length=200)
    confirm_paid_llm: bool = False


class LLMResponse(BaseModel):
    ok: bool
    data: dict[str, Any] | None = None
    error: str | None = None


router = APIRouter(prefix="/llm", tags=["llm"])


@router.post("/theme-preview-chat", response_model=LLMResponse)
def theme_preview_chat(request: ThemePreviewChatRequest) -> LLMResponse:
    if not request.confirm_paid_llm:
        raise HTTPException(
            status_code=403,
            detail="付费 LLM 确认闸门未开启：请显式传入 confirm_paid_llm=true 以确认调用题材预览问答。",
        )
    result = run_theme_preview_chat(
        domain_id=request.domain_id,
        theme_id=request.theme_id,
        user_message=request.user_message,
        conversation_history=[message.model_dump() for message in request.conversation_history],
    )
    return LLMResponse(**result)
