from rest_framework import serializers

from apps.candidates.models import CandidateProfile, Skill, CandidateSkill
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
