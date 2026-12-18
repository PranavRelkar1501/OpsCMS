"""Spaces and their content: create, list/search, edit with history, workflow moves."""

import base64
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Select, func, or_, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from cms import workflow
from cms.deps import CurrentUser, OptionalUser, SessionDep, require_role
from cms.models import Content, ContentRevision, Role, Space, Status, User
from cms.schemas import (
    ContentCreate,
    ContentOut,
    ContentPage,
    ContentUpdate,
    RevisionOut,
    SpaceCreate,
    SpaceOut,
    Transition,
)

router = APIRouter(prefix="/api/v1/spaces", tags=["spaces & content"])
Admin = Annotated[User, Depends(require_role(Role.ADMIN))]
Author = Annotated[User, Depends(require_role(Role.AUTHOR))]


# ---- spaces -----------------------------------------------------------------


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_space(body: SpaceCreate, session: SessionDep, _: Admin) -> SpaceOut:
    space = Space(key=body.key, name=body.name, description=body.description)
    session.add(space)
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Space '{body.key}' already exists"
        ) from None
    return SpaceOut.model_validate(space)


@router.get("")
async def list_spaces(session: SessionDep) -> list[SpaceOut]:
    spaces = await session.scalars(select(Space).order_by(Space.key))
    return [SpaceOut.model_validate(s) for s in spaces]


async def _space(session: SessionDep, key: str) -> Space:
    space = await session.scalar(select(Space).where(Space.key == key))
    if space is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No space '{key}'")
    return space


async def _content(session: SessionDep, key: str, slug: str, user: User | None) -> Content:
    space = await _space(session, key)
    content = await session.scalar(
        select(Content).where(Content.space_id == space.id, Content.slug == slug)
    )
    # 404, not 403, for content the caller can't see: don't confirm that a draft exists.
    if content is None or not workflow.can_read(user, content):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No content '{slug}' in '{key}'")
    return content


# ---- content ----------------------------------------------------------------


@router.post("/{key}/content", status_code=status.HTTP_201_CREATED)
async def create_content(
    key: str, body: ContentCreate, session: SessionDep, user: Author
) -> ContentOut:
    space = await _space(session, key)
    content = Content(
        space_id=space.id,
        slug=body.slug,
        title=body.title,
        body=body.body,
        type=body.type,
        tags=body.tags,
        author_id=user.id,
    )
    session.add(content)
    try:
        await session.flush()  # assigns version 1
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Slug '{body.slug}' is taken") from None
    session.add(_revision(content, user))
    await session.commit()
    return ContentOut.model_validate(content)


def _visible_to(user: User | None) -> Select[Content]:
    query = select(Content)
    if user is None:
        return query.where(Content.status == Status.PUBLISHED)
    if user.role.rank >= Role.EDITOR.rank:
        return query
    return query.where(or_(Content.status == Status.PUBLISHED, Content.author_id == user.id))


def _encode_cursor(content: Content) -> str:
    raw = f"{content.created_at.isoformat()}|{content.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        created, id_ = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return datetime.fromisoformat(created).astimezone(UTC), uuid.UUID(id_)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid cursor") from None


@router.get("/{key}/content")
async def list_content(
    key: str,
    session: SessionDep,
    user: OptionalUser,
    q: Annotated[str | None, Query(max_length=200, description="Full-text search")] = None,
    tag: Annotated[str | None, Query(max_length=64)] = None,
    status_: Annotated[Status | None, Query(alias="status")] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ContentPage:
    """Newest first. Keyset pagination: pass `next_cursor` back to get the next page."""
    space = await _space(session, key)
    query = _visible_to(user).where(Content.space_id == space.id)
    if q:
        query = query.where(Content.search.op("@@")(func.websearch_to_tsquery("english", q)))
    if tag:
        query = query.where(Content.tags.contains([tag]))
    if status_:
        query = query.where(Content.status == status_)
    if cursor:
        query = query.where(tuple_(Content.created_at, Content.id) < _decode_cursor(cursor))
    # Fetch one extra row to know whether another page exists.
    query = query.order_by(Content.created_at.desc(), Content.id.desc()).limit(limit + 1)
    rows = list(await session.scalars(query))
    page, more = rows[:limit], len(rows) > limit
    return ContentPage(
        items=[ContentOut.model_validate(c) for c in page],
        next_cursor=_encode_cursor(page[-1]) if more else None,
    )


@router.get("/{key}/content/{slug}")
async def get_content(key: str, slug: str, session: SessionDep, user: OptionalUser) -> ContentOut:
    return ContentOut.model_validate(await _content(session, key, slug, user))


@router.patch("/{key}/content/{slug}")
async def update_content(
    key: str, slug: str, body: ContentUpdate, session: SessionDep, user: CurrentUser
) -> ContentOut:
    content = await _content(session, key, slug, user)
    if not workflow.can_edit(user, content):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can't edit this content")
    if body.version != content.version:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Edit conflict: you sent version {body.version}, current is {content.version}",
        )
    for field in ("title", "body", "tags"):
        value = getattr(body, field)
        if value is not None:
            setattr(content, field, value)
    await _save_with_revision(session, content, user)
    return ContentOut.model_validate(content)


@router.post("/{key}/content/{slug}/transitions")
async def transition(
    key: str, slug: str, body: Transition, session: SessionDep, user: CurrentUser
) -> ContentOut:
    content = await _content(session, key, slug, user)
    try:
        allowed = workflow.can_transition(user, content, body.to)
    except workflow.TransitionError as err:
        raise HTTPException(status.HTTP_409_CONFLICT, str(err)) from None
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"You can't move this to {body.to}")
    content.status = body.to
    if body.to == Status.PUBLISHED:
        content.published_at = datetime.now(UTC)
    await _save_with_revision(session, content, user)
    return ContentOut.model_validate(content)


@router.get("/{key}/content/{slug}/revisions")
async def list_revisions(
    key: str, slug: str, session: SessionDep, user: CurrentUser
) -> list[RevisionOut]:
    content = await _content(session, key, slug, user)
    revisions = await session.scalars(
        select(ContentRevision)
        .where(ContentRevision.content_id == content.id)
        .order_by(ContentRevision.version.desc())
    )
    return [RevisionOut.model_validate(r) for r in revisions]


def _revision(content: Content, user: User) -> ContentRevision:
    return ContentRevision(
        content_id=content.id,
        version=content.version,
        title=content.title,
        body=content.body,
        edited_by=user.id,
    )


async def _save_with_revision(session: SessionDep, content: Content, user: User) -> None:
    try:
        # The UPDATE carries "WHERE version = <the one we loaded>", so a write
        # that landed between our read and this flush is detected, not lost.
        await session.flush()
    except StaleDataError:
        await session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Edit conflict: content changed, reload it"
        ) from None
    session.add(_revision(content, user))
    await session.commit()
    await session.refresh(content)  # server-set updated_at
