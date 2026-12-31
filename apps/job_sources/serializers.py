"""JobSource request/response validation."""

import re

from rest_framework import serializers

from apps.job_sources.models import Company, JobSource
from shared.validators import ConfigSecurityError, assert_no_secret_keys, validate_public_https_url


class JobSourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobSource
        fields = (
            "id",
            "name",
            "source_type",
            "provider_key",
            "base_url",
            "is_active",
            "configuration",
            "last_synced_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "last_synced_at", "created_at", "updated_at")

    def validate_provider_key(self, value):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
            raise serializers.ValidationError("provider_key must be lowercase slug style.")
        return value

    def validate_base_url(self, value):
        if value in (None, ""):
            return value
        try:
            return validate_public_https_url(value)
        except ConfigSecurityError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_configuration(self, value):
        try:
            return assert_no_secret_keys(value or {})
        except ConfigSecurityError as exc:
            raise serializers.ValidationError(str(exc))


class _CompanyUrlFieldsMixin:
    """CO-6: public-HTTPS validation for company URL fields."""

    def validate_website_url(self, value):
        if value in (None, ""):
            return value
        try:
            return validate_public_https_url(value)
        except ConfigSecurityError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_logo_url(self, value):
        if value in (None, ""):
            return value
        try:
            return validate_public_https_url(value)
        except ConfigSecurityError as exc:
            raise serializers.ValidationError(str(exc))


class CompanyPublicSerializer(serializers.ModelSerializer):
    """Candidate-facing representation: no moderation metadata (CO-2)."""

    class Meta:
        model = Company
        fields = ("id", "name", "slug", "website_url", "logo_url", "country", "description")
        read_only_fields = fields


class CompanySubmitSerializer(_CompanyUrlFieldsMixin, serializers.Serializer):
    name = serializers.CharField(max_length=255)
    website_url = serializers.CharField(max_length=500, required=False, allow_null=True)
    logo_url = serializers.CharField(max_length=500, required=False, allow_null=True)
    country = serializers.CharField(max_length=100, required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True)

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Company name must not be empty.")
        return value


class CompanyAdminCreateSerializer(_CompanyUrlFieldsMixin, serializers.Serializer):
    name = serializers.CharField(max_length=255)
    website_url = serializers.CharField(max_length=500, required=False, allow_null=True)
    logo_url = serializers.CharField(max_length=500, required=False, allow_null=True)
    country = serializers.CharField(max_length=100, required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True)

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Company name must not be empty.")
        return value


class CompanyAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = (
            "id",
            "name",
            "slug",
            "website_url",
            "logo_url",
            "country",
            "description",
            "source_type",
            "verification_status",
            "created_by",
            "verified_by",
            "verified_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "slug",  # CO-3: immutable after creation
            "source_type",
            "verification_status",
            "created_by",
            "verified_by",
            "verified_at",
            "created_at",
            "updated_at",
        )
