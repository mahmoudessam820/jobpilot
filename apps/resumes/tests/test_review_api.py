import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.candidates.services import create_onboarding_records
from apps.resumes.models import ExtractionReview, ReviewStatus
from apps.resumes.tests.test_parsers import make_pdf

User = get_user_model()

pytestmark = pytest.mark.django_db

GOOD_PDF = make_pdf("Ada Lovelace - Analytical Engineer")
BAD_PDF = b"%PDF-1.4\n garbage garbage"


@pytest.fixture(autouse=True)
def private_root(tmp_path, settings):
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private_media")


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user():
    created = User.objects.create_user("review@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def upload_and_extract(client, data, name="cv.pdf"):
    up = client.post(
        "/api/resumes/upload/",
        {"file": SimpleUploadedFile(name, data, content_type="application/pdf")},
        format="multipart",
    )
    version_id = up.data["id"]
    ext = client.post(f"/api/resumes/versions/{version_id}/extract/")
    return ext.data["id"]


def test_get_review_creates_draft_from_completed_extraction(client, user):
    auth(client, user)
    ext_id = upload_and_extract(client, GOOD_PDF)
    resp = client.get(f"/api/resumes/extractions/{ext_id}/review/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["status"] == "pending"
    assert "Ada Lovelace" in resp.data["reviewed_data"]["text"]
    assert ExtractionReview.objects.filter(extraction_id=ext_id).exists()


def test_get_review_rejects_failed_extraction(client, user):
    auth(client, user)
    ext_id = upload_and_extract(client, BAD_PDF)
    resp = client.get(f"/api/resumes/extractions/{ext_id}/review/")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "completed" in resp.data["detail"].lower()


def test_patch_updates_draft_and_moves_to_in_review(client, user):
    auth(client, user)
    ext_id = upload_and_extract(client, GOOD_PDF)
    client.get(f"/api/resumes/extractions/{ext_id}/review/")  # initialize
    new_data = {"text": "Edited by candidate"}
    resp = client.patch(
        f"/api/resumes/extractions/{ext_id}/review/",
        {"reviewed_data": new_data},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["status"] == "in_review"
    assert resp.data["reviewed_data"] == new_data
    assert resp.data["reviewed_at"] is not None


def test_cannot_edit_approved_review(client, user):
    auth(client, user)
    ext_id = upload_and_extract(client, GOOD_PDF)
    client.get(f"/api/resumes/extractions/{ext_id}/review/")
    review = ExtractionReview.objects.get(extraction_id=ext_id)
    review.status = ReviewStatus.APPROVED
    review.save(update_fields=["status"])

    resp = client.patch(
        f"/api/resumes/extractions/{ext_id}/review/",
        {"reviewed_data": {"text": "Sneaky edit"}},
        format="json",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "finalized" in resp.data["detail"].lower()
