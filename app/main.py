"""FastAPI application factory with lifespan management."""

from __future__ import annotations

# ── CRITICAL: Load .env BEFORE any langchain imports ──
# LangSmith tracing reads LANGCHAIN_TRACING_V2, LANGCHAIN_API_KEY at import time.
# If dotenv loads after langchain/langgraph imports, tracing stays disabled.
from pathlib import Path as _Path
try:
    from dotenv import load_dotenv as _load_dotenv
    _load_dotenv(_Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

import logging
import logging.handlers
import os
import sys
import time
import traceback
import uuid
from contextlib import asynccontextmanager
from typing import Any

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.config import settings
from app.models.requests import CodeRequest
from app.models.responses import (
    CodeResponse,
    DiagnosisResult,
    ErrorResponse,
    HealthResponse,
    ICD10Match,
)
from app.security import verify_api_key
from db.client import Neo4jClient, sanitize_input
from db import queries
from graph.graph import get_graph_visualization, run_graph

# ── Logging: terminal + file-based with daily rotation ──
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "server.log"

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

# Root logger setup — captures all loggers (core.nodes, db.client, etc.)
root_logger = logging.getLogger()
root_logger.setLevel(logging.DEBUG)

# Handler 1: Console (stdout)
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter(LOG_FORMAT))
root_logger.addHandler(console_handler)

# Handler 2: Rotating file — 10 MB per file, keeps last 5 files
file_handler = logging.handlers.RotatingFileHandler(
    LOG_FILE, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8",
)
file_handler.setLevel(logging.DEBUG)
file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
root_logger.addHandler(file_handler)

# Quiet down noisy third-party loggers in the file
logging.getLogger("neo4j").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)

logger = logging.getLogger("icd10_agent")

# ── Rate limiter ──
limiter = Limiter(key_func=get_remote_address)


# ── Lifespan ──
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: connect Neo4j. Shutdown: close connections."""
    logger.info("=== ICD-10 Agent Starting ===")
    logger.info("LLM Provider: %s, Model: %s", settings.llm_provider, settings.llm_model)
    logger.info("Neo4j URI: %s", settings.neo4j_uri)

    # LangSmith status
    ls_tracing = os.getenv("LANGCHAIN_TRACING_V2", "").lower()
    ls_key = os.getenv("LANGCHAIN_API_KEY", "")
    ls_project = os.getenv("LANGCHAIN_PROJECT", "default")
    if ls_tracing == "true" and ls_key:
        logger.info(
            "LangSmith: ENABLED (project=%s, key=%s...)",
            ls_project, ls_key[:12],
        )
    else:
        logger.info(
            "LangSmith: DISABLED (tracing=%s, key_present=%s)",
            ls_tracing or "unset", bool(ls_key),
        )

    # Connect Neo4j
    client = Neo4jClient.get_instance()
    try:
        client.connect(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password.get_secret_value(),
            database=settings.neo4j_database,
        )
        code_count = queries.count_codes()
        logger.info("Neo4j connected — %d codes loaded", code_count)
    except Exception as e:
        logger.error("Neo4j connection FAILED: %s", e)
        traceback.print_exc(file=sys.stdout)

    yield

    # Shutdown
    client.close()
    logger.info("=== Shutdown complete ===")


# ── App factory ──
def create_app() -> FastAPI:
    app = FastAPI(
        title="ICD-10 AI Coding Agent",
        description="Multi-LLM agent for mapping disease descriptions to ICD-10 codes using LangGraph + Neo4j",
        version="1.0.0",
        debug=True,
        lifespan=lifespan,
    )

    # Middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.is_dev else [],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    # Global exception handler
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        tb = traceback.format_exc()
        logger.error("UNHANDLED EXCEPTION on %s %s", request.method, request.url.path)
        logger.error("%s: %s", type(exc).__name__, exc)
        logger.error(tb)
        # Also force print to stdout
        print(f"\n{'='*60}", flush=True)
        print(f"[UNHANDLED ERROR] {request.method} {request.url.path}", flush=True)
        print(f"{type(exc).__name__}: {exc}", flush=True)
        print(tb, flush=True)
        print(f"{'='*60}\n", flush=True)
        return JSONResponse(
            status_code=500,
            content={"error_code": type(exc).__name__, "message": str(exc)},
        )

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
        return JSONResponse(
            status_code=429,
            content={"error_code": "RATE_LIMITED", "message": "Too many requests"},
        )

    # Security headers middleware
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        return response

    # ── Routes ──

    @app.get("/", tags=["UI"], include_in_schema=False)
    async def chat_ui():
        """Serve the chat UI."""
        chat_path = Path(__file__).resolve().parent.parent / "chat.html"
        return FileResponse(chat_path, media_type="text/html")

    @app.get("/health", response_model=HealthResponse, tags=["Health"])
    async def health():
        """Liveness probe."""
        return HealthResponse(status="ok")

    @app.get("/ready", response_model=HealthResponse, tags=["Health"])
    async def ready():
        """Readiness probe — checks Neo4j connectivity."""
        client = Neo4jClient.get_instance()
        if not client.connected:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "neo4j_connected": False},
            )
        try:
            code_count = queries.count_codes()
            return HealthResponse(
                status="ready",
                neo4j_connected=True,
                codes_loaded=code_count,
                llm_provider=settings.llm_provider,
            )
        except Exception:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "neo4j_connected": False},
            )

    @app.post(
        "/api/v1/code",
        response_model=CodeResponse,
        tags=["Coding"],
        dependencies=[Depends(verify_api_key)],
    )
    @limiter.limit(f"{settings.rate_limit_per_minute}/minute")
    async def code_diagnoses(request: Request, body: CodeRequest):
        """Map disease descriptions to ICD-10 codes."""
        transaction_id = str(uuid.uuid4())
        provider = body.llm_provider or settings.llm_provider
        model = body.llm_model or settings.llm_model

        logger.info(
            "[%s] POST /api/v1/code — %d diagnoses, provider=%s, model=%s",
            transaction_id, len(body.diagnoses), provider, model,
        )

        start = time.perf_counter()
        all_results: list[DiagnosisResult] = []

        for dx in body.diagnoses:
            logger.info("[%s] Processing diagnosis: %s", transaction_id, dx.description[:80])

            # Sanitize input
            try:
                clean_desc = sanitize_input(dx.description)
            except ValueError as e:
                logger.warning("[%s] Input sanitization failed: %s", transaction_id, e)
                all_results.append(DiagnosisResult(
                    diagnosis_id=dx.id,
                    input_description=dx.description,
                    matches=[],
                    error=str(e),
                ))
                continue

            # Run graph
            try:
                logger.info("[%s] Running graph...", transaction_id)
                result = run_graph(
                    diagnosis=clean_desc,
                    provider=provider,
                    model=model,
                    transaction_id=transaction_id,
                )
                logger.info(
                    "[%s] Graph complete — %d results, %d candidates, %dms",
                    transaction_id,
                    len(result.get("results", [])),
                    result.get("candidates_retrieved", 0),
                    result.get("elapsed_ms", 0),
                )
                matches = [
                    ICD10Match(
                        code=r["code"],
                        description=r["description"],
                        match_reason=r["match_reason"],
                        confidence=r.get("confidence", 0.0),
                    )
                    for r in result["results"]
                    if r["code"] != "NOT_FOUND"
                ]
                all_results.append(DiagnosisResult(
                    diagnosis_id=dx.id,
                    input_description=dx.description,
                    matches=matches,
                    error=result.get("error"),
                ))
            except Exception as e:
                tb = traceback.format_exc()
                logger.error("[%s] GRAPH ERROR: %s: %s", transaction_id, type(e).__name__, e)
                logger.error(tb)
                print(f"\n[GRAPH ERROR] {type(e).__name__}: {e}\n{tb}", flush=True)
                all_results.append(DiagnosisResult(
                    diagnosis_id=dx.id,
                    input_description=dx.description,
                    matches=[],
                    error=f"Agent error: {type(e).__name__}: {e}",
                ))

        elapsed_ms = round((time.perf_counter() - start) * 1000)
        logger.info("[%s] Request complete — %dms", transaction_id, elapsed_ms)

        return CodeResponse(
            transaction_id=transaction_id,
            llm_provider=provider,
            llm_model=model,
            results=all_results,
            total_elapsed_ms=elapsed_ms,
        )

    @app.get(
        "/debug/graph",
        tags=["Debug"],
        dependencies=[Depends(verify_api_key)],
    )
    async def debug_graph():
        """Return the LangGraph pipeline structure for debugging."""
        return get_graph_visualization(
            provider=settings.llm_provider,
            model=settings.llm_model,
        )

    @app.get(
        "/api/v1/admin/kg/lookup",
        tags=["Admin"],
        dependencies=[Depends(verify_api_key)],
    )
    async def kg_lookup(code: str):
        """Look up a single ICD-10 code in the knowledge graph."""
        result = queries.get_code(code)
        if not result:
            raise HTTPException(status_code=404, detail=f"Code {code!r} not found")
        return result

    @app.post(
        "/api/v1/admin/kg/search",
        tags=["Admin"],
        dependencies=[Depends(verify_api_key)],
    )
    async def kg_search(keywords: list[str], chapter: str | None = None, limit: int = 15):
        """Search the knowledge graph by keywords."""
        return queries.search_by_keywords(keywords, chapter_letter=chapter, limit=limit)

    @app.get(
        "/api/v1/admin/kg/chapters",
        tags=["Admin"],
        dependencies=[Depends(verify_api_key)],
    )
    async def kg_chapters():
        """List all ICD-10 chapters."""
        return queries.list_chapters()

    app.state.limiter = limiter

    return app


app = create_app()
