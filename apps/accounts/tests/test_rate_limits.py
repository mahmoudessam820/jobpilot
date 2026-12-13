import pytest

from django.contrib.auth import get_user_model
from django.core.cache import cache

from rest_framework import status
from rest_framework.test import APIClient

User = get_user_model()

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def isolated_rate_buckets():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def client():
    return APIClient()


def test_login_rate_limited_after_ten_attempts_per_hour(client):
    User.objects.create_user("limit@example.com", "s3cret-pass")
    for _ in range(10):
        resp = client.post(
            "/api/auth/login",
            {"email": "limit@example.com", "password": "wrong"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
    blocked = client.post(
        "/api/auth/login",
        {"email": "limit@example.com", "password": "wrong"},
        format="json",
    )
    assert blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert blocked.data["detail"]


def test_register_rate_limited_after_five_attempts_per_hour(client):
    for i in range(5):
        resp = client.post(
            "/api/auth/register",
            {"email": f"u{i}@example.com", "password": "str0ng-pass!word"},
            format="json",
        )
        assert resp.status_code == status.HTTP_201_CREATED
    blocked = client.post(
        "/api/auth/register",
        {"email": "u99@example.com", "password": "str0ng-pass!word"},
        format="json",
    )
    assert blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
