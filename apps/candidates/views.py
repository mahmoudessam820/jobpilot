import logging

from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import get_object_or_404

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)

from rest_framework import generics, status
from rest_framework.exceptions import ValidationError, APIException
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.candidates.models import CandidateProfile, CandidateSkill, Skill, JobPreference
from apps.candidates.serializers import (
    CandidateProfileSerializer,
    CandidateSkillCreateSerializer,
    CandidateSkillSerializer,
    CandidateSkillUpdateSerializer,
    SkillSerializer,
    JobPreferenceSerializer,
)
from shared.permissions import IsOwner


logger = logging.getLogger(__name__)


class ProfileView(APIView):
    """Me-style singleton endpoint for a candidate's own profile.
    Rather than exposing /candidates/{id}/ (where a user could tamper with the UUID to access someone else's data — an IDOR vulnerability).

    This view:
    - Resolves the target object from request.user — there is no identifier in the URL at all.
    - Exposes only GET, PATCH for the authenticated candidate themselves.

    it's a self-scoped read/update endpoint that removes the attack surface of object-ID swapping and enforces that the authenticated user can only ever touch their own profile.
    """

    # Any unauthenticated request is rejected with 401/403 before the handler runs.
    permission_classes = [IsAuthenticated]

    def get_object(self):
        """Resolve the authenticated user's profile, or raise Http404."""
        try:
            return get_object_or_404(CandidateProfile, user=self.request.user)
        except Http404:
            # A missing profile for an authenticated user is usually a data-integrity
            # issue or onboarding bug — worth a warning, not an error.
            logger.warning(
                "Candidate profile lookup failed: no profile for user_id=%s",
                self.request.user.pk,
            )
            raise

    @extend_schema(
        responses={200: CandidateProfileSerializer},
        description="Retrieve the authenticated candidate's own profile.",
    )
    def get(self, request):
        profile = self.get_object()
        logger.info(
            "Candidate profile retrieved: user_id=%s profile_id=%s",
            request.user.pk,
            profile.pk,
        )
        return Response(CandidateProfileSerializer(profile).data)

    @extend_schema(
        request=CandidateProfileSerializer,
        responses={200: CandidateProfileSerializer},
        description="Update the authenticated candidate's own profile. Accepts partial payloads; omitted fields are not nulled.",
    )
    def patch(self, request):
        profile = self.get_object()
        serializer = CandidateProfileSerializer(profile, data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError:
            # Log which fields failed, never the submitted values.
            logger.warning(
                "Candidate profile update rejected: user_id=%s invalid_fields=%s",
                request.user.pk,
                list(serializer.errors.keys()),
            )
            raise
        serializer.save()
        logger.info(
            "Candidate profile updated: user_id=%s profile_id=%s updated_fields=%s",
            request.user.pk,
            profile.pk,
            list(serializer.validated_data.keys()),
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


@extend_schema_view(
    get=extend_schema(
        summary="Search the shared skill catalogue",
        parameters=[
            OpenApiParameter(
                name="search",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description="Case-insensitive substring match against `name` or `category`.",
            ),
        ],
        responses={200: SkillSerializer(many=True)},
    ),
)
class SkillCatalogView(generics.ListAPIView):
    """Read-only shared skill catalogue with name/category search."""

    permission_classes = [IsAuthenticated]
    serializer_class = SkillSerializer

    queryset = Skill.objects.all().order_by("name")

    filter_backends = [SearchFilter]
    search_fields = ["name", "category"]

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        # DEBUG: this endpoint is hit frequently (e.g. as a typeahead),
        # so keep it out of INFO/notice-level logs.
        if isinstance(response.data, list):
            result_count = len(response.data)
        else:  # paginated response
            result_count = response.data.get("count")
        logger.debug(
            "Skill catalogue searched: user_id=%s search=%r results=%s",
            request.user.pk,
            request.query_params.get("search", ""),
            result_count,
        )
        return response


@extend_schema_view(
    get=extend_schema(
        summary="List the candidate's skill associations",
        responses={200: CandidateSkillSerializer(many=True)},
    ),
    post=extend_schema(
        summary="Attach a skill to the candidate's profile",
        request=CandidateSkillCreateSerializer,
        responses={201: CandidateSkillSerializer},
    ),
)
class CandidateSkillListView(generics.ListCreateAPIView):
    """Owner-scoped list/create of the candidate's skill associations."""

    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        try:
            profile = get_object_or_404(CandidateProfile, user=self.request.user)
        except Http404:
            logger.warning(
                "Skill list requested without a candidate profile: user_id=%s",
                self.request.user.pk,
            )
            raise
        return CandidateSkill.objects.filter(candidate_profile=profile).select_related("skill")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CandidateSkillCreateSerializer
        return CandidateSkillSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        candidate_profile = getattr(self.request.user, "candidate_profile", None)
        if candidate_profile is None:
            logger.warning(
                "CandidateSkill serializer context missing profile: user_id=%s",
                self.request.user.pk,
            )
        context["candidate_profile"] = candidate_profile
        return context

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        if isinstance(response.data, list):
            result_count = len(response.data)
        else:  # paginated response
            result_count = response.data.get("count")
        logger.debug(
            "Candidate skill associations listed: user_id=%s count=%s",
            request.user.pk,
            result_count,
        )
        return response

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError:
            logger.warning(
                "Skill association creation rejected: user_id=%s errors=%s",
                request.user.pk,
                list(serializer.errors.keys()),
            )
            raise
        instance = serializer.save()
        logger.info(
            "Skill association created: id=%s candidate_profile_id=%s skill_id=%s user_id=%s",
            instance.pk,
            instance.candidate_profile_id,
            instance.skill_id,
            request.user.pk,
        )
        return Response(CandidateSkillSerializer(instance).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    get=extend_schema(
        summary="Retrieve a candidate skill association",
        responses={200: CandidateSkillSerializer},
    ),
    put=extend_schema(
        summary="Replace a candidate skill association",
        request=CandidateSkillUpdateSerializer,
        responses={200: CandidateSkillSerializer},
    ),
    patch=extend_schema(
        summary="Partially update a candidate skill association",
        request=CandidateSkillUpdateSerializer,
        responses={200: CandidateSkillSerializer},
    ),
    delete=extend_schema(
        summary="Remove a skill from the candidate's profile",
        responses={204: OpenApiResponse(description="Association deleted.")},
    ),
)
class CandidateSkillDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Owner-scoped detail route; swapped UUIDs return 404 (queryset) and
    IsOwner is the second authorization layer (architecture §9)."""

    permission_classes = [IsAuthenticated, IsOwner]
    serializer_class = CandidateSkillSerializer

    def get_queryset(self):
        return CandidateSkill.objects.filter(
            candidate_profile__user=self.request.user
        ).select_related("skill")

    def get_object(self):
        try:
            return super().get_object()
        except Http404:
            # Queryset is already user-scoped, so a 404 here is either a stale
            # link or a swapped-UUID probe. Worth flagging at WARNING.
            logger.warning(
                "CandidateSkill not found or not owned: pk=%s user_id=%s",
                self.kwargs.get("pk"),
                self.request.user.pk,
            )
            raise

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return CandidateSkillUpdateSerializer
        return CandidateSkillSerializer

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        logger.debug(
            "CandidateSkill retrieved: id=%s user_id=%s",
            instance.pk,
            request.user.pk,
        )
        return Response(self.get_serializer(instance).data)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError:
            logger.warning(
                "CandidateSkill update rejected: id=%s user_id=%s invalid_fields=%s",
                instance.pk,
                request.user.pk,
                list(serializer.errors.keys()),
            )
            raise
        serializer.save()
        logger.info(
            "CandidateSkill updated: id=%s user_id=%s updated_fields=%s",
            instance.pk,
            request.user.pk,
            list(serializer.validated_data.keys()),
        )
        return Response(CandidateSkillSerializer(instance).data)

    def perform_destroy(self, instance):
        # Log before deletion so the IDs are still readable if delete fails.
        logger.info(
            "CandidateSkill deleted: id=%s candidate_profile_id=%s skill_id=%s user_id=%s",
            instance.pk,
            instance.candidate_profile_id,
            instance.skill_id,
            self.request.user.pk,
        )
        instance.delete()


class PreferencesView(APIView):
    """Singleton access to the authenticated candidate's job preferences.

    Resolved from the authenticated user; no identifier accepted, so there is
    nothing to swap. PUT is an alias of PATCH (no implicit nulling).
    """

    permission_classes = [IsAuthenticated]

    def get_object(self):
        profile = get_object_or_404(CandidateProfile, user=self.request.user)
        return get_object_or_404(JobPreference, candidate_profile=profile)

    @extend_schema(
        operation_id="preferences_retrieve",
        responses={
            200: JobPreferenceSerializer,
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(description="No CandidateProfile, or no JobPreference yet."),
            500: OpenApiResponse(description="Unexpected server error."),
        },
        description=(
            "Retrieve the authenticated candidate's job preferences. "
            "Resolved from `request.user`; the URL carries no identifier."
        ),
    )
    def get(self, request):
        logger.info("Fetching preferences for user: %s", request.user.email)
        try:
            prefs = self.get_object()
            data = JobPreferenceSerializer(prefs).data
        except Http404:
            logger.warning("Preferences not found for user: %s", request.user.email)
            raise
        except Exception:
            logger.exception("Failed to fetch preferences for user: %s", request.user.email)
            return Response(
                {"detail": "Unable to fetch preferences. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info("Preferences fetched for user: %s", request.user.email)
        return Response(data)

    @extend_schema(
        operation_id="preferences_partial_update",
        # partial=True is a runtime instance flag — the class-level serializer
        # would otherwise mark every field `required: true`.
        request=JobPreferenceSerializer(partial=True),
        responses={
            200: JobPreferenceSerializer,
            400: OpenApiResponse(
                description="Validation error, or update conflicts with existing data."
            ),
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(description="No CandidateProfile, or no JobPreference yet."),
            500: OpenApiResponse(description="Unexpected server error."),
        },
    )
    def patch(self, request):
        logger.info("Preferences update requested for user: %s", request.user.email)

        try:
            prefs = self.get_object()
        except Http404:
            logger.warning(
                "Preferences not found before update for user: %s",
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load preferences before update for user: %s",
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update preferences. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        serializer = JobPreferenceSerializer(prefs, data=request.data, partial=True)
        # Validation errors propagate as 400s.
        serializer.is_valid(raise_exception=True)

        try:
            serializer.save()
        except APIException:
            logger.warning("Preferences update rejected for user: %s", request.user.email)
            raise
        except IntegrityError:
            logger.warning(
                "Preferences update conflict (IntegrityError) for user: %s",
                request.user.email,
                exc_info=True,
            )
            return Response(
                {"detail": "Preferences update conflicts with existing data."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception:
            logger.exception(
                "Unexpected error updating preferences for user: %s",
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update preferences. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info("Preferences updated for user: %s", request.user.email)
        return Response(serializer.data)

    @extend_schema(
        operation_id="preferences_put",
        # PUT is implemented as an alias for PATCH; declare the same
        # partial body so the schema matches what the endpoint accepts.
        request=JobPreferenceSerializer(partial=True),
        responses={
            200: JobPreferenceSerializer,
            400: OpenApiResponse(
                description="Validation error, or update conflicts with existing data."
            ),
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(description="No CandidateProfile, or no JobPreference yet."),
            500: OpenApiResponse(description="Unexpected server error."),
        },
        description=("Alias of PATCH — accepts partial payloads; omitted fields are not nulled."),
    )
    def put(self, request):
        return self.patch(request)
