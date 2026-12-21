import uuid

from django.db import models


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
