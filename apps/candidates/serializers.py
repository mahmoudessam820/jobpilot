import re
import zoneinfo

from rest_framework import serializers

from apps.candidates.models import (
    CandidateProfile,
    Skill,
    CandidateSkill,
    JobPreference,
    CandidateExperience,
    CandidateEducation,
    CandidateCertification,
)
from apps.candidates.services import normalize_skill_name


class CandidateProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = CandidateProfile
        fields = (
            "id",
            "first_name",
            "last_name",
            "headline",
            "summary",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class SkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = Skill
        fields = ("id", "name", "category")


class CandidateSkillSerializer(serializers.ModelSerializer):
    skill = SkillSerializer(read_only=True)

    class Meta:
        model = CandidateSkill
        fields = ("id", "skill", "proficiency_level", "years_of_experience")
        read_only_fields = ("id",)


class CandidateSkillCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    proficiency_level = serializers.CharField(max_length=50, required=False, allow_null=True)
    years_of_experience = serializers.IntegerField(min_value=0, required=False, allow_null=True)

    def validate(self, attrs):
        profile = self.context.get("candidate_profile")
        if profile is None:
            raise serializers.ValidationError("No candidate profile for this account.")
        clean = normalize_skill_name(attrs["name"])
        if not clean:
            raise serializers.ValidationError({"name": "Skill name must not be empty."})
        existing = Skill.objects.filter(name__iexact=clean).first()
        if (
            existing
            and CandidateSkill.objects.filter(candidate_profile=profile, skill=existing).exists()
        ):
            raise serializers.ValidationError({"name": "This skill is already in your profile."})
        attrs["normalized_name"] = clean
        return attrs

    def create(self, validated_data):
        from apps.candidates.services import add_candidate_skill

        return add_candidate_skill(
            self.context["candidate_profile"],
            validated_data["normalized_name"],
            validated_data.get("proficiency_level"),
            validated_data.get("years_of_experience"),
        )


class CandidateSkillUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = CandidateSkill
        fields = ("proficiency_level", "years_of_experience")


class JobPreferenceSerializer(serializers.ModelSerializer):
    """Preferences with app-level validation (Day 13; v3 stores plain JSONB)."""

    class Meta:
        model = JobPreference
        fields = (
            "id",
            "desired_job_titles",
            "min_salary",
            "preferred_currency",
            "eligible_remote_countries",
            "timezone_preference",
        )
        read_only_fields = ("id",)

    def validate_desired_job_titles(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Must be a list of job titles.")
        if len(value) > 20:
            raise serializers.ValidationError("At most 20 job titles are allowed.")
        cleaned = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise serializers.ValidationError("Each job title must be a non-empty string.")
            title = item.strip()
            if len(title) > 100:
                raise serializers.ValidationError("Each job title must be 100 characters or fewer.")
            cleaned.append(title)
        return cleaned

    def validate_eligible_remote_countries(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Must be a list of country codes.")
        if len(value) > 50:
            raise serializers.ValidationError("At most 50 country codes are allowed.")
        cleaned = []
        for item in value:
            if not isinstance(item, str) or not re.fullmatch(r"[A-Za-z]{2}", item.strip()):
                raise serializers.ValidationError(
                    "Each country must be a two-letter code, e.g. 'EG'."
                )
            cleaned.append(item.strip().upper())
        return cleaned

    def validate_min_salary(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError("Minimum salary cannot be negative.")
        return value

    def validate_preferred_currency(self, value):
        if value is None:
            return value
        if not re.fullmatch(r"[A-Za-z]{3}", value.strip()):
            raise serializers.ValidationError("Currency must be a three-letter code, e.g. 'USD'.")
        return value.strip().upper()

    def validate_timezone_preference(self, value):
        if value is None:
            return value
        if not isinstance(value, str):
            raise serializers.ValidationError("Timezone must be an IANA name string.")
        try:
            zoneinfo.ZoneInfo(value)
        except (ValueError, KeyError, TypeError):
            raise serializers.ValidationError("Unknown IANA timezone name.")
        return value


class _DateRangeMixin:
    """Shared date sanity rules (app-level; v3 defines no DB checks)."""

    def validate(self, attrs):
        attrs = super().validate(attrs)
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError("end_date cannot be before start_date.")
        return attrs


class CandidateExperienceSerializer(_DateRangeMixin, serializers.ModelSerializer):
    class Meta:
        model = CandidateExperience
        fields = (
            "id",
            "job_title",
            "company_name",
            "start_date",
            "end_date",
            "is_current",
            "description",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        is_current = attrs.get("is_current", getattr(self.instance, "is_current", False))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if is_current and end:
            raise serializers.ValidationError("A current role cannot have an end_date.")
        return attrs


class CandidateEducationSerializer(_DateRangeMixin, serializers.ModelSerializer):
    class Meta:
        model = CandidateEducation
        fields = (
            "id",
            "institution",
            "degree",
            "field_of_study",
            "start_date",
            "end_date",
            "is_current",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        is_current = attrs.get("is_current", getattr(self.instance, "is_current", False))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if is_current and end:
            raise serializers.ValidationError("A current program cannot have an end_date.")
        return attrs


class CandidateCertificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CandidateCertification
        fields = (
            "id",
            "name",
            "issuing_organization",
            "issue_date",
            "expiry_date",
            "credential_id",
            "credential_url",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        issued = attrs.get("issue_date", getattr(self.instance, "issue_date", None))
        expires = attrs.get("expiry_date", getattr(self.instance, "expiry_date", None))
        if issued and expires and expires < issued:
            raise serializers.ValidationError("expiry_date cannot be before issue_date.")
        return attrs


class ProfileDraftSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=100, required=False, allow_null=True)
    last_name = serializers.CharField(max_length=100, required=False, allow_null=True)
    headline = serializers.CharField(max_length=255, required=False, allow_null=True)
    summary = serializers.CharField(required=False, allow_null=True)


class SkillDraftSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    proficiency_level = serializers.CharField(max_length=50, required=False, allow_null=True)
    years_of_experience = serializers.IntegerField(min_value=0, required=False, allow_null=True)


class ExperienceDraftSerializer(serializers.Serializer):
    job_title = serializers.CharField(max_length=255)
    company_name = serializers.CharField(max_length=255)
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)
    is_current = serializers.BooleanField(required=False, default=False)
    description = serializers.CharField(required=False, allow_null=True)

    def validate(self, attrs):
        start, end = attrs.get("start_date"), attrs.get("end_date")
        if start and end and end < start:
            raise serializers.ValidationError("end_date cannot be before start_date.")
        if attrs.get("is_current") and end:
            raise serializers.ValidationError("A current role cannot have an end_date.")
        return attrs


class EducationDraftSerializer(serializers.Serializer):
    institution = serializers.CharField(max_length=255)
    degree = serializers.CharField(max_length=255, required=False, allow_null=True)
    field_of_study = serializers.CharField(max_length=255, required=False, allow_null=True)
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)
    is_current = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        start, end = attrs.get("start_date"), attrs.get("end_date")
        if start and end and end < start:
            raise serializers.ValidationError("end_date cannot be before start_date.")
        if attrs.get("is_current") and end:
            raise serializers.ValidationError("A current program cannot have an end_date.")
        return attrs


class CertificationDraftSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    issuing_organization = serializers.CharField(max_length=255, required=False, allow_null=True)
    issue_date = serializers.DateField(required=False, allow_null=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    credential_id = serializers.CharField(max_length=255, required=False, allow_null=True)
    credential_url = serializers.URLField(max_length=500, required=False, allow_null=True)

    def validate(self, attrs):
        issued, expires = attrs.get("issue_date"), attrs.get("expiry_date")
        if issued and expires and expires < issued:
            raise serializers.ValidationError("expiry_date cannot be before issue_date.")
        return attrs


class ApprovalDraftSerializer(serializers.Serializer):
    """Validates the reviewed_data contract applied at approval (Day 19).

    Keys present replace the corresponding collection; absent keys leave
    existing candidate data untouched. Unknown keys (e.g. raw "text") are
    ignored and never applied.
    """

    profile = ProfileDraftSerializer(required=False)
    skills = SkillDraftSerializer(many=True, required=False)
    experience = ExperienceDraftSerializer(many=True, required=False)
    education = EducationDraftSerializer(many=True, required=False)
    certifications = CertificationDraftSerializer(many=True, required=False)

    def validate_skills(self, value):
        seen = set()
        for item in value:
            key = item["name"].strip().lower()
            if key in seen:
                raise serializers.ValidationError(
                    "Duplicate skill names are not allowed in one draft."
                )
            seen.add(key)
        return value
