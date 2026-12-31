"""Job-source registry models."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class SourceType(models.TextChoices):
    PUBLIC_API = "public_api", "Public API"
    ATS = "ats", "ATS"
    MANUAL = "manual", "Manual"


class CompanySourceType(models.TextChoices):
    CURATED = "curated", "Curated"
    USER_SUBMITTED = "user_submitted", "User Submitted"


class CompanyVerificationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    VERIFIED = "verified", "Verified"
    REJECTED = "rejected", "Rejected"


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


class Company(models.Model):
    """Shared company registry with origin and verification metadata (v3)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True, allow_unicode=False)
    website_url = models.CharField(max_length=500, blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    logo_url = models.CharField(max_length=500, blank=True, null=True)
    country = models.CharField(max_length=100, blank=True, null=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="companies_created",
    )
    source_type = models.CharField(
        max_length=20, choices=CompanySourceType.choices, default=CompanySourceType.CURATED
    )
    verification_status = models.CharField(
        max_length=20,
        choices=CompanyVerificationStatus.choices,
        default=CompanyVerificationStatus.PENDING,
    )
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="companies_verified",
    )
    verified_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "companies"
        ordering = ["name"]
        indexes = [
            models.Index(fields=["name"], name="idx_companies_name"),
            models.Index(fields=["verification_status"], name="idx_companies_verification"),
        ]
        constraints = [
            models.CheckConstraint(
                check=Q(source_type__in=CompanySourceType.values),
                name="ck_companies_source_type",
            ),
            models.CheckConstraint(
                check=Q(verification_status__in=CompanyVerificationStatus.values),
                name="ck_companies_verification_status",
            ),
        ]

    @property
    def is_verified(self):
        return self.verification_status == CompanyVerificationStatus.VERIFIED

    def __str__(self):
        return self.name
