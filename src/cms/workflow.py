"""The editorial workflow: who may see, edit and move content between states.

Pure functions with no database or HTTP, so every rule is unit-tested
directly and the routers stay thin.

    draft ──▶ in_review ──▶ published ──▶ archived
      ▲  ◀──────┘  (withdraw/reject)│          │
      └───────────────────────────────┴──────────┘  (editor: back to draft)
"""

from cms.models import Content, Role, Status, User

# (from, to) -> minimum role. An author may also make the moves marked
# own=True on their own content.
_TRANSITIONS: dict[tuple[Status, Status], tuple[Role, bool]] = {
    (Status.DRAFT, Status.IN_REVIEW): (Role.EDITOR, True),
    (Status.IN_REVIEW, Status.DRAFT): (Role.EDITOR, True),
    (Status.IN_REVIEW, Status.PUBLISHED): (Role.EDITOR, False),
    (Status.DRAFT, Status.PUBLISHED): (Role.EDITOR, False),
    (Status.PUBLISHED, Status.ARCHIVED): (Role.EDITOR, False),
    (Status.PUBLISHED, Status.DRAFT): (Role.EDITOR, False),
    (Status.ARCHIVED, Status.DRAFT): (Role.EDITOR, False),
}


def _is_editor(user: User | None) -> bool:
    return user is not None and user.role.rank >= Role.EDITOR.rank


def _is_own(user: User | None, content: Content) -> bool:
    return user is not None and user.role.rank >= Role.AUTHOR.rank and user.id == content.author_id


def can_read(user: User | None, content: Content) -> bool:
    return content.status == Status.PUBLISHED or _is_editor(user) or _is_own(user, content)


def can_edit(user: User, content: Content) -> bool:
    if content.status == Status.ARCHIVED:
        return False
    return _is_editor(user) or (_is_own(user, content) and content.status == Status.DRAFT)


class TransitionError(Exception):
    """Raised for a move the state machine doesn't have."""


def can_transition(user: User, content: Content, to: Status) -> bool:
    """True if allowed; raises TransitionError if the move doesn't exist at all."""
    rule = _TRANSITIONS.get((content.status, to))
    if rule is None:
        raise TransitionError(f"Cannot move from {content.status} to {to}")
    minimum, own_allowed = rule
    return user.role.rank >= minimum.rank or (own_allowed and _is_own(user, content))
