import uuid

from django.db import models
from django.db.models import Q
from django.conf import settings


class Resume(models.Model):
    """Master CV container; exactly one per candidate."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate_profile = models.OneToOneField(
        "candidates.CandidateProfile",
        on_delete=models.CASCADE,
        related_name="resume",
    )
    # ORM navigation FK; the same-resume invariant is enforced by the
    # composite FK added via RunSQL in the migration.
    current_version = models.ForeignKey(
        "ResumeVersion",
        null=True,
        blank=True,
        on_delete=models.RESTRICT,
        related_name="promoted_for",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "resumes"

    def __str__(self):
        return f"Resume of {self.candidate_profile.user.email}"


class ResumeVersion(models.Model):
    """Immutable uploaded CV file. Never overwritten, never updated."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name="versions")
    version_number = models.IntegerField()
    file_path = models.CharField(max_length=500)
    original_filename = models.CharField(max_length=255, blank=True, null=True)
    file_format = models.CharField(max_length=10, blank=True, null=True)
    file_size = models.BigIntegerField(blank=True, null=True)
    file_hash = models.CharField(max_length=64, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "resume_versions"
        ordering = ["version_number"]
        constraints = [
            models.UniqueConstraint(
                fields=("resume", "version_number"),
                name="uq_resume_versions_resume_version",
            ),
            # Enables the composite FK from resumes.
            models.UniqueConstraint(fields=("id", "resume"), name="uq_resume_versions_id_resume"),
        ]

    def __str__(self):
        return f"{self.resume_id} v{self.version_number}"


class ExtractionStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PROCESSING = "processing", "Processing"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"


class ResumeExtraction(models.Model):
    """Parser attempt against a resume version."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    resume_version = models.ForeignKey(
        ResumeVersion, on_delete=models.CASCADE, related_name="extractions"
    )
    attempt_number = models.IntegerField()
    extracted_data = models.JSONField(blank=True, null=True)
    parser_name = models.CharField(max_length=100, blank=True, null=True)
    parser_version = models.CharField(max_length=50, blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=ExtractionStatus.choices,
        default=ExtractionStatus.PENDING,
    )
    error_message = models.TextField(blank=True, null=True)
    started_at = models.DateTimeField(blank=True, null=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "resume_extractions"
        ordering = ["attempt_number"]
        constraints = [
            models.UniqueConstraint(
                fields=("resume_version", "attempt_number"),
                name="uq_resume_extractions_version_attempt",
            ),
            # B4: DB-level enforcement of the v3 extraction_status enum.
            # Django 5.0 uses check=; rename to condition= on the 5.2 LTS move.
            models.CheckConstraint(
                check=Q(status__in=ExtractionStatus.values),
                name="ck_resume_extractions_status",
            ),
        ]

    def __str__(self):
        return f"{self.resume_version_id} attempt {self.attempt_number}: {self.status}"


class ReviewStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    IN_REVIEW = "in_review", "In Review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class ExtractionReview(models.Model):
    """Candidate review of an extraction attempt (extraction_reviews)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    extraction = models.OneToOneField(
        ResumeExtraction, on_delete=models.CASCADE, related_name="review"
    )
    reviewed_data = models.JSONField(blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="extraction_reviews",
    )
    reviewed_at = models.DateTimeField(blank=True, null=True)
    approved_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "extraction_reviews"
        constraints = [
            models.CheckConstraint(
                check=Q(status__in=ReviewStatus.values),
                name="ck_extraction_reviews_status",
            ),
        ]

    def __str__(self):
        return f"Review for {self.extraction_id}: {self.status}"
