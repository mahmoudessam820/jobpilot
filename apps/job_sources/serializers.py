"""JobSource request/response validation."""

import re

from rest_framework import serializers

from apps.job_sources.models import JobSource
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
