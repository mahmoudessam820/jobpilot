from django.db import transaction

from apps.candidates.models import CandidateProfile, JobPreference


@transaction.atomic
def create_onboarding_records(user):
    """Create the empty profile and preferences row for a newly registered user."""
    profile = CandidateProfile.objects.create(user=user)
    JobPreference.objects.create(candidate_profile=profile)
    return profile
