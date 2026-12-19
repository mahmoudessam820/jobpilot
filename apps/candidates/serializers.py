import re
import zoneinfo

from rest_framework import serializers

from apps.candidates.models import CandidateProfile, Skill, CandidateSkill, JobPreference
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
