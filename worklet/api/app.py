"""FastAPI application factory for Worklet."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from worklet import __version__ as WORKLET_VERSION
from worklet.api.routes import (
    chains,
    context,
    gallery,
    models,
    packages,
    runs,
    system,
    trust,
    workflows,
    workspaces,
)
from worklet.database import init_db, session_scope
from worklet.engine.demo_setup import ensure_demo_datasets
from worklet.engine.gallery import ensure_offline_registry
from worklet.engine.templates import seed_defaults


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with session_scope() as db:
        seed_defaults(db)
        ensure_demo_datasets(db)
        ensure_offline_registry(db)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Worklet API",
        description=(
            "Worklet — Intelligent Workflows, Made Portable. "
            "Secure, previewable, reversible AI-assisted workflow execution engine."
        ),
        version=WORKLET_VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(system.router)
    app.include_router(workflows.router)
    app.include_router(workspaces.router)
    app.include_router(runs.router)
    app.include_router(packages.router)
    app.include_router(trust.router)
    app.include_router(models.router)
    app.include_router(context.router)
    app.include_router(gallery.router)
    app.include_router(chains.router)

    return app


app = create_app()
