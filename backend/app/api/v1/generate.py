from __future__ import annotations

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Analysis
from app.db.session import get_session
from app.schemas.analysis import AnalysisResult, FollowUpEmail, GenerateEmailRequest
from app.services.llm_client import describe_provider_error
from app.services.pipeline import generate_follow_up_email
from app.services.provider_policy import ProviderNotAllowedError, resolve_base_url

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["email"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.post("/generate-email", response_model=FollowUpEmail)
async def create_follow_up_email(
    payload: GenerateEmailRequest,
    session: SessionDep,
) -> FollowUpEmail:
    try:
        resolve_base_url(payload.base_url)
    except ProviderNotAllowedError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    analysis = await session.get(Analysis, payload.analysis_id)
    if analysis is None or not analysis.result_json:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Completed analysis not found.",
        )

    analysis_result = payload.analysis_result or AnalysisResult.model_validate(
        json.loads(analysis.result_json)
    )
    try:
        return await generate_follow_up_email(
            analysis_result=analysis_result,
            base_url=payload.base_url,
            api_key=payload.api_key,
            model=payload.model,
        )
    except Exception as exc:
        logger.exception("Follow-up email generation failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to generate follow-up email. {describe_provider_error(exc)}",
        ) from exc

