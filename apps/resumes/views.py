import logging

from django.http import Http404
from django.shortcuts import get_object_or_404

from drf_spectacular.utils import extend_schema

from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.resumes.models import Resume
from apps.candidates.models import CandidateProfile
from apps.resumes import services
from apps.resumes.serializers import (
    ResumeSerializer,
    ResumeUploadSerializer,
    ResumeVersionSerializer,
)
from shared.validators import UploadValidationError

logger = logging.getLogger(__name__)


class ResumeView(APIView):
    """Master resume singleton for the authenticated candidate."""

    permission_classes = [IsAuthenticated]

    def get_object(self):
        profile = get_object_or_404(CandidateProfile, user=self.request.user)
        return get_object_or_404(Resume, candidate_profile=profile)

    @extend_schema(responses={200: ResumeSerializer})
    def get(self, request):
        logger.info("Fetching master resume for user: %s", request.user.email)
        try:
            resume = self.get_object()
        except Http404:
            logger.warning(
                "Master resume (or candidate profile) not found for user: %s",
                request.user.email,
            )
            raise
        except Exception:
            logger.exception("Failed to load master resume for user: %s", request.user.email)
            return Response(
                {"detail": "Unable to fetch resume. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            data = ResumeSerializer(resume).data
        except Exception:
            logger.exception(
                "Failed to serialize master resume (pk=%s) for user: %s",
                resume.pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch resume. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Master resume fetched (pk=%s) for user: %s",
            resume.pk,
            request.user.email,
        )
        return Response(data)


class ResumeUploadView(APIView):
    """Append a new immutable resume version (never promotes to current)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request=ResumeUploadSerializer, responses={201: ResumeVersionSerializer})
    def post(self, request):
        logger.info("Resume upload requested by user: %s", request.user.email)

        serializer = ResumeUploadSerializer(data=request.data)
        # Validation errors (missing file, bad multipart, etc.) propagate as 400s.
        serializer.is_valid(raise_exception=True)

        try:
            profile = get_object_or_404(CandidateProfile, user=request.user)
        except Http404:
            logger.warning(
                "Resume upload rejected: candidate profile not found for user: %s",
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load candidate profile before resume upload for user: %s",
                request.user.email,
            )
            return Response(
                {"detail": "Unable to upload resume. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        uploaded_file = serializer.validated_data["file"]
        logger.info(
            "Resume upload file received: name=%r size=%s for user: %s",
            getattr(uploaded_file, "name", None),
            getattr(uploaded_file, "size", None),
            request.user.email,
        )

        try:
            _resume, version = services.upload_resume_version(profile, uploaded_file)
        except UploadValidationError as exc:
            logger.warning(
                "Resume upload rejected for user %s: %s",
                request.user.email,
                exc,
            )
            return Response({"file": [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)
        except APIException:
            # DRF exceptions (throttling, permission, etc.) keep their status code.
            logger.warning(
                "Resume upload rejected by DRF exception for user: %s",
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Unexpected error while uploading resume for user: %s",
                request.user.email,
            )
            return Response(
                {"detail": "Unable to upload resume. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Resume version created (pk=%s, version=%s) for user: %s",
            version.pk,
            getattr(version, "version_number", None),
            request.user.email,
        )
        return Response(
            ResumeVersionSerializer(version).data,
            status=status.HTTP_201_CREATED,
        )
