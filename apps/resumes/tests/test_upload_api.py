import hashlib
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.candidates.services import create_onboarding_records
from apps.resumes.models import Resume, ResumeVersion

User = get_user_model()

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"


@pytest.fixture(autouse=True)
def private_root(tmp_path, settings):
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private_media")
    return Path(settings.PRIVATE_MEDIA_ROOT)


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user():
    created = User.objects.create_user("resume@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


@pytest.fixture
def other_user():
    created = User.objects.create_user("resume2@example.com", "s3cret-pass")
    create_onboarding_records(created)
    return created


def auth(client, target):
    token, _ = Token.objects.get_or_create(user=target)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")


def upload_pdf(client, name="cv.pdf", data=PDF):
    return client.post(
        "/api/resumes/upload/",
        {"file": SimpleUploadedFile(name, data, content_type="application/pdf")},
        format="multipart",
    )


def test_upload_requires_authentication(client):
    assert client.get("/api/resumes/").status_code == status.HTTP_401_UNAUTHORIZED


def test_master_resume_404_before_first_upload(client, user):
    auth(client, user)
    assert client.get("/api/resumes/").status_code == status.HTTP_404_NOT_FOUND


def test_first_upload_creates_master_and_version_one(client, user, private_root):
    auth(client, user)
    resp = upload_pdf(client)
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["version_number"] == 1
    assert resp.data["file_hash"] == hashlib.sha256(PDF).hexdigest()
    master = Resume.objects.get(candidate_profile=user.candidate_profile)
    assert master.current_version_id is None
    stored = list((private_root / "resumes").glob("*"))
    assert len(stored) == 1
    assert stored[0].name != "cv.pdf"


def test_second_upload_increments_version_and_lists_both(client, user):
    auth(client, user)
    upload_pdf(client)
    second = upload_pdf(client, name="cv2.pdf")
    assert second.status_code == status.HTTP_201_CREATED
    assert second.data["version_number"] == 2
    resp = client.get("/api/resumes/")
    assert [v["version_number"] for v in resp.data["versions"]] == [1, 2]
    assert resp.data["current_version_id"] is None


def test_invalid_upload_rejected_without_side_effects(client, user, private_root):
    auth(client, user)
    resp = client.post(
        "/api/resumes/upload/",
        {"file": SimpleUploadedFile("notes.txt", b"hello", content_type="text/plain")},
        format="multipart",
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert ResumeVersion.objects.count() == 0
    assert not list((private_root / "resumes").glob("*"))


def test_version_number_unique_per_resume(client, user):
    auth(client, user)
    upload_pdf(client)
    resume = Resume.objects.get(candidate_profile=user.candidate_profile)
    with pytest.raises(IntegrityError):
        ResumeVersion.objects.create(resume=resume, version_number=1, file_path="resumes/x.pdf")


def test_other_candidate_cannot_see_master(client, user, other_user):
    auth(client, user)
    upload_pdf(client)
    auth(client, other_user)
    assert client.get("/api/resumes/").status_code == status.HTTP_404_NOT_FOUND
