import re

from django.db import transaction

from apps.candidates.models import CandidateProfile, JobPreference, Skill, CandidateSkill


_WHITESPACE = re.compile(r"\s+")


def normalize_skill_name(name):
    return _WHITESPACE.sub(" ", name).strip()


@transaction.atomic
def create_onboarding_records(user):
    """Create the empty profile and preferences row for a newly registered user."""
    profile = CandidateProfile.objects.create(user=user)
    JobPreference.objects.create(candidate_profile=profile)
    return profile


@transaction.atomic
def add_candidate_skill(candidate_profile, name, proficiency_level=None, years_of_experience=None):
    """Resolve (or create) the shared skill, then associate it with the profile."""
    clean = normalize_skill_name(name)
    skill = Skill.objects.filter(name__iexact=clean).first()
    if skill is None:
        skill = Skill.objects.create(name=clean)
    return CandidateSkill.objects.create(
        candidate_profile=candidate_profile,
        skill=skill,
        proficiency_level=proficiency_level,
        years_of_experience=years_of_experience,
    )
