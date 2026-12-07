import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

User = get_user_model()

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user():
    return User.objects.create_user("candidate@example.com", "s3cret-pass")


def auth(client, key):
    client.credentials(HTTP_AUTHORIZATION=f"Token {key}")


def test_register_creates_user_and_returns_token(client):
    resp = client.post(
        "/api/auth/register",
        {"email": "New@Example.com", "password": "str0ng-pass!word"},
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["user"]["email"] == "new@example.com"
    auth(client, resp.data["token"])
    assert client.get("/api/auth/me").status_code == status.HTTP_200_OK


def test_register_rejects_duplicate_email(client, user):
    resp = client.post(
        "/api/auth/register",
        {"email": "candidate@example.com", "password": "str0ng-pass!word"},
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


def test_register_rejects_weak_password(client):
    resp = client.post(
        "/api/auth/register",
        {"email": "weak@example.com", "password": "password"},
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


def test_login_returns_token_and_rejects_bad_credentials(client, user):
    ok = client.post(
        "/api/auth/login",
        {"email": "Candidate@Example.com", "password": "s3cret-pass"},
        format="json",
    )
    assert ok.status_code == status.HTTP_200_OK and ok.data["token"]
    bad = client.post(
        "/api/auth/login",
        {"email": "candidate@example.com", "password": "wrong"},
        format="json",
    )
    assert bad.status_code == status.HTTP_400_BAD_REQUEST


def test_me_requires_authentication(client):
    assert client.get("/api/auth/me").status_code == status.HTTP_401_UNAUTHORIZED


def test_rotate_invalidates_old_token(client, user):
    old = Token.objects.create(user=user)
    auth(client, old.key)
    resp = client.post("/api/auth/token/rotate")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["token"] != old.key
    stale = APIClient()
    auth(stale, old.key)
    assert stale.get("/api/auth/me").status_code == status.HTTP_401_UNAUTHORIZED
    auth(client, resp.data["token"])
    assert client.get("/api/auth/me").status_code == status.HTTP_200_OK


def test_logout_revokes_token(client, user):
    token = Token.objects.create(user=user)
    auth(client, token.key)
    assert client.post("/api/auth/logout").status_code == status.HTTP_204_NO_CONTENT
    assert client.get("/api/auth/me").status_code == status.HTTP_401_UNAUTHORIZED
