"""Unit tests for app/services/reviews.py (epic E8: US-801, US-802, US-803).

The fake client has no security rules, so "did this user buy the course?" is
answered by setting fake_client.rpc_results["owns_course"] in each test, the
same way the real database function owns_course() would answer.
"""

import pytest

from app.models.domain import CurrentUser
from app.services import auth, reviews
from tests.conftest import CUSTOMER_ID

COURSE_ID = 101  # the customer's sample order contains this course


class FakePostgresError(Exception):
    """Looks like postgrest.APIError: carries a Postgres error code."""

    def __init__(self, code: str) -> None:
        super().__init__(f"postgres error {code}")
        self.code = code


def sign_in_customer(session_state: dict) -> None:
    session_state[auth.CURRENT_USER_KEY] = CurrentUser(
        id=CUSTOMER_ID, email="customer@example.test", display_name="Casey", role="customer"
    )


def vote_rows(fake_client) -> list[dict]:
    return fake_client.tables.get("course_reviews", [])


@pytest.fixture
def buyer(session_state, fake_client):
    """A signed-in customer who bought COURSE_ID."""
    sign_in_customer(session_state)
    fake_client.rpc_results["owns_course"] = True
    return fake_client


# ---------------------------------------------------------------- US-801 AC1: buyers only
def test_us801_ac1_unpurchased_user_is_blocked(session_state, fake_client):
    sign_in_customer(session_state)
    fake_client.rpc_results["owns_course"] = False

    result = reviews.submit_course_vote(102, "up")

    assert not result.ok
    assert result.message == reviews.NOT_PURCHASED
    assert vote_rows(fake_client) == []  # nothing was written
    assert ("owns_course", {"p_course_id": 102}) in fake_client.rpc_calls


def test_us801_ac1_guest_is_blocked_without_database_calls(session_state, fake_client):
    result = reviews.submit_course_vote(COURSE_ID, "up")

    assert not result.ok
    assert result.message == reviews.NOT_SIGNED_IN
    assert fake_client.rpc_calls == []
    assert vote_rows(fake_client) == []


def test_us801_ac7_database_refusal_is_shown_as_not_purchased(buyer, monkeypatch):
    """If the page thinks the user owns the course but the security rule says no
    (e.g. the order was just cancelled), the user gets the friendly message."""
    real_table = buyer.table

    def table_that_refuses_inserts(name):
        query = real_table(name)
        real_execute = query.execute

        def execute():
            if query.action == "insert":
                raise FakePostgresError("42501")
            return real_execute()

        query.execute = execute
        return query

    monkeypatch.setattr(buyer, "table", table_that_refuses_inserts)

    result = reviews.submit_course_vote(COURSE_ID, "up")

    assert not result.ok
    assert result.message == reviews.NOT_PURCHASED


def test_has_purchased_course_is_false_for_guests(session_state, fake_client):
    assert reviews.has_purchased_course(COURSE_ID) is False
    assert fake_client.rpc_calls == []


def test_has_purchased_course_asks_the_database(buyer):
    assert reviews.has_purchased_course(COURSE_ID) is True
    assert ("owns_course", {"p_course_id": COURSE_ID}) in buyer.rpc_calls


def test_has_purchased_course_is_false_when_the_database_fails(buyer):
    buyer.rpc_results["owns_course"] = FakePostgresError("08006")
    assert reviews.has_purchased_course(COURSE_ID) is False


# ---------------------------------------------------------------- US-801 AC2-3: one vote, toggle
def test_us801_purchased_user_gives_thumbs_up(buyer):
    result = reviews.submit_course_vote(COURSE_ID, "up")

    assert result.ok
    assert result.data == {"vote": "up"}
    assert "Thumbs Up" in result.message
    assert vote_rows(buyer) == [{"user_id": CUSTOMER_ID, "course_id": COURSE_ID, "vote": "up"}]
    assert reviews.get_user_vote(COURSE_ID) == "up"


def test_us801_ac3_switching_to_thumbs_down_changes_the_same_vote(buyer):
    reviews.submit_course_vote(COURSE_ID, "up")

    result = reviews.submit_course_vote(COURSE_ID, "down")

    assert result.ok
    assert result.data == {"vote": "down"}
    assert "Thumbs Down" in result.message
    assert len(vote_rows(buyer)) == 1  # US-801 AC2: still one vote, not two
    assert vote_rows(buyer)[0]["vote"] == "down"


def test_us801_ac3_clicking_the_same_thumb_again_removes_the_vote(buyer):
    reviews.submit_course_vote(COURSE_ID, "up")

    result = reviews.submit_course_vote(COURSE_ID, "up")

    assert result.ok
    assert result.data == {"vote": None}
    assert vote_rows(buyer) == []
    assert reviews.get_user_vote(COURSE_ID) is None


def test_us801_ac2_double_click_race_changes_vote_instead_of_failing(buyer, monkeypatch):
    """Another click saved a vote between our read and our insert: the unique rule
    (23505) stops a second row, and the service changes the existing vote instead."""
    buyer.tables["course_reviews"] = [
        {"user_id": CUSTOMER_ID, "course_id": COURSE_ID, "vote": "up"}
    ]
    monkeypatch.setattr(reviews, "_read_my_vote", lambda user_id, course_id: None)
    real_table = buyer.table

    def table_with_unique_rule(name):
        query = real_table(name)
        real_execute = query.execute

        def execute():
            if query.action == "insert":
                raise FakePostgresError("23505")
            return real_execute()

        query.execute = execute
        return query

    monkeypatch.setattr(buyer, "table", table_with_unique_rule)

    result = reviews.submit_course_vote(COURSE_ID, "down")

    assert result.ok
    assert result.data == {"vote": "down"}
    assert buyer.tables["course_reviews"][0]["vote"] == "down"


@pytest.mark.parametrize("bad_vote", ["like", "", "UP", "sideways"])
def test_us803_ac1_only_up_or_down_is_accepted(buyer, bad_vote):
    result = reviews.submit_course_vote(COURSE_ID, bad_vote)

    assert not result.ok
    assert result.message == reviews.INVALID_VOTE
    assert buyer.rpc_calls == []  # rejected before touching the database
    assert vote_rows(buyer) == []


def test_unexpected_database_error_returns_friendly_message(buyer, monkeypatch):
    def broken_table(name):
        raise FakePostgresError("08006")  # connection failure

    monkeypatch.setattr(buyer, "table", broken_table)

    result = reviews.submit_course_vote(COURSE_ID, "up")

    assert not result.ok
    assert result.message == reviews.SAVE_ERROR


# ---------------------------------------------------------------- US-801 AC4: my vote
def test_get_user_vote_is_none_for_guests(session_state, fake_client):
    fake_client.tables["course_reviews"] = [
        {"user_id": CUSTOMER_ID, "course_id": COURSE_ID, "vote": "up"}
    ]
    assert reviews.get_user_vote(COURSE_ID) is None


def test_get_user_vote_reads_only_my_vote(buyer):
    buyer.tables["course_reviews"] = [
        {"user_id": "someone-else", "course_id": COURSE_ID, "vote": "down"},
        {"user_id": CUSTOMER_ID, "course_id": COURSE_ID, "vote": "up"},
    ]
    assert reviews.get_user_vote(COURSE_ID) == "up"


# ---------------------------------------------------------------- US-802: count aggregation
def test_us802_counts_are_mapped_and_missing_courses_get_zero(session_state, fake_client):
    fake_client.rpc_results["course_review_counts"] = [
        {"course_id": 101, "up_count": 12, "down_count": 3},
        {"course_id": 102, "up_count": 0, "down_count": 1},
    ]

    counts = reviews.get_course_review_counts([102, 101, 103, 101])

    assert counts == {
        101: {"up": 12, "down": 3},
        102: {"up": 0, "down": 1},
        103: {"up": 0, "down": 0},  # US-802 AC3: no votes yet
    }
    # One database call for the whole page, with each course asked for once, in order.
    assert fake_client.rpc_calls == [("course_review_counts", {"p_course_ids": [101, 102, 103]})]


def test_us802_counts_for_no_courses_skip_the_database(session_state, fake_client):
    assert reviews.get_course_review_counts([]) == {}
    assert fake_client.rpc_calls == []


def test_us802_counts_failure_returns_empty_so_the_page_hides_them(session_state, fake_client):
    fake_client.rpc_results["course_review_counts"] = FakePostgresError("08006")
    assert reviews.get_course_review_counts([101]) == {}


def test_us802_ac5_counts_are_cached_for_visitors(session_state, fake_client):
    fake_client.rpc_results["course_review_counts"] = [
        {"course_id": 101, "up_count": 1, "down_count": 0}
    ]
    reviews.get_course_review_counts([101])
    reviews.get_course_review_counts([101])

    assert len(fake_client.rpc_calls) == 1


def test_us802_ac5_voter_sees_new_counts_at_once(buyer):
    buyer.rpc_results["course_review_counts"] = [
        {"course_id": COURSE_ID, "up_count": 0, "down_count": 0}
    ]
    reviews.get_course_review_counts([COURSE_ID])

    reviews.submit_course_vote(COURSE_ID, "up")
    buyer.rpc_results["course_review_counts"] = [
        {"course_id": COURSE_ID, "up_count": 1, "down_count": 0}
    ]

    assert reviews.get_course_review_counts([COURSE_ID]) == {COURSE_ID: {"up": 1, "down": 0}}


def test_us803_ac2_counts_never_contain_user_ids(session_state, fake_client):
    fake_client.rpc_results["course_review_counts"] = [
        {"course_id": 101, "up_count": 2, "down_count": 1}
    ]
    counts = reviews.get_course_review_counts([101])
    assert set(counts[101]) == {"up", "down"}
