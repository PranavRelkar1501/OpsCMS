"""Tests run against a real Postgres (full-text search, arrays and row locking
don't exist in SQLite). The schema comes from the Alembic migrations, so the
migrations are tested on every run too.

Locally: docker compose up -d db, then pytest. CI: a Postgres service container.
"""

import os
from collections.abc import AsyncIterator, Awaitable, Callable

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from cms.db import make_engine, make_sessionmaker
from cms.main import create_app
from cms.models import Role, User
from cms.security import hash_password
from cms.settings import Settings

DATABASE_URL = os.environ.get(
    "CMS_TEST_DATABASE_URL", "postgresql+asyncpg://cms:cms-dev-only@127.0.0.1:55432/cms_test"
)
PASSWORD = "correct-horse-battery"

Headers = dict[str, str]
MakeUser = Callable[[Role], Awaitable[tuple[User, Headers]]]


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(database_url=SecretStr(DATABASE_URL), jwt_secret=SecretStr("t" * 32))


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    config = Config("alembic.ini")
    config.attributes["database_url"] = DATABASE_URL
    config.attributes["configure_logger"] = False
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    engine = make_engine(DATABASE_URL)
    yield engine
    await engine.dispose()


@pytest.fixture
async def sessionmaker(engine: AsyncEngine) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield make_sessionmaker(engine)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE users, spaces, contents, content_revisions CASCADE"))


@pytest.fixture
async def client(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.state.sessionmaker = sessionmaker  # ASGITransport doesn't run the lifespan
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
def make_user(client: AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]) -> MakeUser:
    counter = 0

    async def make(role: Role) -> tuple[User, Headers]:
        nonlocal counter
        counter += 1
        user = User(
            email=f"{role}{counter}@example.com", password_hash=hash_password(PASSWORD), role=role
        )
        async with sessionmaker() as session:
            session.add(user)
            await session.commit()
        response = await client.post(
            "/api/v1/auth/token", data={"username": user.email, "password": PASSWORD}
        )
        assert response.status_code == 200, response.text
        return user, {"Authorization": f"Bearer {response.json()['access_token']}"}

    return make
