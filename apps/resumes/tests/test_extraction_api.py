import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.candidates.services import create_onboarding_records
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
    created = User.objects.create_user("extract@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


@pytest.fixture
def other_user():
    created = User.objects.create_user("extract2@example.com", "s3cret-pass")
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


def test_extract_requires_authentication(client):
    resp = client.post("/api/resumes/versions/0f4b6c8e-1111-4111-8111-111111111111/extract/")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


def test_completed_attempt_persists_metadata(client, user):
    auth(client, user)
    version_id = upload(client, GOOD_PDF)
    resp = client.post(f"/api/resumes/versions/{version_id}/extract/")
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["status"] == "completed"
    assert resp.data["attempt_number"] == 1
    assert resp.data["parser_name"] == "pypdf"
    assert "Ada Lovelace" in resp.data["extracted_data"]["text"]
    assert resp.data["started_at"] and resp.data["completed_at"]
    assert resp.data["error_message"] is None


def test_second_extract_increments_attempt(client, user):
    auth(client, user)
    version_id = upload(client, GOOD_PDF)
    client.post(f"/api/resumes/versions/{version_id}/extract/")
    resp = client.post(f"/api/resumes/versions/{version_id}/extract/")
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["attempt_number"] == 2


def test_failed_attempt_persisted_with_safe_error(client, user):
    auth(client, user)
    version_id = upload(client, BAD_PDF)  # passes upload magic-byte check, fails parsing
    resp = client.post(f"/api/resumes/versions/{version_id}/extract/")
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["status"] == "failed"
    assert resp.data["error_message"]
    assert resp.data["extracted_data"] is None
    assert resp.data["completed_at"]


def test_extract_uuid_swap_returns_404(client, user, other_user):
    auth(client, user)
    version_id = upload(client, GOOD_PDF)
    auth(client, other_user)
    resp = client.post(f"/api/resumes/versions/{version_id}/extract/")
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    assert (
        client.get(f"/api/resumes/versions/{version_id}/extractions/").status_code
        == status.HTTP_404_NOT_FOUND
    )


def test_attempt_history_owner_scoped_and_ordered(client, user):
    auth(client, user)
    version_id = upload(client, GOOD_PDF)
    client.post(f"/api/resumes/versions/{version_id}/extract/")
    client.post(f"/api/resumes/versions/{version_id}/extract/")
    resp = client.get(f"/api/resumes/versions/{version_id}/extractions/")
    assert resp.status_code == status.HTTP_200_OK
    assert [row["attempt_number"] for row in resp.data] == [1, 2]
