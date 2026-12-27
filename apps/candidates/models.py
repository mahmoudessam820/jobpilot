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
    summary = models.TextField(max_length=255, blank=True, null=True)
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


class Skill(models.Model):
    """Shared skill catalogue."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    category = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        db_table = "skills"

    def __str__(self):
        return self.name


class CandidateSkill(models.Model):
    """A candidate's association with a shared skill"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate_profile = models.ForeignKey(
        CandidateProfile, on_delete=models.CASCADE, related_name="skills"
    )
    skill = models.ForeignKey(Skill, on_delete=models.CASCADE, related_name="candidate_links")
    proficiency_level = models.CharField(max_length=50, blank=True, null=True)
    years_of_experience = models.IntegerField(blank=True, null=True)

    class Meta:
        db_table = "candidate_skills"
        constraints = [
            models.UniqueConstraint(
                fields=("candidate_profile", "skill"),
                name="uq_candidate_skills_profile_skill",
            )
        ]

    def __str__(self):
        return f"{self.candidate_profile.user.email}: {self.skill.name}"


class CandidateExperience(models.Model):
    """Approved work-history entry (v3 candidate_experiences)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate_profile = models.ForeignKey(
        CandidateProfile, on_delete=models.CASCADE, related_name="experiences"
    )
    job_title = models.CharField(max_length=255)
    company_name = models.CharField(max_length=255)
    start_date = models.DateField(blank=True, null=True)
    end_date = models.DateField(blank=True, null=True)
    is_current = models.BooleanField(default=False)
    description = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "candidate_experiences"
        ordering = ["-start_date"]

    def __str__(self):
        return f"{self.job_title} @ {self.company_name}"


class CandidateEducation(models.Model):
    """Approved education entry (v3 candidate_educations)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate_profile = models.ForeignKey(
        CandidateProfile, on_delete=models.CASCADE, related_name="educations"
    )
    institution = models.CharField(max_length=255)
    degree = models.CharField(max_length=255, blank=True, null=True)
    field_of_study = models.CharField(max_length=255, blank=True, null=True)
    start_date = models.DateField(blank=True, null=True)
    end_date = models.DateField(blank=True, null=True)
    is_current = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "candidate_educations"
        ordering = ["-start_date"]

    def __str__(self):
        return f"{self.degree or 'Study'} @ {self.institution}"


class CandidateCertification(models.Model):
    """Approved certification entry (v3 candidate_certifications)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate_profile = models.ForeignKey(
        CandidateProfile, on_delete=models.CASCADE, related_name="certifications"
    )
    name = models.CharField(max_length=255)
    issuing_organization = models.CharField(max_length=255, blank=True, null=True)
    issue_date = models.DateField(blank=True, null=True)
    expiry_date = models.DateField(blank=True, null=True)
    credential_id = models.CharField(max_length=255, blank=True, null=True)
    credential_url = models.CharField(max_length=500, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "candidate_certifications"
        ordering = ["name"]

    def __str__(self):
        return self.name
