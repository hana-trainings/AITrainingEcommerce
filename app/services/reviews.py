"""Course reviews: Thumbs Up / Thumbs Down votes (doc 01 epic E8, pick U3-17).

US-801  A buyer gives one vote per course; clicking the same thumb again removes it.
US-802  Everyone sees the totals per course.
US-803  No free text and no voter names: a review is only "up" or "down".

Who may vote is decided by the DATABASE (migration 0035): the security rules on
course_reviews allow a vote only for a course in one of your `confirmed` orders.
The checks in this file give friendly messages; the database is the real guard.
"""

from collections.abc import Iterable

import streamlit as st

from app.models.domain import VOTES, ActionResult, ReviewCounts, Vote
from app.services import auth
from app.services.supabase_client import get_client
from app.utils.log import get_logger

logger = get_logger(__name__)

# Totals are public and the same for everyone, so they may be shared for a short time
# (NFR-PERF-03). A user's OWN vote is never cached.
CACHE_SECONDS = 60

VOTE_LABELS: dict[Vote, str] = {"up": "Thumbs Up", "down": "Thumbs Down"}

NOT_SIGNED_IN = "Sign in and purchase this course to rate it."
NOT_PURCHASED = "Purchase this course to rate it."
INVALID_VOTE = "Please choose Thumbs Up or Thumbs Down."
SAVE_ERROR = "We could not save your rating. Please try again."

# Postgres error codes we expect (the Supabase client puts them on error.code).
_UNIQUE_VIOLATION = "23505"  # a vote for this course already exists (e.g. a double click)
_RLS_VIOLATION = "42501"  # the security rule refused the row (course not bought)


def _error_code(error: Exception) -> str:
    return str(getattr(error, "code", "") or "")


def _empty_counts() -> ReviewCounts:
    return ReviewCounts(up=0, down=0)


# ---------------------------------------------------------------- public totals (US-802)
@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def _load_counts(course_ids: tuple[int, ...]) -> dict[int, ReviewCounts]:
    """Ask the database for the totals of these courses (one call for a whole page)."""
    rows = (
        get_client().rpc("course_review_counts", {"p_course_ids": list(course_ids)}).execute().data
        or []
    )
    return {
        int(row["course_id"]): ReviewCounts(
            up=int(row.get("up_count") or 0), down=int(row.get("down_count") or 0)
        )
        for row in rows
    }


def get_course_review_counts(course_ids: Iterable[int]) -> dict[int, ReviewCounts]:
    """Return {course_id: {"up": n, "down": n}} for every id asked for. Story US-802 (U3-17).

    Courses with no votes get {"up": 0, "down": 0}.
    If the database can't be reached, returns {} so the page simply hides the counts
    instead of showing wrong zeros.
    """
    # Sorted and without duplicates, so the same set of courses reuses the same cache entry.
    unique_ids = tuple(sorted({int(course_id) for course_id in course_ids}))
    if not unique_ids:
        return {}
    try:
        loaded = _load_counts(unique_ids)
    except Exception as error:  # counts are "nice to have": never break the page for them
        logger.warning("course_review_counts failed: %s", type(error).__name__)
        return {}
    return {course_id: loaded.get(course_id, _empty_counts()) for course_id in unique_ids}


# ---------------------------------------------------------------- the current user's vote
def has_purchased_course(course_id: int) -> bool:
    """True if the signed-in user has a `confirmed` order containing this course.

    Guests: False. Uses the same database function as the security rule (owns_course),
    so the page and the database always agree. Story US-801 AC1 (U3-17).
    """
    if auth.current_user() is None:
        return False
    try:
        response = get_client().rpc("owns_course", {"p_course_id": int(course_id)}).execute()
    except Exception as error:
        logger.warning("owns_course failed: course_id=%s %s", course_id, type(error).__name__)
        return False  # safe default: show read-only counts
    return bool(response.data)


def _read_my_vote(user_id: str, course_id: int) -> Vote | None:
    """Read the user's vote row (raises on database errors; callers decide what to do)."""
    rows = (
        get_client()
        .table("course_reviews")
        .select("vote")
        .eq("user_id", user_id)
        .eq("course_id", int(course_id))
        .limit(1)
        .execute()
        .data
        or []
    )
    vote = rows[0].get("vote") if rows else None
    return vote if vote in VOTES else None


def get_user_vote(course_id: int) -> Vote | None:
    """Return "up", "down", or None (guest or no vote yet). Story US-801 AC4 (U3-17).

    The security rule lets each user read only their OWN vote (US-803 AC2).
    """
    user = auth.current_user()
    if user is None:
        return None
    try:
        return _read_my_vote(user.id, course_id)
    except Exception as error:
        logger.warning("get_user_vote failed: course_id=%s %s", course_id, type(error).__name__)
        return None


# ---------------------------------------------------------------- voting (US-801)
def submit_course_vote(course_id: int, vote: str) -> ActionResult:
    """Save, change or remove the signed-in user's vote. Story US-801 (U3-17).

    - No vote yet          -> the vote is saved.
    - The other vote saved -> it is changed (e.g. Thumbs Up becomes Thumbs Down).
    - The same vote saved  -> it is removed (clicking the selected thumb toggles it off).

    data["vote"] is the vote now saved ("up" / "down"), or None when it was removed.
    Never raises: problems come back as ok=False with a friendly message.
    """
    if vote not in VOTES:
        return ActionResult(ok=False, message=INVALID_VOTE)
    user = auth.current_user()
    if user is None:
        return ActionResult(ok=False, message=NOT_SIGNED_IN)
    # A friendly early answer. The database checks this again (it is the real guard).
    if not has_purchased_course(course_id):
        return ActionResult(ok=False, message=NOT_PURCHASED)

    try:
        result = _apply_vote(user.id, int(course_id), vote)  # type: ignore[arg-type]
    except Exception as error:
        if _error_code(error) == _RLS_VIOLATION:
            return ActionResult(ok=False, message=NOT_PURCHASED)
        logger.warning(
            "submit_course_vote failed: course_id=%s %s", course_id, type(error).__name__
        )
        return ActionResult(ok=False, message=SAVE_ERROR)

    if result.ok:
        _load_counts.clear()  # the voter sees the new totals at once (US-802 AC5)
    return result


def _apply_vote(user_id: str, course_id: int, vote: Vote) -> ActionResult:
    """Decide between insert, update and delete, and do it."""
    current = _read_my_vote(user_id, course_id)
    if current == vote:
        get_client().table("course_reviews").delete().eq("user_id", user_id).eq(
            "course_id", course_id
        ).execute()
        return ActionResult(ok=True, message="Your rating was removed.", data={"vote": None})
    if current is not None:
        return _change_vote(user_id, course_id, vote)
    try:
        get_client().table("course_reviews").insert(
            {"user_id": user_id, "course_id": course_id, "vote": vote}
        ).execute()
    except Exception as error:
        # A vote appeared between our read and our insert (e.g. a double click):
        # the unique rule stopped a second row, so change the existing one instead.
        if _error_code(error) == _UNIQUE_VIOLATION:
            return _change_vote(user_id, course_id, vote)
        raise
    return ActionResult(
        ok=True,
        message=f"Thanks! You gave this course a {VOTE_LABELS[vote]}.",
        data={"vote": vote},
    )


def _change_vote(user_id: str, course_id: int, vote: Vote) -> ActionResult:
    """Update the existing vote. Only the vote column may change (migration 0035)."""
    response = (
        get_client()
        .table("course_reviews")
        .update({"vote": vote})
        .eq("user_id", user_id)
        .eq("course_id", course_id)
        .execute()
    )
    if not response.data:
        # The security rule silently skipped the row (no longer owned), or it was just deleted.
        return ActionResult(ok=False, message=SAVE_ERROR)
    return ActionResult(
        ok=True,
        message=f"You changed your rating to {VOTE_LABELS[vote]}.",
        data={"vote": vote},
    )
