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
    created = User.objects.create_user("profile@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def test_profile_requires_authentication(client):
    assert client.get("/api/candidates/profile").status_code == status.HTTP_401_UNAUTHORIZED


def test_get_returns_own_profile(client, user):
    auth(client, user)
    resp = client.get("/api/candidates/profile")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["id"] == str(user.candidate_profile.id)
    assert resp.data["first_name"] is None


def test_patch_updates_only_provided_fields(client, user):
    auth(client, user)
    resp = client.patch("/api/candidates/profile", {"first_name": "Ada"}, format="json")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["first_name"] == "Ada"
    assert resp.data["last_name"] is None
    user.candidate_profile.refresh_from_db()
    assert user.candidate_profile.first_name == "Ada"


def test_patch_rejects_oversized_value(client, user):
    auth(client, user)
    resp = client.patch("/api/candidates/profile", {"headline": "x" * 256}, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


def test_missing_profile_returns_404(client):
    legacy = User.objects.create_superuser("legacy@example.com", "s3cret-pass")
    auth(client, legacy)
    assert client.get("/api/candidates/profile").status_code == status.HTTP_404_NOT_FOUND


def test_is_owner_permission_truth_table():
    a = User.objects.create_user("a@example.com", "s3cret-pass")
    b = User.objects.create_user("b@example.com", "s3cret-pass")
    create_onboarding_records(a)
    create_onboarding_records(b)
    request = APIRequestFactory().get("/api/candidates/profile")
    request.user = a
    assert IsOwner().has_object_permission(request, None, a.candidate_profile) is True
    assert IsOwner().has_object_permission(request, None, b.candidate_profile) is False
