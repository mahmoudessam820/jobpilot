import pytest

from django.contrib.auth import get_user_model

from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.candidates.models import CandidateSkill, Skill
from apps.candidates.services import create_onboarding_records

User = get_user_model()

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user():
    created = User.objects.create_user("skills@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


@pytest.fixture
def other_user():
    created = User.objects.create_user("other@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def test_catalog_requires_authentication(client):
    assert client.get("/api/candidates/skills/catalog/").status_code == status.HTTP_401_UNAUTHORIZED


def test_catalog_lists_and_searches(client, user):
    Skill.objects.create(name="Python")
    Skill.objects.create(name="PostgreSQL")
    auth(client, user)
    resp = client.get("/api/candidates/skills/catalog/?search=pyth")
    assert resp.status_code == status.HTTP_200_OK
    names = [row["name"] for row in resp.data["results"]]
    assert names == ["Python"]


def test_create_association_creates_skill_and_link(client, user):
    auth(client, user)
    resp = client.post(
        "/api/candidates/skills",
        {"name": "  Django   REST ", "proficiency_level": "advanced", "years_of_experience": 4},
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["skill"]["name"] == "Django REST"
    assert resp.data["years_of_experience"] == 4
    assert CandidateSkill.objects.filter(candidate_profile=user.candidate_profile).count() == 1


def test_create_reuses_skill_case_insensitively_and_rejects_duplicate(client, user):
    auth(client, user)
    first = client.post("/api/candidates/skills", {"name": "Python"}, format="json")
    assert first.status_code == status.HTTP_201_CREATED
    dup = client.post("/api/candidates/skills", {"name": "python"}, format="json")
    assert dup.status_code == status.HTTP_400_BAD_REQUEST
    assert Skill.objects.count() == 1


def test_create_rejects_negative_years(client, user):
    auth(client, user)
    resp = client.post(
        "/api/candidates/skills", {"name": "Go", "years_of_experience": -1}, format="json"
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


def test_list_shows_only_own_associations(client, user, other_user):
    auth(client, user)
    client.post("/api/candidates/skills", {"name": "Python"}, format="json")
    auth(client, other_user)
    client.post("/api/candidates/skills", {"name": "Rust"}, format="json")
    resp = client.get("/api/candidates/skills")
    names = [row["skill"]["name"] for row in resp.data["results"]]
    assert names == ["Rust"]


def test_uuid_swap_never_exposes_another_candidate(client, user, other_user):
    auth(client, user)
    created = client.post("/api/candidates/skills", {"name": "Python"}, format="json")
    mine = created.data["id"]
    auth(client, other_user)
    for method in ("get", "patch", "delete"):
        resp = getattr(client, method)(f"/api/candidates/skills/{mine}")
        assert resp.status_code == status.HTTP_404_NOT_FOUND


def test_update_proficiency(client, user):
    auth(client, user)
    created = client.post("/api/candidates/skills", {"name": "Python"}, format="json")
    resp = client.patch(
        f"/api/candidates/skills/{created.data['id']}",
        {"proficiency_level": "expert"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["proficiency_level"] == "expert"
    assert resp.data["skill"]["name"] == "Python"


def test_delete_removes_association(client, user):
    auth(client, user)
    created = client.post("/api/candidates/skills", {"name": "Python"}, format="json")
    gone = client.delete(f"/api/candidates/skills/{created.data['id']}")
    assert gone.status_code == status.HTTP_204_NO_CONTENT
    assert client.get("/api/candidates/skills").data["results"] == []
