"""Integration tests for course reviews against a REAL Supabase project (E8, pick L-04).

The unit tests use a fake client with no security rules. These tests check the
REAL rules from migration 0035_course_reviews.sql:
  - a buyer can add, change and remove their own vote (US-801)
  - nobody can vote for a course they did not buy, or as someone else (US-801 AC1, AC7)
  - a vote can never be moved to another course (column privileges)
  - guests can read the totals but never the vote rows (US-802, US-803 AC2)

These tests are SKIPPED unless all four environment variables are set:
    SUPABASE_TEST_URL, SUPABASE_TEST_PUBLISHABLE_KEY,
    SUPABASE_TEST_EMAIL, SUPABASE_TEST_PASSWORD (a customer account)
The test customer needs at least one `confirmed` order, and there must be at least one
published course they have NOT bought. Missing data skips the test instead of failing.

They only add and remove the test customer's OWN votes. Still, point them at a TEST
project or a local Supabase (`supabase start`), never at the shared class project.
Run them with:  python -m pytest tests/integration -q
"""

import os
import uuid

import pytest

REQUIRED_VARS = (
    "SUPABASE_TEST_URL",
    "SUPABASE_TEST_PUBLISHABLE_KEY",
    "SUPABASE_TEST_EMAIL",
    "SUPABASE_TEST_PASSWORD",
)
pytestmark = pytest.mark.skipif(
    not all(os.environ.get(name) for name in REQUIRED_VARS),
    reason="Integration tests need SUPABASE_TEST_* environment variables (see module docstring).",
)


@pytest.fixture(scope="module")
def client():
    """A Supabase client signed in as the test customer (publishable key only)."""
    from supabase import create_client

    supabase = create_client(
        os.environ["SUPABASE_TEST_URL"], os.environ["SUPABASE_TEST_PUBLISHABLE_KEY"]
    )
    response = supabase.auth.sign_in_with_password(
        {
            "email": os.environ["SUPABASE_TEST_EMAIL"],
            "password": os.environ["SUPABASE_TEST_PASSWORD"],
        }
    )
    supabase.user_id = response.user.id
    yield supabase
    supabase.auth.sign_out()


@pytest.fixture(scope="module")
def guest():
    """A client that is NOT signed in (the anon role)."""
    from supabase import create_client

    return create_client(
        os.environ["SUPABASE_TEST_URL"], os.environ["SUPABASE_TEST_PUBLISHABLE_KEY"]
    )


@pytest.fixture(scope="module")
def owned_course_id(client) -> int:
    """A published course in one of the test customer's confirmed orders, or skip."""
    orders = (
        client.table("orders")
        .select("id, order_items(course_id)")
        .eq("user_id", client.user_id)
        .eq("status", "confirmed")
        .execute()
    ).data
    course_ids = {item["course_id"] for order in orders for item in order["order_items"]}
    published = (
        (client.table("courses").select("id").in_("id", list(course_ids)).eq("is_published", True))
        .execute()
        .data
        if course_ids
        else []
    )
    if not published:
        pytest.skip("The test customer has no confirmed order with a published course.")
    return int(published[0]["id"])


@pytest.fixture(scope="module")
def not_owned_course_id(client, owned_course_id) -> int:
    """A published course the test customer has NOT bought, or skip."""
    rows = client.table("courses").select("id").eq("is_published", True).execute().data
    for row in rows:
        if not client.rpc("owns_course", {"p_course_id": row["id"]}).execute().data:
            return int(row["id"])
    pytest.skip("The test customer owns every published course.")


@pytest.fixture(autouse=True)
def no_votes_of_mine(client):
    """Start and finish every test with none of the test customer's votes."""
    client.table("course_reviews").delete().eq("user_id", client.user_id).execute()
    yield
    client.table("course_reviews").delete().eq("user_id", client.user_id).execute()


def counts_for(supabase, course_id: int) -> dict:
    rows = supabase.rpc("course_review_counts", {"p_course_ids": [course_id]}).execute().data
    return rows[0] if rows else {}


# ---------------------------------------------------------------- buyers (US-801)
def test_buyer_can_add_change_and_remove_own_vote(client, owned_course_id):
    before = counts_for(client, owned_course_id)

    client.table("course_reviews").insert(
        {"user_id": client.user_id, "course_id": owned_course_id, "vote": "up"}
    ).execute()
    assert counts_for(client, owned_course_id)["up_count"] == before["up_count"] + 1

    client.table("course_reviews").update({"vote": "down"}).eq("user_id", client.user_id).eq(
        "course_id", owned_course_id
    ).execute()
    after_change = counts_for(client, owned_course_id)
    assert after_change["up_count"] == before["up_count"]
    assert after_change["down_count"] == before["down_count"] + 1

    client.table("course_reviews").delete().eq("user_id", client.user_id).eq(
        "course_id", owned_course_id
    ).execute()
    assert counts_for(client, owned_course_id) == before


def test_one_vote_per_user_per_course(client, owned_course_id):
    from postgrest.exceptions import APIError

    row = {"user_id": client.user_id, "course_id": owned_course_id, "vote": "up"}
    client.table("course_reviews").insert(row).execute()
    with pytest.raises(APIError) as error:
        client.table("course_reviews").insert({**row, "vote": "down"}).execute()
    assert error.value.code == "23505"  # US-801 AC2: the unique rule


# ---------------------------------------------------------------- refused (US-801 AC1, AC7)
def test_cannot_vote_on_a_course_not_bought(client, not_owned_course_id):
    from postgrest.exceptions import APIError

    with pytest.raises(APIError) as error:
        client.table("course_reviews").insert(
            {"user_id": client.user_id, "course_id": not_owned_course_id, "vote": "up"}
        ).execute()
    assert error.value.code == "42501"  # refused by the security rule


def test_cannot_vote_as_someone_else(client, owned_course_id):
    from postgrest.exceptions import APIError

    with pytest.raises(APIError):
        client.table("course_reviews").insert(
            {"user_id": str(uuid.uuid4()), "course_id": owned_course_id, "vote": "up"}
        ).execute()


def test_cannot_move_a_vote_to_another_course(client, owned_course_id, not_owned_course_id):
    from postgrest.exceptions import APIError

    client.table("course_reviews").insert(
        {"user_id": client.user_id, "course_id": owned_course_id, "vote": "up"}
    ).execute()
    with pytest.raises(APIError) as error:
        client.table("course_reviews").update({"course_id": not_owned_course_id}).eq(
            "user_id", client.user_id
        ).execute()
    assert error.value.code == "42501"  # only the "vote" column may be updated


def test_cannot_use_a_value_other_than_up_or_down(client, owned_course_id):
    from postgrest.exceptions import APIError

    with pytest.raises(APIError) as error:
        client.table("course_reviews").insert(
            {"user_id": client.user_id, "course_id": owned_course_id, "vote": "like"}
        ).execute()
    assert error.value.code == "23514"  # the CHECK rule (US-803 AC1)


# ---------------------------------------------------------------- privacy (US-802, US-803)
def test_guest_can_read_counts_but_not_vote_rows(client, guest, owned_course_id):
    from postgrest.exceptions import APIError

    client.table("course_reviews").insert(
        {"user_id": client.user_id, "course_id": owned_course_id, "vote": "up"}
    ).execute()

    counts = counts_for(guest, owned_course_id)
    assert counts["up_count"] >= 1
    assert set(counts) == {"course_id", "up_count", "down_count"}  # no user ids

    with pytest.raises(APIError) as error:
        guest.table("course_reviews").select("*").execute()
    assert error.value.code == "42501"  # guests have no access to the table at all


def test_signed_in_user_reads_only_own_votes(client):
    rows = client.table("course_reviews").select("user_id").execute().data
    assert all(row["user_id"] == client.user_id for row in rows)
