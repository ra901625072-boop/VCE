"""API endpoints for VCE Smart Copilot (Multimodal AI Transaction & Query Assistant)."""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from backend.core.config import settings
from backend.core.exceptions import BusinessRuleException, NotFoundException
from backend.schemas.ai import (
    AIAskRequest,
    AICommitRequest,
    AICommitResponse,
    AIParseResponse,
    AIQueryResult,
)
from backend.services.ai_service import AIService

router = APIRouter(prefix="/ai", tags=["VCE Smart Copilot"])
service = AIService()

ALLOWED_MIME_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
    "image/gif",
    "application/pdf",
    "text/plain",
}


@router.get("/status")
def get_ai_status():
    """Returns configured AI provider and multimodal readiness (without exposing secrets)."""
    provider = service._effective_provider_name()
    return {
        "provider": provider,
        "model": settings.AI_MODEL,
        "multimodal_enabled": provider in ("gemini", "openai_compatible"),
    }


@router.post("/parse-input", response_model=AIParseResponse)
async def parse_input(
    text: str = Form(default=""),
    mode: str = Form(default="auto"),
    images: Optional[List[UploadFile]] = File(default=None),
    files: Optional[List[UploadFile]] = File(default=None),
):
    """Parses free-form text and/or uploaded images/PDFs into a Human-in-the-Loop Action Preview.

    Never writes to the database. Returns structured drafts, matched entities, splits in integer paise,
    duplicate/Rojmel-lock warnings, and missing fields for operator review.
    """
    if mode not in ("entry", "query", "auto"):
        raise HTTPException(status_code=400, detail="mode must be 'entry', 'query', or 'auto'")

    uploaded = [*(images or []), *(files or [])]
    media_payloads: List[Dict[str, Any]] = []
    for up in uploaded:
        mime = (up.content_type or "application/octet-stream").lower()
        if mime == "image/jpg":
            mime = "image/jpeg"
        if mime not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '{up.content_type}' for '{up.filename}'. Allowed: JPEG, PNG, WebP, GIF, PDF, TXT.",
            )
        raw_bytes = await up.read()
        if len(raw_bytes) > settings.AI_MAX_IMAGE_BYTES:
            raise HTTPException(
                status_code=400,
                detail=f"File '{up.filename}' exceeds maximum allowed size ({settings.AI_MAX_IMAGE_BYTES // (1024 * 1024)} MB).",
            )
        if raw_bytes:
            media_payloads.append(
                {
                    "filename": up.filename or "upload",
                    "mime_type": mime,
                    "data": raw_bytes,
                }
            )

    try:
        return service.parse_input(text=text, files=media_payloads, mode=mode)
    except HTTPException:
        raise
    except NotFoundException as e:
        raise HTTPException(status_code=404, detail=e.message)
    except BusinessRuleException as e:
        raise HTTPException(status_code=400, detail=e.message)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"AI parse failed: {e}")


@router.post("/commit", response_model=AICommitResponse, status_code=status.HTTP_201_CREATED)
def commit_ai_actions(payload: AICommitRequest):
    """Executes user-confirmed structured actions through the dual-DB service layer."""
    try:
        return service.commit_actions(payload)
    except HTTPException:
        raise
    except NotFoundException as e:
        raise HTTPException(status_code=404, detail=e.message)
    except BusinessRuleException as e:
        raise HTTPException(status_code=400, detail=e.message)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/ask", response_model=AIQueryResult)
def ask_ai_ledger(payload: AIAskRequest):
    """Read-only grounded natural-language Q&A over live VCE Pali ledger data."""
    try:
        return service.ask_question(payload)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"AI query failed: {e}")
