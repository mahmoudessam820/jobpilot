"""Job-source registry models."""

import uuid

from django.db import models
from django.db.models import Q


class SourceType(models.TextChoices):
    PUBLIC_API = "public_api", "Public API"
    ATS = "ats", "ATS"
    MANUAL = "manual", "Manual"


class JobSource(models.Model):
    """Provider-level source definition; one record per provider (v3)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    source_type = models.CharField(max_length=20, choices=SourceType.choices)
    provider_key = models.CharField(max_length=100, unique=True)
    base_url = models.CharField(max_length=500, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    configuration = models.JSONField(default=dict, blank=True)
    last_synced_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "job_sources"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                check=Q(source_type__in=SourceType.values),
                name="ck_job_sources_source_type",
            ),
        ]

    def __str__(self):
        return self.name
