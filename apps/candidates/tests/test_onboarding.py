import pytest

from django.contrib.auth import get_user_model
from django.db import IntegrityError

from rest_framework import status
from rest_framework.test import APIClient

from apps.candidates.models import CandidateProfile, JobPreference
from apps.candidates.services import create_onboarding_records

User = get_user_model()

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


def test_registration_creates_empty_profile_and_preferences(client):
    resp = client.post(
        "/api/auth/register",
        {"email": "onboard@example.com", "password": "str0ng-pass!word"},
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED
    user = User.objects.get(email="onboard@example.com")
    profile = CandidateProfile.objects.get(user=user)
    assert profile.first_name is None and profile.summary is None
    prefs = JobPreference.objects.get(candidate_profile=profile)
    assert prefs.preferred_currency == "USD"
    assert prefs.desired_job_titles == []
    assert prefs.eligible_remote_countries == []


def test_create_onboarding_records_direct():
    user = User.objects.create_user("direct@example.com", "str0ng-pass!word")
    profile = create_onboarding_records(user)
    assert profile.user == user
    assert JobPreference.objects.filter(candidate_profile=profile).exists()


def test_one_profile_per_user_constraint():
    user = User.objects.create_user("dup@example.com", "str0ng-pass!word")
    create_onboarding_records(user)
    with pytest.raises(IntegrityError):
        CandidateProfile.objects.create(user=user)
