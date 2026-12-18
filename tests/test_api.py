"""End-to-end API behaviour against a real database."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm.exc import StaleDataError

from cms.models import Content, Role, User
from tests.conftest import PASSWORD, Headers, MakeUser

SPACE = "/api/v1/spaces/aegisscale/content"


@pytest.fixture
async def admin(make_user: MakeUser, client: AsyncClient) -> Headers:
    _, headers = await make_user(Role.ADMIN)
    response = await client.post(
        "/api/v1/spaces", json={"key": "aegisscale", "name": "AegisScale"}, headers=headers
    )
    assert response.status_code == 201
    return headers


async def _create(
    client: AsyncClient, headers: Headers, slug: str, **extra: object
) -> dict[str, object]:
    body = {"slug": slug, "title": f"Title {slug}", "body": "text", **extra}
    response = await client.post(SPACE, json=body, headers=headers)
    assert response.status_code == 201, response.text
    result: dict[str, object] = response.json()
    return result


async def test_health(client: AsyncClient) -> None:
    assert (await client.get("/healthz")).json() == {"status": "ok"}
    assert (await client.get("/readyz")).json() == {"status": "ready"}


async def test_login_failures_look_the_same(client: AsyncClient, make_user: MakeUser) -> None:
    user, _ = await make_user(Role.AUTHOR)
    wrong_password = await client.post(
        "/api/v1/auth/token", data={"username": user.email, "password": "nope-nope-nope"}
    )
    no_such_user = await client.post(
        "/api/v1/auth/token", data={"username": "ghost@example.com", "password": PASSWORD}
    )
    assert wrong_password.status_code == no_such_user.status_code == 401
    assert wrong_password.json() == no_such_user.json()


async def test_only_admins_manage_users(client: AsyncClient, make_user: MakeUser) -> None:
    new = {"email": "new@example.com", "password": "a-long-password", "role": "author"}
    _, author = await make_user(Role.AUTHOR)
    _, admin = await make_user(Role.ADMIN)
    assert (await client.post("/api/v1/users", json=new)).status_code == 401
    assert (await client.post("/api/v1/users", json=new, headers=author)).status_code == 403
    assert (await client.post("/api/v1/users", json=new, headers=admin)).status_code == 201
    assert (await client.post("/api/v1/users", json=new, headers=admin)).status_code == 409


async def test_deactivated_user_is_locked_out_at_once(
    client: AsyncClient, make_user: MakeUser, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    user, headers = await make_user(Role.AUTHOR)
    assert (await client.get("/api/v1/users/me", headers=headers)).status_code == 200
    async with sessionmaker() as session:
        stored = await session.get(User, user.id)
        assert stored is not None
        stored.is_active = False
        await session.commit()
    # The token is still unexpired, but the user is loaded on every request.
    assert (await client.get("/api/v1/users/me", headers=headers)).status_code == 401


async def test_publishing_workflow(
    client: AsyncClient, admin: Headers, make_user: MakeUser
) -> None:
    _, author = await make_user(Role.AUTHOR)
    _, editor = await make_user(Role.EDITOR)
    await _create(client, author, "scale-out-runbook", type="runbook")
    url = f"{SPACE}/scale-out-runbook"

    assert (await client.get(url)).status_code == 404  # drafts are invisible to the public
    moves = f"{url}/transitions"
    assert (await client.post(moves, json={"to": "in_review"}, headers=author)).status_code == 200
    assert (await client.post(moves, json={"to": "published"}, headers=author)).status_code == 403
    published = await client.post(moves, json={"to": "published"}, headers=editor)
    assert published.status_code == 200
    assert published.json()["published_at"] is not None

    public = await client.get(url)
    assert public.status_code == 200
    assert public.json()["status"] == "published"
    bad_move = await client.post(moves, json={"to": "in_review"}, headers=editor)
    assert bad_move.status_code == 409


async def test_stale_version_is_refused_and_history_kept(
    client: AsyncClient, admin: Headers
) -> None:
    await _create(client, admin, "notes")
    url = f"{SPACE}/notes"
    first = await client.patch(url, json={"version": 1, "body": "edit one"}, headers=admin)
    assert first.status_code == 200
    assert first.json()["version"] == 2
    # A second editor still holding version 1 must not overwrite edit one.
    stale = await client.patch(url, json={"version": 1, "body": "edit two"}, headers=admin)
    assert stale.status_code == 409

    revisions = (await client.get(f"{url}/revisions", headers=admin)).json()
    assert [r["version"] for r in revisions] == [2, 1]
    assert revisions[0]["body"] == "edit one"


async def test_concurrent_write_is_detected_by_the_database(
    admin: Headers, client: AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """Both writers read version 1; the UPDATE ... WHERE version = 1 of the second matches no row."""
    await _create(client, admin, "race")
    async with sessionmaker() as one, sessionmaker() as two:
        query = select(Content).where(Content.slug == "race")
        a, b = await one.scalar(query), await two.scalar(query)
        assert a is not None
        assert b is not None
        a.title, b.title = "writer one", "writer two"
        await one.commit()
        with pytest.raises(StaleDataError):
            await two.commit()


async def test_duplicate_slug(client: AsyncClient, admin: Headers) -> None:
    await _create(client, admin, "same")
    response = await client.post(SPACE, json={"slug": "same", "title": "x"}, headers=admin)
    assert response.status_code == 409


async def test_search_and_tags(client: AsyncClient, admin: Headers) -> None:
    await _create(client, admin, "kafka", title="Redpanda consumer lag", tags=["streaming"])
    await _create(client, admin, "pg", title="Postgres vacuum", tags=["database"])

    found = (await client.get(SPACE, params={"q": "consumer lag"}, headers=admin)).json()
    assert [c["slug"] for c in found["items"]] == ["kafka"]
    tagged = (await client.get(SPACE, params={"tag": "database"}, headers=admin)).json()
    assert [c["slug"] for c in tagged["items"]] == ["pg"]


async def test_cursor_pagination_walks_every_item_once(client: AsyncClient, admin: Headers) -> None:
    for i in range(5):
        await _create(client, admin, f"item-{i}")
    seen: list[str] = []
    cursor = None
    while True:
        params: dict[str, str | int] = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        page = (await client.get(SPACE, params=params, headers=admin)).json()
        seen += [c["slug"] for c in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == [f"item-{i}" for i in reversed(range(5))]


async def test_bad_cursor_is_a_client_error(client: AsyncClient, admin: Headers) -> None:
    response = await client.get(SPACE, params={"cursor": "garbage"})
    assert response.status_code == 422
