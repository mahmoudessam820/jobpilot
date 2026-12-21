"""Resume request/response validation."""

from rest_framework import serializers

from apps.resumes.models import Resume, ResumeVersion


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

    def get_current_version_id(self, obj):
        return obj.current_version_id  # None-safe FK id attribute


class ResumeUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
