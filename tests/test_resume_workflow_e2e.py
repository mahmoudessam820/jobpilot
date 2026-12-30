"""end-to-end journey across accounts, candidates, and resumes."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from apps.resumes.tests.test_parsers import make_pdf

pytestmark = pytest.mark.django_db

PDF_V1 = make_pdf("E2E - Ada Lovelace")
PDF_V2 = make_pdf("E2E - Ada Lovelace King")


@pytest.fixture(autouse=True)
def private_root(tmp_path, settings):
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private_media")


@pytest.fixture
def client():
    return APIClient()


def test_register_to_approval_full_journey(client):
    resp = client.post(
        "/api/auth/register",
        {"email": "journey@example.com", "password": "str0ng-pass!word"},
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    client.credentials(HTTP_AUTHORIZATION=f"Token {resp.data['token']}")

    up = client.post(
        "/api/resumes/upload/",
        {"file": SimpleUploadedFile("cv.pdf", PDF_V1, content_type="application/pdf")},
        format="multipart",
    )
    assert up.status_code == status.HTTP_201_CREATED
    v1 = up.data["id"]

    ext = client.post(f"/api/resumes/versions/{v1}/extract/")
    assert ext.data["status"] == "completed"

    review_id = client.get(f"/api/resumes/extractions/{ext.data['id']}/review/").data["id"]
    patched = client.patch(
        f"/api/resumes/extractions/{ext.data['id']}/review/",
        {
            "reviewed_data": {
                "text": "raw",
                "profile": {"first_name": "Ada", "headline": "Engineer"},
            }
        },
        format="json",
    )
    assert patched.status_code == status.HTTP_200_OK

    approved = client.post(f"/api/resumes/reviews/{review_id}/approve/")
    assert approved.status_code == status.HTTP_200_OK
    assert str(approved.data["current_version_id"]) == str(v1)
    profile = client.get("/api/candidates/profile")
    assert profile.data["first_name"] == "Ada"
    assert profile.data["headline"] == "Engineer"

    up2 = client.post(
        "/api/resumes/upload/",
        {"file": SimpleUploadedFile("cv2.pdf", PDF_V2, content_type="application/pdf")},
        format="multipart",
    )
    v2 = up2.data["id"]
    ext2 = client.post(f"/api/resumes/versions/{v2}/extract/")
    review2 = client.get(f"/api/resumes/extractions/{ext2.data['id']}/review/").data["id"]
    rejected = client.post(f"/api/resumes/reviews/{review2}/reject/")
    assert rejected.status_code == status.HTTP_200_OK

    master = client.get("/api/resumes/")
    assert str(master.data["current_version_id"]) == str(v1)
    assert len(master.data["versions"]) == 2
