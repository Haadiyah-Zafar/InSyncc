"""ASGI factory: uvicorn app.main:create_app --factory --app-dir backend."""

import asyncio
import logging
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path

import anyio.to_thread
from agents.core.worker import Register, workflow_runtime
from agents.workflows import register_workflows
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from redis.asyncio import Redis
from starlette.exceptions import HTTPException

from app.api import classes, jobs, me, topics, yjs_proof
from app.api.health import router
from app.api.yjs_proof import CollaborationHub
from app.auth.tokens import TokenVerifier
from app.config import Settings, load_settings
from app.db.session import Database, create_database_engine
from app.errors import AppError, app_error, http_error, validation_error
from app.llm import build_llm_services
from app.logging import configure_logging
from app.middleware import RequestContextMiddleware
from app.services.readiness import Readiness
from app.services.yjs_control import ControlRegistry

logger = logging.getLogger("insync.lifecycle")


def create_app(
    settings: Settings | None = None,
    collaboration_store: Path | None = None,
    workflows: Register = register_workflows,
) -> FastAPI:
    settings = settings if settings is not None else load_settings()
    configure_logging()
    readiness = Readiness()
    # Database access (issue #16). The engine connects lazily, so this neither requires
    # nor proves a reachable database; readiness does not claim database health.
    database = (
        Database(create_database_engine(settings.database_url.get_secret_value()))
        if settings.database_url is not None
        else None
    )
    # Model gateway (issue #18). The route file is validated now; the provider is
    # contacted only when an agent first uses it. No key means LLM features are
    # unavailable, not that startup fails.
    llm = build_llm_services(settings)
    # Supabase Auth (issue #21): tokens are verified locally; signing keys are
    # fetched on first use and cached. Without a URL, signed-in endpoints answer
    # 503 auth_unavailable.
    auth = (
        TokenVerifier(settings.supabase_url, jwt_secret=settings.supabase_jwt_secret)
        if settings.supabase_url
        else None
    )
    collaboration = (
        CollaborationHub(store_path=collaboration_store)
        if collaboration_store is not None
        else CollaborationHub()
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Initialize future required integrations here before setting readiness.
        runtimes = ExitStack()
        worker_task = None
        if database is not None:
            # Workflows and the background worker (issues #17, #19). Nothing is
            # opened while no workflow is registered.
            app.state.workflows = runtimes.enter_context(
                workflow_runtime(database.engine.url, database.sessions, workflows)
            )
            if app.state.workflows is not None and settings.worker_enabled:
                # An AnyIO worker thread, so agents reach the model gateway on this
                # event loop (BaseAgent.call_async).
                worker_task = asyncio.create_task(
                    anyio.to_thread.run_sync(
                        app.state.workflows.worker.run_forever,
                        limiter=anyio.CapacityLimiter(1),
                    )
                )
        redis = None
        if settings.environment == "development":
            # Temporary control state lives in Redis (AGENTS.md). Nothing survives a restart, so it
            # starts empty.
            redis = Redis.from_url(settings.redis_url, decode_responses=True)
            collaboration.registry = ControlRegistry(redis)
            await collaboration.registry.reset()
        try:
            async with collaboration.server:
                readiness.started = True
                logger.info("application_started")
                try:
                    yield
                finally:
                    readiness.started = False
                    logger.info("application_stopped")
        finally:
            if worker_task is not None:
                # The worker stops after its current step and hands an unfinished
                # job back; the next worker continues it from its checkpoint.
                app.state.workflows.worker.stop()
                await worker_task
            runtimes.close()
            if redis is not None:
                await redis.aclose()
            if database is not None:
                database.dispose()
            await llm.aclose()
            if auth is not None:
                await auth.aclose()

    app = FastAPI(
        title="InSync API",
        version="0.0.0",
        lifespan=lifespan,
        debug=False,
        docs_url="/docs" if settings.environment == "development" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.environment == "development" else None,
    )
    app.state.readiness = readiness
    app.state.collaboration = collaboration
    app.state.database = database
    app.state.llm = llm
    app.state.auth = auth
    app.state.workflows = None
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(AppError, app_error)
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.include_router(router)
    app.include_router(me.router)
    app.include_router(classes.router)
    app.include_router(topics.router)
    app.include_router(jobs.router)
    if settings.environment == "development":
        # The #20 proof endpoints are development-only and are never mounted in test or production.
        app.include_router(yjs_proof.router)
    return app
