"""Settings must fail fast and must refuse the secret key (NFR-SEC-08, NFR-SEC-12)."""

import pytest
import streamlit as st

from app.config import settings


@pytest.fixture
def no_secret_files(monkeypatch):
    """Ignore any real .env / secrets.toml on this machine; use only test env vars."""
    monkeypatch.setattr(settings, "load_dotenv", lambda **_kwargs: False)
    monkeypatch.setattr(st.secrets, "load_if_toml_exists", lambda: False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)


def test_missing_settings_are_named_but_not_printed(no_secret_files):
    with pytest.raises(settings.SettingsError) as error:
        settings.load_settings()
    assert "SUPABASE_URL" in str(error.value)
    assert "SUPABASE_PUBLISHABLE_KEY" in str(error.value)


def test_secret_key_is_refused(no_secret_files, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_secret_do_not_use")

    with pytest.raises(settings.SettingsError) as error:
        settings.load_settings()
    assert "sb_secret_do_not_use" not in str(error.value)  # never echo the value


def test_publishable_key_is_accepted(no_secret_files, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")

    loaded = settings.load_settings()
    assert loaded.supabase_publishable_key == "sb_publishable_test"


# ---------------------------------------------------------------- SUPABASE_URL shape
@pytest.mark.parametrize(
    "pasted",
    [
        "https://example.supabase.co",
        "https://example.supabase.co/",
        "https://example.supabase.co/rest/v1",
        "https://example.supabase.co/rest/v1/",  # copied from the Data API page
        "  https://example.supabase.co/rest/v1/  ",
    ],
)
def test_url_copy_paste_extras_are_removed(pasted):
    assert settings.normalize_supabase_url(pasted) == "https://example.supabase.co"


def test_local_supabase_on_http_is_allowed():
    assert settings.normalize_supabase_url("http://127.0.0.1:54321/") == "http://127.0.0.1:54321"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://supabase.com/dashboard/project/example",  # the dashboard page, not the API
        "http://example.supabase.co",  # online projects always use https
        "example.supabase.co",  # no scheme
        "https://example.supabase.co/auth/v1",
        "https://example.supabase.co?x=1",
    ],
)
def test_url_that_is_not_a_project_address_is_refused(bad_url):
    with pytest.raises(settings.SettingsError) as error:
        settings.normalize_supabase_url(bad_url)
    message = str(error.value)
    assert "SUPABASE_URL" in message and ".supabase.co" in message
    assert bad_url not in message  # never echo the value (NFR-SEC-12)


def test_load_settings_cleans_the_url(no_secret_files, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co/rest/v1/")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")

    assert settings.load_settings().supabase_url == "https://example.supabase.co"
