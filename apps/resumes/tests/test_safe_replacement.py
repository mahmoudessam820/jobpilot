import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.candidates.services import create_onboarding_records
from apps.resumes.models import Resume
from apps.resumes.tests.test_parsers import make_pdf

User = get_user_model()

pytestmark = pytest.mark.django_db

PDF_V1 = make_pdf("Version one - Ada Lovelace")
PDF_V2 = make_pdf("Version two - Ada Lovelace King")
BAD_PDF = b"%PDF-1.4\n garbage garbage"


@pytest.fixture(autouse=True)
def private_root(tmp_path, settings):
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private_media")


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user():
    created = User.objects.create_user("replace@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


@pytest.fixture
def other_user():
    created = User.objects.create_user("replace2@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def upload(client, data, name="cv.pdf"):
    resp = client.post(
        "/api/resumes/upload/",
        {"file": SimpleUploadedFile(name, data, content_type="application/pdf")},
        format="multipart",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    return resp.data["id"]


def extract(client, version_id):
    resp = client.post(f"/api/resumes/versions/{version_id}/extract/")
    assert resp.status_code == status.HTTP_201_CREATED
    return resp.data


def review_id_for(client, ext_id):
    return client.get(f"/api/resumes/extractions/{ext_id}/review/").data["id"]


def approve_v1(client):
    v1 = upload(client, PDF_V1, "v1.pdf")
    ext = extract(client, v1)
    rid = review_id_for(client, ext["id"])
    client.patch(
        f"/api/resumes/extractions/{ext['id']}/review/",
        {"reviewed_data": {"profile": {"first_name": "Ada"}}},
        format="json",
    )
    resp = client.post(f"/api/resumes/reviews/{rid}/approve/")
    assert resp.status_code == status.HTTP_200_OK
    return v1, resp.data["current_version_id"]


def test_current_version_unchanged_while_new_version_processing(client, user):
    auth(client, user)
    v1, current_after_v1 = approve_v1(client)
    upload(client, PDF_V2, "v2.pdf")
    resume = Resume.objects.get(candidate_profile=user.candidate_profile)
    assert str(resume.current_version_id) == str(current_after_v1) == str(v1)


def test_rejection_keeps_previous_current_and_applies_nothing(client, user):
    auth(client, user)
    _v1, current_after_v1 = approve_v1(client)
    v2 = upload(client, PDF_V2, "v2.pdf")
    ext = extract(client, v2)
    rid = review_id_for(client, ext["id"])

    client.patch(
        f"/api/resumes/extractions/{ext['id']}/review/",
        {"reviewed_data": {"profile": {"first_name": "ShouldNotApply"}}},
        format="json",
    )
    resp = client.post(f"/api/resumes/reviews/{rid}/reject/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["review"]["status"] == "rejected"
    assert resp.data["current_version_id"] == current_after_v1

    user.candidate_profile.refresh_from_db()

    assert user.candidate_profile.first_name == "Ada"


def test_failed_extraction_never_replaces_current(client, user):
    auth(client, user)
    _v1, current_after_v1 = approve_v1(client)
    upload(client, BAD_PDF, "bad.pdf")
    versions = client.get("/api/resumes/").data["versions"]
    bad_version = [v for v in versions if v["version_number"] == 2][0]
    ext = extract(client, bad_version["id"])
    assert ext["status"] == "failed"
    resume = Resume.objects.get(candidate_profile=user.candidate_profile)
    assert str(resume.current_version_id) == str(current_after_v1)


def test_approval_of_newer_version_replaces_current(client, user):
    auth(client, user)
    _v1, current_after_v1 = approve_v1(client)
    v2 = upload(client, PDF_V2, "v2.pdf")
    ext = extract(client, v2)
    rid = review_id_for(client, ext["id"])
    client.patch(
        f"/api/resumes/extractions/{ext['id']}/review/",
        {"reviewed_data": {"profile": {"first_name": "Ada", "last_name": "King"}}},
        format="json",
    )
    resp = client.post(f"/api/resumes/reviews/{rid}/approve/")
    assert resp.status_code == status.HTTP_200_OK
    assert str(resp.data["current_version_id"]) == str(v2)
    assert resp.data["current_version_id"] != current_after_v1
    user.candidate_profile.refresh_from_db()
    assert user.candidate_profile.last_name == "King"


def test_finalized_review_cannot_be_rejected(client, user):
    auth(client, user)
    v1, _current = approve_v1(client)
    ext = client.get(f"/api/resumes/versions/{v1}/extractions/").data[0]
    rid = review_id_for(client, ext["id"])
    resp = client.post(f"/api/resumes/reviews/{rid}/reject/")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "finalized" in resp.data["detail"].lower()


def test_reject_uuid_swap_returns_404(client, user, other_user):
    auth(client, user)
    v1, _current = approve_v1(client)
    ext = client.get(f"/api/resumes/versions/{v1}/extractions/").data[0]
    rid = review_id_for(client, ext["id"])
    auth(client, other_user)
    assert (
        client.post(f"/api/resumes/reviews/{rid}/reject/").status_code == status.HTTP_404_NOT_FOUND
    )
