import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.candidates.services import create_onboarding_records

User = get_user_model()

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user():
    created = User.objects.create_user("hist@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


@pytest.fixture
def other_user():
    created = User.objects.create_user("hist2@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def test_experience_crud_and_ownership(client, user, other_user):
    auth(client, user)
    created = client.post(
        "/api/candidates/experience/",
        {
            "job_title": "Backend Engineer",
            "company_name": "Acme",
            "start_date": "2022-01-01",
            "is_current": True,
        },
        format="json",
    )
    assert created.status_code == status.HTTP_201_CREATED
    pk = created.data["id"]
    assert client.get("/api/candidates/experience/").data["results"][0]["company_name"] == "Acme"
    updated = client.patch(
        f"/api/candidates/experience/{pk}/", {"job_title": "Senior Engineer"}, format="json"
    )
    assert (
        updated.status_code == status.HTTP_200_OK and updated.data["job_title"] == "Senior Engineer"
    )
    auth(client, other_user)
    for method in ("get", "patch", "delete"):
        assert (
            getattr(client, method)(f"/api/candidates/experience/{pk}/").status_code
            == status.HTTP_404_NOT_FOUND
        )
    auth(client, user)
    assert (
        client.delete(f"/api/candidates/experience/{pk}/").status_code == status.HTTP_204_NO_CONTENT
    )


def test_experience_date_and_current_rules(client, user):
    auth(client, user)
    bad_range = client.post(
        "/api/candidates/experience/",
        {
            "job_title": "X",
            "company_name": "Y",
            "start_date": "2023-05-01",
            "end_date": "2022-01-01",
        },
        format="json",
    )
    assert bad_range.status_code == status.HTTP_400_BAD_REQUEST
    bad_current = client.post(
        "/api/candidates/experience/",
        {
            "job_title": "X",
            "company_name": "Y",
            "start_date": "2023-05-01",
            "end_date": "2024-01-01",
            "is_current": True,
        },
        format="json",
    )
    assert bad_current.status_code == status.HTTP_400_BAD_REQUEST


def test_education_crud(client, user):
    auth(client, user)
    created = client.post(
        "/api/candidates/education/",
        {"institution": "Cairo University", "degree": "BSc", "field_of_study": "Computers"},
        format="json",
    )
    assert created.status_code == status.HTTP_201_CREATED
    assert (
        client.get("/api/candidates/education/").data["results"][0]["institution"]
        == "Cairo University"
    )


def test_certification_expiry_rule_and_crud(client, user):
    auth(client, user)
    bad = client.post(
        "/api/candidates/certifications/",
        {"name": "CKA", "issue_date": "2024-03-01", "expiry_date": "2023-03-01"},
        format="json",
    )
    assert bad.status_code == status.HTTP_400_BAD_REQUEST
    good = client.post("/api/candidates/certifications/", {"name": "CKA"}, format="json")
    assert good.status_code == status.HTTP_201_CREATED
    assert (
        client.delete(f"/api/candidates/certifications/{good.data['id']}/").status_code
        == status.HTTP_204_NO_CONTENT
    )
