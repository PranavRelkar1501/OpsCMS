"""Database tables, as SQLAlchemy 2.0 typed ORM classes.

The schema itself is owned by the Alembic migrations in migrations/; these
classes must match them (CI runs `alembic check` to catch drift).
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Computed,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Role(enum.StrEnum):
    VIEWER = "viewer"
    AUTHOR = "author"
    EDITOR = "editor"
    ADMIN = "admin"

    @property
    def rank(self) -> int:
        return list(Role).index(self)


class Status(enum.StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class ContentType(enum.StrEnum):
    ARTICLE = "article"
    RUNBOOK = "runbook"
    INCIDENT_REPORT = "incident_report"
    ADR = "adr"
    NOTE = "note"


def _enum(cls: type[enum.StrEnum], name: str) -> Enum:
    # Stored as VARCHAR + CHECK constraint, not a native Postgres ENUM type:
    # adding a value later is a simple migration instead of ALTER TYPE.
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda e: [m.value for m in e],
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role, "role"))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = _created_at()


class Space(Base):
    """One per project (aegisscale, documind, opsagent): one CMS, content kept apart."""

    __tablename__ = "spaces"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created_at()


SEARCH_EXPRESSION = (
    "setweight(to_tsvector('english'::regconfig, (coalesce(title, ''))::text), 'A'::\"char\") || "
    "setweight(to_tsvector('english'::regconfig, coalesce(body, '')), 'B'::\"char\")"
)


class Content(Base):
    __tablename__ = "contents"
    __table_args__ = (
        UniqueConstraint("space_id", "slug", name="uq_contents_space_slug"),
        Index("ix_contents_search", "search", postgresql_using="gin"),
        Index("ix_contents_tags", "tags", postgresql_using="gin"),
        Index("ix_contents_space_created", "space_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, default=uuid.uuid4)
    space_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("spaces.id", ondelete="CASCADE"))
    slug: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    type: Mapped[ContentType] = mapped_column(_enum(ContentType, "content_type"))
    status: Mapped[Status] = mapped_column(_enum(Status, "status"), default=Status.DRAFT)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # Optimistic locking: every write bumps it, and a writer must send the
    # version it read, so two editors can't silently overwrite each other.
    version: Mapped[int] = mapped_column(Integer, default=1)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    # Full-text search vector, kept up to date by Postgres itself (title weighs more).
    search: Mapped[str] = mapped_column(
        TSVECTOR, Computed(SEARCH_EXPRESSION, persisted=True), deferred=True
    )

    # SQLAlchemy bumps `version` on every UPDATE and adds "WHERE version = ?".
    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class ContentRevision(Base):
    """Append-only history: one row per saved version of a content item."""

    __tablename__ = "content_revisions"
    __table_args__ = (
        UniqueConstraint("content_id", "version", name="uq_revisions_content_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, default=uuid.uuid4)
    content_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contents.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    edited_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()
