"""Thumbs Up / Thumbs Down counts and buttons (doc 01 epic E8, pick U1-22).

review_counts()  A one-line summary for course cards: "12 up · 3 down".
review_panel()   The "Learner ratings" box on the course detail page: counts for
                 everyone, plus two thumb buttons for people who bought the course.

This file only DRAWS. Deciding who may vote and saving the vote is done by the page
through app/services/reviews.py (and, finally, by the database security rules).
Counts always use words as well as icons, so they make sense to a screen reader and
never rely on color alone (doc 02 section 8, NFR-UX).
"""

import streamlit as st

from app.models.domain import VOTES, ReviewCounts, Vote

_ICONS: dict[Vote, str] = {"up": ":material/thumb_up:", "down": ":material/thumb_down:"}
_LABELS: dict[Vote, str] = {"up": "Thumbs Up", "down": "Thumbs Down"}
NO_RATINGS = "No ratings yet"


def review_summary_text(counts: ReviewCounts) -> str:
    """Plain-words summary, e.g. "12 up · 3 down", or "No ratings yet" (US-802 AC3, AC4)."""
    if counts["up"] == 0 and counts["down"] == 0:
        return NO_RATINGS
    return f"{counts['up']} up · {counts['down']} down"


def review_counts(counts: ReviewCounts | None) -> None:
    """Compact counts for a course card. Draws nothing when counts are unavailable."""
    if counts is None:
        return
    if counts["up"] == 0 and counts["down"] == 0:
        st.caption(f":material/thumbs_up_down: {NO_RATINGS}")
        return
    st.caption(f"{_ICONS['up']} {counts['up']} up · {_ICONS['down']} {counts['down']} down")


def review_panel(
    counts: ReviewCounts | None,
    my_vote: Vote | None,
    *,
    can_vote: bool,
    hint: str = "",
    key_prefix: str = "review",
) -> Vote | None:
    """The ratings box on the course detail page. Returns the thumb clicked on this run.

    can_vote=True  (a buyer): two buttons that show the counts; the user's current
                   choice is the filled "primary" button AND is named in words (US-801 AC4).
    can_vote=False (guest or non-buyer): read-only counts and the hint, e.g.
                   "Purchase this course to rate it." (US-801 AC5).
    Returns "up" / "down" when a thumb was clicked, otherwise None. The page saves it.
    """
    with st.container(border=True, key=f"{key_prefix}-panel"):
        st.markdown("**Learner ratings**")
        if counts is None:
            st.caption("Ratings are not available right now.")
            return None
        if not can_vote:
            review_counts(counts)
            if hint:
                st.caption(f":material/info: {hint}")
            return None
        clicked = _thumb_buttons(counts, my_vote, key_prefix)
        st.caption(_selection_text(my_vote))
        return clicked


def _thumb_buttons(counts: ReviewCounts, my_vote: Vote | None, key_prefix: str) -> Vote | None:
    """Two side-by-side buttons; each label carries its count, e.g. "Thumbs Up · 12"."""
    clicked: Vote | None = None
    with st.container(horizontal=True, gap="small"):
        for vote in VOTES:
            selected = my_vote == vote
            if st.button(
                f"{_LABELS[vote]} · {counts[vote]}",
                key=f"{key_prefix}_{vote}",
                icon=_ICONS[vote],
                type="primary" if selected else "secondary",
                help="Click again to remove your rating" if selected else f"Rate {_LABELS[vote]}",
                width="stretch",
            ):
                clicked = vote
    return clicked


def _selection_text(my_vote: Vote | None) -> str:
    """Say the current choice in words, so it never depends on button color alone."""
    if my_vote is None:
        return "You bought this course. Was it worth it? Choose a thumb."
    return f"You gave this course a {_LABELS[my_vote]}. Click it again to remove your rating."
