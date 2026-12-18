"""Request and response bodies. Kept apart from the ORM models so the API
contract doesn't change by accident when a table does (and password hashes
can never leak into a response)."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from cms.models import ContentType, Role, Status

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=200)]
Tag = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=64)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 (OAuth2 token type, not a secret)


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    role: Role = Role.AUTHOR


class UserOut(_Out):
    id: uuid.UUID
    email: str
    role: Role
    is_active: bool
    created_at: datetime


class SpaceCreate(BaseModel):
    key: Slug = Field(max_length=64)
    name: str = Field(min_length=1, max_length=200)
    description: str = ""


class SpaceOut(_Out):
    id: uuid.UUID
    key: str
    name: str
    description: str
    created_at: datetime


class ContentCreate(BaseModel):
    slug: Slug
    title: str = Field(min_length=1, max_length=300)
    body: str = ""
    type: ContentType = ContentType.ARTICLE
    tags: list[Tag] = Field(default_factory=list, max_length=20)


class ContentUpdate(BaseModel):
    # The version the client read; a stale one is refused with 409.
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = None
    tags: list[Tag] | None = Field(default=None, max_length=20)


class Transition(BaseModel):
    to: Status


class ContentOut(_Out):
    id: uuid.UUID
    slug: str
    title: str
    body: str
    type: ContentType
    status: Status
    tags: list[str]
    author_id: uuid.UUID
    version: int
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ContentPage(BaseModel):
    items: list[ContentOut]
    # Opaque cursor for the next page; None on the last page.
    next_cursor: str | None


class RevisionOut(_Out):
    version: int
    title: str
    body: str
    edited_by: uuid.UUID
    created_at: datetime
