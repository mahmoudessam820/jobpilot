"""Resume request/response validation."""

import uuid
from typing import Optional

from rest_framework import serializers

from apps.resumes.models import (
    Resume,
    ResumeVersion,
    ResumeExtraction,
    ExtractionReview,
)


class ResumeVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResumeVersion
        fields = (
            "id",
            "version_number",
            "original_filename",
            "file_format",
            "file_size",
            "file_hash",
            "created_at",
        )
        read_only_fields = fields


class ResumeSerializer(serializers.ModelSerializer):
    versions = ResumeVersionSerializer(many=True, read_only=True)
    current_version_id = serializers.SerializerMethodField()

    class Meta:
        model = Resume
        fields = ("id", "current_version_id", "versions", "created_at", "updated_at")
        read_only_fields = fields

    def get_current_version_id(self, obj) -> Optional[uuid.UUID]:
        return obj.current_version_id  # None-safe FK id attribute


class ResumeUploadSerializer(serializers.Serializer):
    file = serializers.FileField()


class ResumeExtractionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResumeExtraction
        fields = (
            "id",
            "resume_version",
            "attempt_number",
            "status",
            "parser_name",
            "parser_version",
            "error_message",
            "extracted_data",
            "started_at",
            "completed_at",
            "created_at",
        )
        read_only_fields = fields


class ExtractionReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExtractionReview
        fields = (
            "id",
            "extraction",
            "reviewed_data",
            "status",
            "reviewed_by",
            "reviewed_at",
            "approved_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class ExtractionReviewUpdateSerializer(serializers.Serializer):
    reviewed_data = serializers.JSONField()
