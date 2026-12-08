import uuid

from django.conf import settings
from django.db import models


class CandidateProfile(models.Model):
    """Owner-scoped professional profile; exactly one per user."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="candidate_profile",
    )
    first_name = models.CharField(max_length=100, blank=True, null=True)
    last_name = models.CharField(max_length=100, blank=True, null=True)
    headline = models.CharField(max_length=255, blank=True, null=True)
    summary = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "candidate_profiles"

    def __str__(self):
        return f"Profile of {self.user.email}"


class JobPreference(models.Model):
    """One preferences row per candidate; created at onboarding."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate_profile = models.OneToOneField(
        CandidateProfile,
        on_delete=models.CASCADE,
        related_name="job_preference",
    )
    desired_job_titles = models.JSONField(default=list, blank=True)
    min_salary = models.IntegerField(blank=True, null=True)
    preferred_currency = models.CharField(max_length=10, default="USD")
    eligible_remote_countries = models.JSONField(default=list, blank=True)
    timezone_preference = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        db_table = "job_preferences"

    def __str__(self):
        return f"Preferences of {self.candidate_profile.user.email}"
