import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APIRequestFactory

from apps.candidates.services import create_onboarding_records
from shared.permissions import IsOwner

User = get_user_model()

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user():
    created = User.objects.create_user("prefs@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


@pytest.fixture
def other_user():
    created = User.objects.create_user("prefs2@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def test_preferences_require_authentication(client):
    assert client.get("/api/candidates/preferences/").status_code == status.HTTP_401_UNAUTHORIZED


def test_get_returns_own_defaults(client, user):
    auth(client, user)
    resp = client.get("/api/candidates/preferences/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["preferred_currency"] == "USD"
    assert resp.data["desired_job_titles"] == []
    assert resp.data["min_salary"] is None


def test_patch_updates_and_normalizes(client, user):
    auth(client, user)
    resp = client.patch(
        "/api/candidates/preferences/",
        {
            "desired_job_titles": ["  Backend Engineer  ", "Platform Engineer"],
            "eligible_remote_countries": ["eg", "DE"],
            "preferred_currency": "eur",
            "min_salary": 50000,
            "timezone_preference": "Africa/Cairo",
        },
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["desired_job_titles"] == ["Backend Engineer", "Platform Engineer"]
    assert resp.data["eligible_remote_countries"] == ["EG", "DE"]
    assert resp.data["preferred_currency"] == "EUR"
    assert resp.data["min_salary"] == 50000


@pytest.mark.parametrize(
    "payload",
    [
        {"min_salary": -1},
        {"preferred_currency": "EURO"},
        {"eligible_remote_countries": ["USA"]},
        {"desired_job_titles": "Backend Engineer"},
        {"desired_job_titles": [""]},
        {"desired_job_titles": ["x" * 101]},
        {"timezone_preference": "Mars/Olympus"},
    ],
)
def test_patch_rejects_invalid_input(client, user, payload):
    auth(client, user)
    resp = client.patch("/api/candidates/preferences/", payload, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


def test_each_candidate_sees_only_own_preferences(client, user, other_user):
    auth(client, user)
    client.patch("/api/candidates/preferences/", {"min_salary": 1000}, format="json")
    auth(client, other_user)
    resp = client.get("/api/candidates/preferences/")
    assert resp.data["min_salary"] is None
    assert resp.data["id"] == str(other_user.candidate_profile.job_preference.id)


def test_is_owner_covers_preference_objects():
    a = User.objects.create_user("ia@example.com", "s3cret-pass")
    b = User.objects.create_user("ib@example.com", "s3cret-pass")
    create_onboarding_records(a)
    create_onboarding_records(b)
    request = APIRequestFactory().get("/")
    request.user = a
    assert (
        IsOwner().has_object_permission(request, None, a.candidate_profile.job_preference) is True
    )
    assert (
        IsOwner().has_object_permission(request, None, b.candidate_profile.job_preference) is False
    )


def test_missing_profile_returns_404(client):
    legacy = User.objects.create_superuser("preflegacy@example.com", "s3cret-pass")
    auth(client, legacy)
    assert client.get("/api/candidates/preferences/").status_code == status.HTTP_404_NOT_FOUND
