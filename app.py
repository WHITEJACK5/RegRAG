"""D19 web service for RegRAG.

Endpoints:
- GET  /            one static page; the disclaimer is injected server-side.
- GET  /healthz     process state for a smoke check.
- POST /ask         JSON answer, including refusals and errors.
- POST /ask/stream  SSE stage events, then one validated final payload.

There are no tools and no agent loop in the answer path. The only model call
is the pipeline's single structured generation (plus at most one repair).
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import math
import os
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool

from regrag.generate.client import MODEL_NAME, make_client
from regrag.ingest.blocks import load_blocks, load_source_status
from regrag.pipeline import answer_question
from regrag.retrieve.retriever import HybridRetriever
from regrag.serve.limits import (
    CircuitBreaker,
    DailyBudget,
    SlidingWindowLimiter,
    TtlCache,
)
from regrag.serve.service import (
    DISCLAIMER,
    AnswerService,
    ServiceError,
    corpus_fingerprint,
)

load_dotenv()

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
log = logging.getLogger("regrag.app")


@dataclass(frozen=True)
class Settings:
    model: str = MODEL_NAME
    rate_limit_per_minute: int = 6
    daily_budget: int = 50
    cache_entries: int = 128
    cache_ttl_seconds: float = 3600.0
    generation_timeout_ms: int = 120_000
    request_timeout_seconds: float = 180.0
    breaker_failures: int = 3
    breaker_cooldown_seconds: float = 120.0

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            model=os.environ.get("REGRAG_MODEL", MODEL_NAME),
            rate_limit_per_minute=int(
                os.environ.get("REGRAG_RATE_LIMIT_PER_MINUTE", "6")
            ),
            daily_budget=int(os.environ.get("REGRAG_DAILY_BUDGET", "50")),
            cache_entries=int(os.environ.get("REGRAG_CACHE_ENTRIES", "128")),
            cache_ttl_seconds=float(
                os.environ.get("REGRAG_CACHE_TTL_SECONDS", "3600")
            ),
            generation_timeout_ms=int(
                os.environ.get("REGRAG_GENERATION_TIMEOUT_MS", "120000")
            ),
            request_timeout_seconds=float(
                os.environ.get("REGRAG_REQUEST_TIMEOUT_SECONDS", "180")
            ),
            breaker_failures=int(
                os.environ.get("REGRAG_BREAKER_FAILURES", "3")
            ),
            breaker_cooldown_seconds=float(
                os.environ.get("REGRAG_BREAKER_COOLDOWN_SECONDS", "120")
            ),
        )


def build_service(settings: Settings) -> AnswerService:
    retriever = HybridRetriever.load()
    client = make_client(
        timeout_ms=settings.generation_timeout_ms, attempts=1
    )
    blocks = load_blocks()
    status = load_source_status()

    def answer_fn(question: str, on_stage=None):
        return answer_question(
            question,
            retriever=retriever,
            client=client,
            block_map=blocks,
            model=settings.model,
            source_status=status,
            on_stage=on_stage,
        )

    return AnswerService(
        answer_fn,
        model=settings.model,
        fingerprint=corpus_fingerprint(ROOT),
        cache=TtlCache(
            settings.cache_entries, settings.cache_ttl_seconds
        ),
        breaker=CircuitBreaker(
            settings.breaker_failures,
            settings.breaker_cooldown_seconds,
        ),
        budget=DailyBudget(settings.daily_budget),
        timeout_seconds=settings.request_timeout_seconds,
    )


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=1000)

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value


def _error_payload(
    code: str,
    message: str,
    retry_after: float | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "disclaimer": DISCLAIMER,
        "error": {"code": code, "message": message},
    }
    if retry_after is not None:
        payload["retry_after"] = round(retry_after, 1)
    return payload


def _service_error_response(exc: ServiceError) -> JSONResponse:
    response = JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(
            exc.code,
            exc.public_message,
            exc.retry_after or None,
        ),
    )
    if exc.retry_after > 0:
        response.headers["Retry-After"] = str(
            max(1, math.ceil(exc.retry_after))
        )
    response.headers["Cache-Control"] = "no-store"
    return response


def _rate_limit_response(request: Request) -> JSONResponse | None:
    limiter: SlidingWindowLimiter = request.app.state.limiter
    client = request.client
    key = client.host if client is not None else "unknown"
    allowed, retry_after = limiter.check(key)
    if allowed:
        return None
    response = JSONResponse(
        status_code=429,
        content=_error_payload(
            "rate_limited",
            "Too many requests. Wait before asking again.",
            retry_after,
        ),
    )
    response.headers["Retry-After"] = str(
        max(1, math.ceil(retry_after))
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def _sse(event: str, data: dict[str, object]) -> str:
    return (
        f"event: {event}\n"
        f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
    )


def create_app(
    *,
    service: AnswerService | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if application.state.service is None:
            application.state.service = build_service(settings)
        try:
            yield
        finally:
            current = application.state.service
            close = getattr(current, "close", None)
            if callable(close):
                close()

    application = FastAPI(
        title="RegRAG",
        version="1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.state.settings = settings
    application.state.service = service
    application.state.limiter = SlidingWindowLimiter(
        settings.rate_limit_per_minute, 60.0
    )

    if STATIC.is_dir():
        application.mount(
            "/static", StaticFiles(directory=STATIC), name="static"
        )

    @application.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=()"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self' data:; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
        return response

    @application.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                "invalid_request",
                "question must be between 1 and 1000 characters and not blank",
            ),
        )

    @application.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled request error")
        return JSONResponse(
            status_code=500,
            content=_error_payload(
                "internal_error",
                "The service failed while building the answer.",
            ),
        )

    @application.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        template = (STATIC / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(
            template.replace("{{DISCLAIMER}}", html.escape(DISCLAIMER))
        )

    @application.get("/healthz")
    def health(request: Request) -> dict[str, object]:
        current = request.app.state.service
        return {
            "status": "ok",
            "disclaimer": DISCLAIMER,
            "model": settings.model,
            "breaker": getattr(current, "breaker_state", "unknown"),
            "cache_entries": getattr(current, "cache_entries", 0),
            "budget_remaining": getattr(current, "budget_remaining", 0),
        }

    @application.post("/ask")
    async def ask(body: AskRequest, request: Request):
        limited = _rate_limit_response(request)
        if limited is not None:
            return limited

        current = request.app.state.service
        if current is None:
            return _service_error_response(ServiceError())

        try:
            result = await run_in_threadpool(
                current.ask, body.question
            )
        except ServiceError as exc:
            return _service_error_response(exc)

        response = JSONResponse(result.to_payload())
        response.headers["Cache-Control"] = "no-store"
        return response

    @application.post("/ask/stream")
    async def ask_stream(body: AskRequest, request: Request):
        limited = _rate_limit_response(request)
        if limited is not None:
            return limited

        current = request.app.state.service
        if current is None:
            return _service_error_response(ServiceError())

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()

        def on_stage(stage: str) -> None:
            loop.call_soon_threadsafe(
                queue.put_nowait, ("stage", stage)
            )

        async def produce() -> None:
            try:
                result = await run_in_threadpool(
                    current.ask, body.question, on_stage
                )
            except ServiceError as exc:
                await queue.put(("error", exc))
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("stream worker failed")
                await queue.put(("error", ServiceError()))
            else:
                await queue.put(("final", result))

        task = asyncio.create_task(produce())

        async def events() -> AsyncIterator[str]:
            try:
                while True:
                    kind, value = await queue.get()
                    if kind == "stage":
                        yield _sse("stage", {"stage": str(value)})
                    elif kind == "final":
                        yield _sse("final", value.to_payload())
                        break
                    else:
                        error: ServiceError = value
                        yield _sse(
                            "error",
                            _error_payload(
                                error.code,
                                error.public_message,
                                error.retry_after or None,
                            ),
                        )
                        break
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
            },
        )

    return application


app = create_app()