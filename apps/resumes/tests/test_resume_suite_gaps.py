import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.candidates.services import create_onboarding_records
from apps.resumes.models import ResumeVersion
from apps.resumes.tests.test_parsers import make_pdf

User = get_user_model()

pytestmark = pytest.mark.django_db

GOOD_PDF = make_pdf("Gap sweep - Ada Lovelace")
BAD_PDF = b"%PDF-1.4\n garbage garbage"


@pytest.fixture(autouse=True)
def private_root(tmp_path, settings):
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private_media")
    return tmp_path / "private_media"


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user():
    created = User.objects.create_user("gaps@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


@pytest.fixture
def other_user():
    created = User.objects.create_user("gaps2@example.com", "s3cret-pass")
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


def test_upload_without_file_field_rejected(client, user):
    auth(client, user)
    resp = client.post("/api/resumes/upload/", {}, format="multipart")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert ResumeVersion.objects.count() == 0


@override_settings(RESUME_UPLOAD_MAX_BYTES=32)
def test_upload_oversized_rejected_at_endpoint(client, user):
    auth(client, user)
    resp = client.post(
        "/api/resumes/upload/",
        {
            "file": SimpleUploadedFile(
                "big.pdf", GOOD_PDF + b"\n" * 64, content_type="application/pdf"
            )
        },
        format="multipart",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert ResumeVersion.objects.count() == 0


def test_retry_history_preserves_failed_attempts(client, user):
    auth(client, user)
    version_id = upload(client, BAD_PDF)
    first = client.post(f"/api/resumes/versions/{version_id}/extract/")
    second = client.post(f"/api/resumes/versions/{version_id}/extract/")
    assert first.data["attempt_number"] == 1
    assert second.data["attempt_number"] == 2
    history = client.get(f"/api/resumes/versions/{version_id}/extractions/")
    assert [row["status"] for row in history.data] == ["failed", "failed"]
    assert all(row["error_message"] for row in history.data)


def test_missing_stored_file_fails_extraction(client, user, private_root):
    auth(client, user)
    version_id = upload(client, GOOD_PDF)
    version = ResumeVersion.objects.get(pk=version_id)
    (private_root / version.file_path).unlink()  # simulate storage loss
    resp = client.post(f"/api/resumes/versions/{version_id}/extract/")
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["status"] == "failed"
    assert "missing" in resp.data["error_message"].lower()


def test_review_route_owner_scoped(client, user, other_user):
    auth(client, user)
    version_id = upload(client, GOOD_PDF)
    ext_id = client.post(f"/api/resumes/versions/{version_id}/extract/").data["id"]
    auth(client, other_user)
    assert (
        client.get(f"/api/resumes/extractions/{ext_id}/review/").status_code
        == status.HTTP_404_NOT_FOUND
    )
    resp = client.patch(
        f"/api/resumes/extractions/{ext_id}/review/",
        {"reviewed_data": {"text": "stolen draft"}},
        format="json",
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


def test_approve_after_reject_rejected(client, user):
    auth(client, user)
    version_id = upload(client, GOOD_PDF)
    ext_id = client.post(f"/api/resumes/versions/{version_id}/extract/").data["id"]
    review_id = client.get(f"/api/resumes/extractions/{ext_id}/review/").data["id"]
    assert (
        client.post(f"/api/resumes/reviews/{review_id}/reject/").status_code == status.HTTP_200_OK
    )
    resp = client.post(f"/api/resumes/reviews/{review_id}/approve/")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "finalized" in resp.data["detail"].lower()


def test_master_resume_route_is_read_only(client, user):
    auth(client, user)
    upload(client, GOOD_PDF)
    assert (
        client.put("/api/resumes/", {}, format="json").status_code
        == status.HTTP_405_METHOD_NOT_ALLOWED
    )
    assert client.delete("/api/resumes/").status_code == status.HTTP_405_METHOD_NOT_ALLOWED
