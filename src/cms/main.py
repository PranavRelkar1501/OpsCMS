"""App factory: `uvicorn cms.main:app` in production, create_app(settings) in tests."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from cms.api import auth_users, content
from cms.db import make_engine, make_sessionmaker
from cms.deps import SessionDep
from cms.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url.get_secret_value())
        app.state.sessionmaker = make_sessionmaker(engine)
        yield
        await engine.dispose()

    app = FastAPI(title="PVR CMS", version="0.1.0", lifespan=lifespan)
    app.dependency_overrides[get_settings] = lambda: settings
    app.include_router(auth_users.router)
    app.include_router(content.router)

    @app.get("/healthz", tags=["ops"])
    async def liveness() -> dict[str, str]:
        """The process is up. Doesn't touch the database, so a DB outage won't restart us."""
        return {"status": "ok"}

    @app.get("/readyz", tags=["ops"])
    async def readiness(session: SessionDep) -> dict[str, str]:
        """Ready for traffic: the database answers."""
        try:
            await session.execute(text("SELECT 1"))
        except (OSError, SQLAlchemyError):
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable"
            ) from None
        return {"status": "ready"}

    return app


def app() -> FastAPI:
    """Factory for `uvicorn --factory cms.main:app`: settings are read at startup, not import."""
    return create_app()
