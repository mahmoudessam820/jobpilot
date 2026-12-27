import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.candidates.models import CandidateSkill
from apps.candidates.services import create_onboarding_records
from apps.resumes.models import Resume
from apps.resumes.tests.test_parsers import make_pdf

User = get_user_model()

pytestmark = pytest.mark.django_db

GOOD_PDF = make_pdf("Ada Lovelace - Analytical Engineer")


@pytest.fixture(autouse=True)
def private_root(tmp_path, settings):
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private_media")


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user():
    created = User.objects.create_user("approve@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


@pytest.fixture
def other_user():
    created = User.objects.create_user("approve2@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def ready_review(client, draft):
    up = client.post(
        "/api/resumes/upload/",
        {"file": SimpleUploadedFile("cv.pdf", GOOD_PDF, content_type="application/pdf")},
        format="multipart",
    )
    ext = client.post(f"/api/resumes/versions/{up.data['id']}/extract/")
    client.patch(
        f"/api/resumes/extractions/{ext.data['id']}/review/",
        {"reviewed_data": draft},
        format="json",
    )
    return ext.data["id"]


def test_approval_applies_draft_and_promotes_version(client, user):
    auth(client, user)
    draft = {
        "text": "raw text stays unapplied",
        "profile": {"first_name": "Ada", "headline": "Engineer"},
        "skills": [{"name": "Python", "years_of_experience": 5}],
        "experience": [{"job_title": "Engineer", "company_name": "Acme", "is_current": True}],
    }
    review_id = None
    ext_id = ready_review(client, draft)
    review_resp = client.get(f"/api/resumes/extractions/{ext_id}/review/")
    review_id = review_resp.data["id"]
    resp = client.post(f"/api/resumes/reviews/{review_id}/approve/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["review"]["status"] == "approved"
    assert resp.data["review"]["approved_at"] is not None

    profile = user.candidate_profile
    profile.refresh_from_db()

    assert profile.first_name == "Ada" and profile.headline == "Engineer"
    assert profile.skills.first().skill.name == "Python"
    assert profile.experiences.count() == 1

    resume = Resume.objects.get(candidate_profile=profile)

    assert str(resume.current_version_id) == str(resp.data["current_version_id"])


def test_absent_keys_leave_existing_data_untouched(client, user):
    auth(client, user)
    client.post("/api/candidates/skills", {"name": "Go"}, format="json")
    ext_id = ready_review(client, {"profile": {"first_name": "Ada"}})
    review_id = client.get(f"/api/resumes/extractions/{ext_id}/review/").data["id"]
    resp = client.post(f"/api/resumes/reviews/{review_id}/approve/")

    assert resp.status_code == status.HTTP_200_OK

    assert CandidateSkill.objects.filter(candidate_profile=user.candidate_profile).count() == 1

    assert user.candidate_profile.skills.first().skill.name == "Go"


def test_present_collection_replaces_existing(client, user):
    auth(client, user)

    client.post("/api/candidates/skills/", {"name": "Go"}, format="json")
    ext_id = ready_review(client, {"skills": [{"name": "Rust"}]})
    review_id = client.get(f"/api/resumes/extractions/{ext_id}/review/").data["id"]
    resp = client.post(f"/api/resumes/reviews/{review_id}/approve/")

    assert resp.status_code == status.HTTP_200_OK
    names = [s.skill.name for s in user.candidate_profile.skills.all()]

    assert names == ["Rust"]


def test_invalid_draft_rolls_back_everything(client, user):
    auth(client, user)
    ext_id = ready_review(
        client,
        {
            "profile": {"first_name": "Ada"},
            "skills": [{"name": "Python", "years_of_experience": -3}],
        },
    )
    review_id = client.get(f"/api/resumes/extractions/{ext_id}/review/").data["id"]
    resp = client.post(f"/api/resumes/reviews/{review_id}/approve/")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert user.candidate_profile.first_name is None
    assert resp.data["draft"]
    review = client.get(f"/api/resumes/extractions/{ext_id}/review/")
    assert review.data["status"] == "in_review"
    assert Resume.objects.get(candidate_profile=user.candidate_profile).current_version_id is None


def test_double_approval_rejected(client, user):
    auth(client, user)
    ext_id = ready_review(client, {"profile": {"first_name": "Ada"}})
    review_id = client.get(f"/api/resumes/extractions/{ext_id}/review/").data["id"]
    assert (
        client.post(f"/api/resumes/reviews/{review_id}/approve/").status_code == status.HTTP_200_OK
    )
    second = client.post(f"/api/resumes/reviews/{review_id}/approve/")
    assert second.status_code == status.HTTP_400_BAD_REQUEST
    assert "finalized" in second.data["detail"].lower()


def test_approval_uuid_swap_returns_404(client, user, other_user):
    auth(client, user)
    ext_id = ready_review(client, {"profile": {"first_name": "Ada"}})
    review_id = client.get(f"/api/resumes/extractions/{ext_id}/review/").data["id"]
    auth(client, other_user)
    assert (
        client.post(f"/api/resumes/reviews/{review_id}/approve/").status_code
        == status.HTTP_404_NOT_FOUND
    )
