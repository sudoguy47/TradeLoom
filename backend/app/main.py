"""FastAPI application entrypoint."""
import logging
import os
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .config import get_settings
from .database import SessionLocal, init_db
from .mcp import mcp_server, mount_mcp
from .routers import (
    ai_settings,
    audits,
    auth,
    dashboard,
    docs,
    documents,
    eval_lab,
    evidence_graph,
    findings,
    mcp_integrations,
    notifications,
    org,
    rag,
    replay,
    reports,
    workflows,
)
from .services.audit_service import recover_interrupted_audits

logger = logging.getLogger("tradeloom.main")
settings = get_settings()


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        corr_id = (
            request.headers.get("X-Correlation-ID")
            or request.headers.get("X-Request-ID")
            or str(uuid.uuid4())
        )
        request.state.correlation_id = corr_id
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = corr_id
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    runtime_settings = get_settings()
    runtime_settings.validate_production_security()
    init_db()
    os.makedirs(runtime_settings.STORAGE_DIR, exist_ok=True)
    os.makedirs(runtime_settings.REPORTS_DIR, exist_ok=True)

    # Auto-seed demo data if database is fresh and empty
    db = SessionLocal()
    try:
        from .models import User
        if not db.query(User).filter(User.email == "demo@tradeloom.app").first():
            logger.info("Lifespan: Demo user missing, seeding demo data...")
            try:
                from .seed import main as seed_main
                seed_main()
                logger.info("Lifespan: Demo data successfully seeded!")
            except Exception as se:
                logger.error("Lifespan: Failed to auto-seed demo data: %s", se)
    except Exception as exc:
        logger.error("Lifespan: Failed checking user count: %s", exc)
    finally:
        db.close()

    # Recover any audits left hanging from an unexpected shutdown
    db = SessionLocal()
    try:
        recovered = recover_interrupted_audits(db)
        if recovered:
            logger.info("Lifespan: recovered %d interrupted audit(s).", recovered)
    except Exception as exc:
        logger.error("Failed to run startup audit recovery: %s", exc)
    finally:
        db.close()

    session_mgr = getattr(mcp_server, "session_manager", None)
    if session_mgr:
        try:
            async with session_mgr.run():
                yield
        finally:
            session_mgr._has_started = False
    else:
        yield


app = FastAPI(
    title="TradeLoom UCP-600 API",
    version="1.0.0",
    description="AI-assisted trade finance document auditing — LC, Commercial Invoice and Packing List examination with evidence-backed findings.",
    lifespan=lifespan,
)

# Mount Model Context Protocol (MCP) Streamable HTTP and SSE transports
mount_mcp(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Correlation-ID"],
)
app.add_middleware(CorrelationIdMiddleware)


@app.get("/api/v1/health")
def health():
    return {"ok": True, "service": "tradeloom-api", "version": "1.0.0"}


@app.get("/api/v1/ruleset")
def ruleset():
    return {
        "name": settings.RULESET_NAME,
        "version": settings.RULESET_VERSION,
        "llm_provider": settings.LLM_PROVIDER or "offline (deterministic extractor)",
    }


for router in (
    auth.router,
    audits.router,
    documents.router,
    findings.router,
    reports.router,
    notifications.router,
    dashboard.router,
    org.router,
    ai_settings.router,
    rag.router,
    docs.router,
    eval_lab.router,
    evidence_graph.router,
    mcp_integrations.router,
    replay.router,
    workflows.router,
):
    app.include_router(router)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logger.exception("Unhandled exception: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Please contact support."},
    )

