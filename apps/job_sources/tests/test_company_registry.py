import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.job_sources.models import Company

User = get_user_model()

pytestmark = pytest.mark.django_db

SUBMIT = {"name": "Acme Robotics", "website_url": "https://acme.example.com"}


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def staff():
    return User.objects.create_superuser("mod@example.com", "s3cret-pass")


@pytest.fixture
def candidate():
    return User.objects.create_user("cand@example.com", "s3cret-pass")


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def test_candidate_submit_creates_pending_company(client, candidate):
    auth(client, candidate)
    resp = client.post("/api/companies/", SUBMIT, format="json")
    assert resp.status_code == status.HTTP_201_CREATED
    company = Company.objects.get(slug="acme-robotics")
    assert company.verification_status == "pending"
    assert company.source_type == "user_submitted"
    assert company.created_by == candidate


def test_slug_collision_suffix(client, candidate):
    auth(client, candidate)
    client.post("/api/companies/", SUBMIT, format="json")
    client.post("/api/companies/", SUBMIT, format="json")
    assert Company.objects.filter(slug="acme-robotics-2").exists()


def test_candidate_routes_hide_unverified(client, candidate):
    auth(client, candidate)
    created = client.post("/api/companies/", SUBMIT, format="json")
    assert client.get("/api/companies/").data["results"] == []
    assert (
        client.get(f"/api/companies/{created.data['id']}/").status_code == status.HTTP_404_NOT_FOUND
    )


def test_staff_curated_created_verified_and_visible(client, staff, candidate):
    auth(client, staff)
    resp = client.post("/api/admin/companies/", SUBMIT, format="json")
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["verification_status"] == "verified"
    assert resp.data["verified_by"] == staff.id
    auth(client, candidate)
    names = [row["name"] for row in client.get("/api/companies/").data["results"]]
    assert names == ["Acme Robotics"]


def test_staff_verify_pending_then_visible(client, staff, candidate):
    auth(client, candidate)
    submitted = client.post("/api/companies/", SUBMIT, format="json")
    auth(client, staff)
    resp = client.post(f"/api/admin/companies/{submitted.data['id']}/verify/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["verification_status"] == "verified"
    auth(client, candidate)
    assert client.get(f"/api/companies/{submitted.data['id']}/").status_code == status.HTTP_200_OK


def test_reject_and_reverify_transitions(client, staff, candidate):
    auth(client, staff)
    created = client.post("/api/admin/companies/", SUBMIT, format="json")
    pk = created.data["id"]
    rejected = client.post(f"/api/admin/companies/{pk}/reject/")
    assert rejected.status_code == status.HTTP_200_OK
    assert rejected.data["verification_status"] == "rejected"
    auth(client, candidate)
    assert client.get(f"/api/companies/{pk}/").status_code == status.HTTP_404_NOT_FOUND
    auth(client, staff)
    reverified = client.post(f"/api/admin/companies/{pk}/verify/")
    assert reverified.data["verification_status"] == "verified"


def test_verify_already_verified_returns_400(client, staff):
    auth(client, staff)
    created = client.post("/api/admin/companies/", SUBMIT, format="json")
    resp = client.post(f"/api/admin/companies/{created.data['id']}/verify/")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "already verified" in resp.data["detail"].lower()


def test_candidate_forbidden_on_admin_company_routes(client, candidate):
    auth(client, candidate)
    assert client.get("/api/admin/companies/").status_code == status.HTTP_403_FORBIDDEN
    assert (
        client.post("/api/admin/companies/", SUBMIT, format="json").status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        client.post("/api/admin/companies/0f4b6c8e-1111-4111-8111-111111111111/verify/").status_code
        == status.HTTP_403_FORBIDDEN
    )


def test_website_url_must_be_public_https_on_submit(client, candidate):
    auth(client, candidate)
    resp = client.post(
        "/api/companies/", {**SUBMIT, "website_url": "http://acme.example.com"}, format="json"
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


def test_admin_filter_by_verification_status(client, staff, candidate):
    auth(client, candidate)
    client.post("/api/companies/", SUBMIT, format="json")
    auth(client, staff)
    client.post(
        "/api/admin/companies/",
        {"name": "Curated Corp", "website_url": "https://curated.example.com"},
        format="json",
    )
    pending = client.get("/api/admin/companies/?verification_status=pending")
    assert [row["name"] for row in pending.data["results"]] == ["Acme Robotics"]
    verified = client.get("/api/admin/companies/?verification_status=verified")
    assert [row["name"] for row in verified.data["results"]] == ["Curated Corp"]
