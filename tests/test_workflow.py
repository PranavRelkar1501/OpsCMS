"""The editorial rules, tested without a database."""

import uuid

import pytest

from cms import workflow
from cms.models import Content, Role, Status, User


def _user(role: Role) -> User:
    return User(id=uuid.uuid4(), email=f"{role}@x.io", password_hash="x", role=role, is_active=True)


def _content(author: User, status: Status) -> Content:
    return Content(id=uuid.uuid4(), author_id=author.id, status=status)


AUTHOR, OTHER_AUTHOR, EDITOR, VIEWER = (
    _user(Role.AUTHOR),
    _user(Role.AUTHOR),
    _user(Role.EDITOR),
    _user(Role.VIEWER),
)


@pytest.mark.parametrize(
    ("user", "status", "visible"),
    [
        (None, Status.PUBLISHED, True),
        (None, Status.DRAFT, False),
        (VIEWER, Status.IN_REVIEW, False),
        (AUTHOR, Status.DRAFT, True),  # own draft
        (OTHER_AUTHOR, Status.DRAFT, False),
        (EDITOR, Status.DRAFT, True),
    ],
)
def test_can_read(user: User | None, status: Status, visible: bool) -> None:
    assert workflow.can_read(user, _content(AUTHOR, status)) is visible


@pytest.mark.parametrize(
    ("user", "status", "allowed"),
    [
        (AUTHOR, Status.DRAFT, True),
        (AUTHOR, Status.IN_REVIEW, False),  # locked while under review
        (OTHER_AUTHOR, Status.DRAFT, False),
        (EDITOR, Status.PUBLISHED, True),
        (EDITOR, Status.ARCHIVED, False),
    ],
)
def test_can_edit(user: User, status: Status, allowed: bool) -> None:
    assert workflow.can_edit(user, _content(AUTHOR, status)) is allowed


@pytest.mark.parametrize(
    ("user", "start", "to", "allowed"),
    [
        (AUTHOR, Status.DRAFT, Status.IN_REVIEW, True),
        (OTHER_AUTHOR, Status.DRAFT, Status.IN_REVIEW, False),
        (AUTHOR, Status.IN_REVIEW, Status.DRAFT, True),  # withdraw
        (AUTHOR, Status.IN_REVIEW, Status.PUBLISHED, False),  # can't self-publish
        (EDITOR, Status.IN_REVIEW, Status.PUBLISHED, True),
        (EDITOR, Status.PUBLISHED, Status.ARCHIVED, True),
        (AUTHOR, Status.PUBLISHED, Status.ARCHIVED, False),
    ],
)
def test_can_transition(user: User, start: Status, to: Status, allowed: bool) -> None:
    assert workflow.can_transition(user, _content(AUTHOR, start), to) is allowed


def test_missing_transition_raises() -> None:
    with pytest.raises(workflow.TransitionError):
        workflow.can_transition(EDITOR, _content(AUTHOR, Status.DRAFT), Status.ARCHIVED)
