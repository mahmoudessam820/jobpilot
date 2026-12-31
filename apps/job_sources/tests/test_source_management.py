import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.job_sources.models import JobSource

User = get_user_model()

pytestmark = pytest.mark.django_db

VALID = {
    "name": "Jobicy",
    "source_type": "public_api",
    "provider_key": "jobicy",
    "base_url": "https://jobicy.com",
    "configuration": {"page_size": 50},
}


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def staff():
    return User.objects.create_superuser("admin@example.com", "s3cret-pass")


@pytest.fixture
def candidate():
    return User.objects.create_user("cand@example.com", "s3cret-pass")


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def test_unauthenticated_rejected(client):
    assert client.get("/api/admin/sources/").status_code == status.HTTP_401_UNAUTHORIZED


def test_candidate_forbidden(client, candidate):
    auth(client, candidate)
    assert client.get("/api/admin/sources/").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.post("/api/admin/sources/", VALID, format="json").status_code
        == status.HTTP_403_FORBIDDEN
    )


def test_staff_creates_source(client, staff):
    auth(client, staff)
    resp = client.post("/api/admin/sources/", VALID, format="json")
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["provider_key"] == "jobicy"
    assert JobSource.objects.count() == 1


@pytest.mark.parametrize(
    "bad_key", ["api_key", "Token", "client_secret", "password", "authorization"]
)
def test_configuration_rejects_secret_like_keys(client, staff, bad_key):
    auth(client, staff)
    payload = {**VALID, "configuration": {bad_key: "hunter2"}}
    resp = client.post("/api/admin/sources/", payload, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert JobSource.objects.count() == 0


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com",
        "https://127.0.0.1",
        "https://169.254.169.254",
        "https://10.0.0.5",
        "notaurl",
    ],
)
def test_base_url_must_be_public_https(client, staff, bad_url):
    auth(client, staff)
    resp = client.post("/api/admin/sources/", {**VALID, "base_url": bad_url}, format="json")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


def test_provider_key_format_and_uniqueness(client, staff):
    auth(client, staff)
    bad = client.post("/api/admin/sources/", {**VALID, "provider_key": "Bad Key!"}, format="json")
    assert bad.status_code == status.HTTP_400_BAD_REQUEST
    client.post("/api/admin/sources/", VALID, format="json")
    dup = client.post("/api/admin/sources/", {**VALID, "name": "Other"}, format="json")
    assert dup.status_code == status.HTTP_400_BAD_REQUEST


def test_deactivate_via_patch_and_no_delete(client, staff):
    auth(client, staff)
    created = client.post("/api/admin/sources/", VALID, format="json")
    pk = created.data["id"]
    resp = client.patch(f"/api/admin/sources/{pk}/", {"is_active": False}, format="json")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["is_active"] is False
    assert (
        client.delete(f"/api/admin/sources/{pk}/").status_code == status.HTTP_405_METHOD_NOT_ALLOWED
    )
