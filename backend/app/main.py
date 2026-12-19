"""FastAPI entrypoint for Andaaz Se hosted backend."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timezone

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, configure_logging, get_settings, validate_uuid4
from app.models.schemas import (
    AuthRequest,
    AuthResponse,
    ConsentRecord,
    InternalProcessRequest,
    JobStage,
    JobStatus,
    RecipeDocument,
    UploadSessionRequest,
    UploadSessionResponse,
)
from app.services.demo_fallback import get_demo_fallback_recipe
from app.services.job_runner import JobRunner
from app.services.lambda_broker import LambdaBroker
from app.services.security import _effective_jwt_secret, create_jwt, require_auth, verify_hmac_request
from app.services.user_store import (
    authenticate_user,
    create_user,
    get_user,
    get_user_cookbook,
    normalize_username,
    upsert_user_cookbook_entry,
)

settings = get_settings()
configure_logging(settings)

app = FastAPI(title="Andaaz Se API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Demo-Access-Code"],
)

_job_runner = JobRunner(settings)
_active_tasks: set[asyncio.Task[None]] = set()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "andaaz-se-backend"}


@app.post("/api/auth/register", response_model=AuthResponse)
async def register(
    req: AuthRequest,
    cfg: Settings = Depends(get_settings),
) -> AuthResponse:
    norm = normalize_username(req.username)
    existing = await get_user(norm, cfg)
    if existing:
        raise HTTPException(status_code=409, detail="Username already exists. Please sign in.")
    await create_user(norm, req.password, cfg)
    token = create_jwt(norm, _effective_jwt_secret(cfg), cfg.jwt_ttl_seconds)
    return AuthResponse(access_token=token, username=norm, expires_in=cfg.jwt_ttl_seconds)


@app.post("/api/auth/login", response_model=AuthResponse)
async def login(
    req: AuthRequest,
    cfg: Settings = Depends(get_settings),
) -> AuthResponse:
    user = await authenticate_user(req.username, req.password, cfg)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    norm = str(user["username"])
    token = create_jwt(norm, _effective_jwt_secret(cfg), cfg.jwt_ttl_seconds)
    return AuthResponse(access_token=token, username=norm, expires_in=cfg.jwt_ttl_seconds)


@app.get("/api/auth/me")
async def auth_me(username: str = Depends(require_auth)) -> dict[str, str]:
    return {"username": username}


@app.get("/api/cookbook")
async def list_my_cookbook(
    username: str = Depends(require_auth),
    cfg: Settings = Depends(get_settings),
) -> list[dict]:
    return await get_user_cookbook(username, cfg)


@app.post("/api/cookbook")
async def save_my_cookbook_entry(
    entry: dict,
    username: str = Depends(require_auth),
    cfg: Settings = Depends(get_settings),
) -> list[dict]:
    if not entry.get("recipe_id") or not entry.get("dish_name"):
        raise HTTPException(status_code=400, detail="recipe_id and dish_name are required")
    return await upsert_user_cookbook_entry(username, entry, cfg)


@app.post("/api/upload-session", response_model=UploadSessionResponse)
async def create_upload_session(
    req: UploadSessionRequest,
    username: str = Depends(require_auth),
    cfg: Settings = Depends(get_settings),
) -> UploadSessionResponse:
    if not req.consent_accepted:
        raise HTTPException(
            status_code=400,
            detail="Explicit recording and external AI processing consent is required before upload.",
        )

    session_id = str(uuid.uuid4())
    recipe_id = str(uuid.uuid4())
    broker = LambdaBroker(cfg)

    presign = await broker.presign_post(
        session_id=session_id,
        extension=req.extension,
        content_type=req.content_type,
    )

    consent_doc = ConsentRecord(
        session_id=session_id,
        accepted=True,
        consent_version=req.consent_version,
        accepted_at=datetime.now(timezone.utc).isoformat(),
    ).model_dump()
    consent_doc["context"] = req.context.model_dump()
    consent_doc["username"] = username
    await broker.put_json(f"jobs/{session_id}/consent.json", consent_doc)

    await _job_runner.write_status_and_heartbeat(
        session_id=session_id,
        recipe_id=recipe_id,
        object_key=presign["object_key"],
        stage=JobStage.UPLOAD_COMPLETED,
        message="Upload session created. Waiting for direct S3 upload...",
    )

    return UploadSessionResponse(
        session_id=session_id,
        recipe_id=recipe_id,
        object_key=presign["object_key"],
        upload_url=presign["url"],
        upload_fields=presign["fields"],
        expires_in=presign["expires_in"],
        max_upload_mb=presign["max_upload_mb"],
    )


@app.post("/internal/process", status_code=202)
async def internal_process(
    request: Request,
    background_tasks: BackgroundTasks,
    x_timestamp: str | None = Header(default=None),
    x_signature: str | None = Header(default=None),
    cfg: Settings = Depends(get_settings),
) -> dict[str, str]:
    raw_body = (await request.body()).decode("utf-8")
    if not verify_hmac_request(cfg.internal_job_secret, x_timestamp, x_signature, raw_body):
        raise HTTPException(status_code=401, detail="Invalid or expired internal HMAC signature")

    payload = InternalProcessRequest.model_validate_json(raw_body)
    validate_uuid4(payload.session_id)

    # Acknowledge immediately with HTTP 202; run in background
    background_tasks.add_task(_job_runner.process_job, payload)
    return {"accepted": "true", "session_id": payload.session_id}


@app.get("/api/jobs/{session_id}/status", response_model=JobStatus, dependencies=[Depends(require_auth)])
async def get_job_status(session_id: str, cfg: Settings = Depends(get_settings)) -> JobStatus:
    try:
        validate_uuid4(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    broker = LambdaBroker(cfg)
    data = await broker.get_json(f"jobs/{session_id}/status.json")
    if not data:
        raise HTTPException(status_code=404, detail="Job status not found")

    status = JobStatus.model_validate(data)
    active_stages = {
        JobStage.EXTRACTING_MEDIA,
        JobStage.TRANSCRIBING,
        JobStage.ANALYSING_VISUALS,
        JobStage.ALIGNING_EVENTS,
        JobStage.BUILDING_RECIPE,
    }
    if status.stage in active_stages:
        age = int(time.time()) - status.updated_at_epoch
        if age > cfg.heartbeat_stale_seconds:
            status.stale = True
            status.stage = JobStage.INTERRUPTED
            status.stage_label = "Interrupted (stale heartbeat)"
            status.message = "Processing appears interrupted. You can safely retry this job."
    return status


@app.post("/api/jobs/{session_id}/retry", dependencies=[Depends(require_auth)])
async def retry_job(session_id: str, cfg: Settings = Depends(get_settings)) -> dict[str, str]:
    try:
        validate_uuid4(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    broker = LambdaBroker(cfg)
    status_data = await broker.get_json(f"jobs/{session_id}/status.json")
    if not status_data or not status_data.get("object_key"):
        raise HTTPException(status_code=404, detail="Job or recording object_key not found")

    res = await broker.redispatch(session_id=session_id, object_key=status_data["object_key"])
    return {"status": "re-dispatched", "session_id": session_id, "detail": str(res)}


@app.get("/api/recipes/{recipe_id}", response_model=RecipeDocument, dependencies=[Depends(require_auth)])
async def get_recipe(recipe_id: str, cfg: Settings = Depends(get_settings)) -> RecipeDocument:
    try:
        validate_uuid4(recipe_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    broker = LambdaBroker(cfg)
    final_data = await broker.get_json(f"recipes/{recipe_id}/recipe.final.json")
    if final_data:
        return RecipeDocument.model_validate(final_data)

    ai_data = await broker.get_json(f"recipes/{recipe_id}/recipe.ai.json")
    if ai_data:
        return RecipeDocument.model_validate(ai_data)

    raise HTTPException(status_code=404, detail="Recipe not found")


@app.put("/api/recipes/{recipe_id}/final", response_model=RecipeDocument, dependencies=[Depends(require_auth)])
async def save_final_recipe(
    recipe_id: str,
    recipe: RecipeDocument,
    cfg: Settings = Depends(get_settings),
) -> RecipeDocument:
    try:
        validate_uuid4(recipe_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if recipe.recipe_id != recipe_id:
        raise HTTPException(status_code=400, detail="recipe_id mismatch")

    recipe.version = "final"
    recipe.updated_at_iso = datetime.now(timezone.utc).isoformat()
    broker = LambdaBroker(cfg)
    # Never overwrite recipe.ai.json; always save user edits to recipe.final.json
    await broker.put_json(f"recipes/{recipe_id}/recipe.final.json", recipe.model_dump())
    return recipe


@app.get("/api/media/presign", dependencies=[Depends(require_auth)])
async def presign_media_get(
    key: str = Query(..., min_length=5, max_length=256),
    cfg: Settings = Depends(get_settings),
) -> dict[str, str]:
    broker = LambdaBroker(cfg)
    url = await broker.presign_get(key)
    return {"key": key, "url": url}


@app.get("/api/demo-fallback", response_model=RecipeDocument, dependencies=[Depends(require_auth)])
async def demo_fallback() -> RecipeDocument:
    """Return a clearly labelled saved demo fallback recipe."""
    return get_demo_fallback_recipe()
