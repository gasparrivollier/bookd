import pytest
from pydantic import ValidationError

from bookd.config import DEV_SESSION_SECRET, Settings

GOOD = {
    "app_env": "production",
    "session_secret": "x" * 40,
    "google_client_id": "id",
    "google_client_secret": "secret",
    "base_url": "https://bookd.example.com",
}


def make(**overrides) -> Settings:
    return Settings(_env_file=None, **{**GOOD, **overrides})


def test_production_accepts_full_config():
    assert make().app_env == "production"


def test_production_refuses_default_secret():
    with pytest.raises(ValidationError, match="SESSION_SECRET"):
        make(session_secret=DEV_SESSION_SECRET)


@pytest.mark.parametrize("field", ["google_client_id", "google_client_secret"])
def test_production_refuses_missing_google_credentials(field):
    with pytest.raises(ValidationError, match="GOOGLE"):
        make(**{field: ""})


@pytest.mark.parametrize("url", ["http://localhost:8000", "http://bookd.example.com"])
def test_production_requires_https_public_base_url(url):
    with pytest.raises(ValidationError, match="BASE_URL"):
        make(base_url=url)


def test_development_keeps_dev_defaults():
    assert Settings(_env_file=None).session_secret == DEV_SESSION_SECRET
