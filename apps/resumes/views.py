import logging

from django.http import Http404
from django.shortcuts import get_object_or_404

from drf_spectacular.utils import extend_schema, OpenApiResponse, OpenApiTypes

from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.resumes.models import Resume, ResumeVersion, ResumeExtraction
from apps.candidates.models import CandidateProfile
from apps.resumes import services
from apps.resumes.services import ExtractionReview
from apps.resumes.serializers import (
    ResumeExtractionSerializer,
    ResumeSerializer,
    ResumeUploadSerializer,
    ResumeVersionSerializer,
    ExtractionReviewSerializer,
    ExtractionReviewUpdateSerializer,
)
from shared.validators import UploadValidationError

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Resume View
# ---------------------------------------------------------------------------


class ResumeView(APIView):
    """Master resume singleton for the authenticated candidate."""

    permission_classes = [IsAuthenticated]

    def get_object(self):
        profile = get_object_or_404(CandidateProfile, user=self.request.user)
        return get_object_or_404(Resume, candidate_profile=profile)

    @extend_schema(
        operation_id="resume_retrieve",
        responses={
            200: ResumeSerializer,
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(description="No CandidateProfile, or no master resume yet."),
            500: OpenApiResponse(description="Resume could not be loaded or serialized."),
        },
    )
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


# ---------------------------------------------------------------------------
# Resume Upload View
# ---------------------------------------------------------------------------


class ResumeUploadView(APIView):
    """Append a new immutable resume version (never promotes to current)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        operation_id="resume_upload",
        request=ResumeUploadSerializer,  # rendered as multipart/form-data
        responses={
            201: ResumeVersionSerializer,
            400: OpenApiResponse(
                description=(
                    "Validation error (missing/invalid file), or UploadValidationError "
                    'with body `{"file": ["<reason>"]}`.'
                )
            ),
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(description="No CandidateProfile for this user."),
            500: OpenApiResponse(description="Upload failed unexpectedly."),
        },
    )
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


# ---------------------------------------------------------------------------
# Resume Version Extract View
# ---------------------------------------------------------------------------


class ResumeVersionExtractView(APIView):
    """Run a new extraction attempt against one of the candidate's versions."""

    permission_classes = [IsAuthenticated]

    def get_version(self):
        return get_object_or_404(
            ResumeVersion,
            pk=self.kwargs["pk"],
            resume__candidate_profile__user=self.request.user,
        )

    @extend_schema(
        operation_id="resume_version_extract",
        # No request body — the target is entirely identified by the URL `pk`.
        # Without this, a POST on an APIView gives drf-spectacular nothing to
        # infer from and the docs are ambiguous about whether a body is expected.
        request=None,
        responses={
            201: OpenApiResponse(
                response=ResumeExtractionSerializer,
                description=(
                    "An extraction attempt was recorded. Note: 201 means the "
                    "attempt exists, NOT that extraction succeeded — inspect "
                    "`status` on the returned object. Parser-level failures "
                    "are persisted as FAILED attempts and still return 201."
                ),
            ),
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(
                description=(
                    "Version not found — either the pk does not exist, or it "
                    "belongs to another candidate. The two cases are "
                    "intentionally indistinguishable (owner-scoped lookup)."
                )
            ),
            500: OpenApiResponse(
                description=(
                    "The attempt could not be recorded (infrastructure error: "
                    "transaction/creation failure, or the version could not be "
                    "loaded)."
                )
            ),
        },
    )
    def post(self, request, pk):
        logger.info(
            "Extraction requested: version_pk=%s user=%s",
            pk,
            request.user.email,
        )

        try:
            version = self.get_version()
        except Http404:
            # Owner-scoped lookup: a 404 here is either a non-existent pk or
            # a version owned by someone else — both intentionally indistinguishable.
            logger.warning(
                "Extraction rejected: version_pk=%s not found or not owned by user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load resume version before extraction: version_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to start extraction. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            attempt = services.run_extraction(version)
        except APIException:
            # DRF exceptions (throttling, permissions, etc.) keep their status code.
            logger.warning(
                "Extraction rejected by DRF exception: version_pk=%s user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            # run_extraction persists parser-level failures as FAILED attempts
            # and only raises for infrastructure problems (attempt creation,
            # transaction failure). A raise here means we could not even record
            # an attempt, so surface a generic 500 rather than a misleading 201.
            logger.exception(
                "Unexpected error during extraction: version_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to run extraction. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Extraction attempt created: version_pk=%s attempt_pk=%s "
            "attempt_number=%s status=%s user=%s",
            pk,
            attempt.pk,
            getattr(attempt, "attempt_number", None),
            getattr(attempt, "status", None),
            request.user.email,
        )
        return Response(
            ResumeExtractionSerializer(attempt).data,
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
# Resume Version Extractions View
# ---------------------------------------------------------------------------


class ResumeVersionExtractionsView(APIView):
    """Attempt history for one of the candidate's versions (traceability)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="resume_version_extractions_list",
        responses={
            200: ResumeExtractionSerializer(many=True),
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(
                description=(
                    "Version not found — either the pk does not exist, or it "
                    "belongs to another candidate. The two cases are "
                    "intentionally indistinguishable (owner-scoped lookup)."
                )
            ),
            500: OpenApiResponse(
                description=(
                    "Version loaded but its extraction history could not be queried or serialized."
                )
            ),
        },
    )
    def get(self, request, pk):
        logger.info(
            "Extraction history requested: version_pk=%s user=%s",
            pk,
            request.user.email,
        )

        try:
            version = get_object_or_404(
                ResumeVersion,
                pk=pk,
                resume__candidate_profile__user=self.request.user,
            )
        except Http404:
            logger.warning(
                "Extraction history rejected: version_pk=%s not found or not owned by user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load resume version before listing extractions: version_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch extraction history. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            extractions = list(version.extractions.all())
        except Exception:
            logger.exception(
                "Failed to load extractions for version_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch extraction history. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            data = ResumeExtractionSerializer(extractions, many=True).data
        except Exception:
            logger.exception(
                "Failed to serialize %d extraction(s) for version_pk=%s user=%s",
                len(extractions),
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch extraction history. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Extraction history returned: version_pk=%s count=%d user=%s",
            pk,
            len(extractions),
            request.user.email,
        )
        return Response(data)


# ---------------------------------------------------------------------------
# Extraction Review View
# ---------------------------------------------------------------------------


class ExtractionReviewView(APIView):
    """Fetch or edit the candidate's review draft for a completed extraction."""

    permission_classes = [IsAuthenticated]

    def get_extraction(self):
        return get_object_or_404(
            ResumeExtraction,
            pk=self.kwargs["pk"],
            resume_version__resume__candidate_profile__user=self.request.user,
        )

    @extend_schema(
        operation_id="extraction_review_retrieve",
        responses={
            200: OpenApiResponse(
                response=ExtractionReviewSerializer,
                description=(
                    "The review draft for this extraction. "
                    "If no review existed yet, one is **created as a DRAFT** as a "
                    "side effect of this GET (`get_or_create_review`). "
                    "Inspect `status` before issuing PATCH — only DRAFT reviews "
                    "are editable."
                ),
            ),
            400: OpenApiResponse(
                description=(
                    'Extraction is not in COMPLETED state (body `{"detail": "..."}`). '
                    "A review cannot be fetched/created for an extraction that "
                    "has not finished."
                )
            ),
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(
                description=(
                    "Extraction not found — either the pk does not exist or it "
                    "belongs to another candidate. The two cases are "
                    "intentionally indistinguishable (owner-scoped lookup)."
                )
            ),
            500: OpenApiResponse(description="Review could not be loaded, created, or serialized."),
        },
    )
    def get(self, request, pk):
        logger.info(
            "Extraction review fetch requested: extraction_pk=%s user=%s",
            pk,
            request.user.email,
        )

        try:
            extraction = self.get_extraction()
        except Http404:
            # Owner-scoped lookup: 404 covers both "doesn't exist" and
            # "owned by someone else" — intentionally indistinguishable.
            logger.warning(
                "Review fetch rejected: extraction_pk=%s not found or not owned by user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load extraction before review fetch: extraction_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            review = services.get_or_create_review(extraction, request.user)
        except ValueError as exc:
            # Expected business rejection: extraction is not COMPLETED.
            # The request context (GET vs. POST) — the handler is view-level.
            logger.warning(
                "Review fetch rejected by service: extraction_pk=%s user=%s reason=%s",
                pk,
                request.user.email,
                exc,
            )
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except APIException:
            logger.warning(
                "Review fetch rejected by DRF exception: extraction_pk=%s user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Unexpected error fetching review: extraction_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            data = ExtractionReviewSerializer(review).data
        except Exception:
            logger.exception(
                "Failed to serialize review: review_pk=%s extraction_pk=%s user=%s",
                getattr(review, "pk", None),
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Extraction review fetched: review_pk=%s extraction_pk=%s status=%s user=%s",
            getattr(review, "pk", None),
            pk,
            getattr(review, "status", None),
            request.user.email,
        )
        return Response(data)

    @extend_schema(
        operation_id="extraction_review_partial_update",
        request=ExtractionReviewUpdateSerializer,
        responses={
            200: ExtractionReviewSerializer,
            400: OpenApiResponse(
                description=(
                    "Two possible body shapes: "
                    "(1) field-keyed validation error from the serializer, e.g. "
                    '`{"reviewed_data": ["..."]}`; or '
                    '(2) business rejection as `{"detail": "..."}` when the '
                    "extraction is not COMPLETED or the review draft is already "
                    "APPROVED/REJECTED (immutable once decided)."
                )
            ),
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(
                description=(
                    "Extraction not found — either the pk does not exist or it "
                    "belongs to another candidate."
                )
            ),
            500: OpenApiResponse(description="Review could not be updated or serialized."),
        },
    )
    def patch(self, request, pk):
        logger.info(
            "Extraction review update requested: extraction_pk=%s user=%s",
            pk,
            request.user.email,
        )

        try:
            extraction = self.get_extraction()
        except Http404:
            logger.warning(
                "Review update rejected: extraction_pk=%s not found or not owned by user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load extraction before review update: extraction_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            review = services.get_or_create_review(extraction, request.user)
        except ValueError as exc:
            logger.warning(
                "Review update rejected while resolving draft: extraction_pk=%s user=%s reason=%s",
                pk,
                request.user.email,
                exc,
            )
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except APIException:
            logger.warning(
                "Review update rejected by DRF exception while resolving draft: "
                "extraction_pk=%s user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Unexpected error resolving review draft: extraction_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        serializer = ExtractionReviewUpdateSerializer(data=request.data)
        # Validation errors propagate as 400s — the standard DRF contract.
        serializer.is_valid(raise_exception=True)

        try:
            updated = services.update_review_draft(
                review,
                serializer.validated_data["reviewed_data"],
                request.user,
            )
        except ValueError as exc:
            # Expected business rejection: draft is APPROVED or REJECTED.
            logger.warning(
                "Review update rejected: review_pk=%s extraction_pk=%s status=%s user=%s reason=%s",
                getattr(review, "pk", None),
                pk,
                getattr(review, "status", None),
                request.user.email,
                exc,
            )
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except APIException:
            logger.warning(
                "Review update rejected by DRF exception: review_pk=%s user=%s",
                getattr(review, "pk", None),
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Unexpected error updating review draft: review_pk=%s extraction_pk=%s user=%s",
                getattr(review, "pk", None),
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            data = ExtractionReviewSerializer(updated).data
        except Exception:
            logger.exception(
                "Failed to serialize updated review: review_pk=%s user=%s",
                getattr(updated, "pk", None),
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Extraction review updated: review_pk=%s extraction_pk=%s status=%s user=%s",
            getattr(updated, "pk", None),
            pk,
            getattr(updated, "status", None),
            request.user.email,
        )
        return Response(data)


# ---------------------------------------------------------------------------
# Review Approve View
# ---------------------------------------------------------------------------


class ReviewApproveView(APIView):
    """Approve a review: applies the draft and promotes the version in one transaction."""

    permission_classes = [IsAuthenticated]

    def get_review(self):
        return get_object_or_404(
            ExtractionReview,
            pk=self.kwargs["pk"],
            extraction__resume_version__resume__candidate_profile__user=self.request.user,
        )

    @extend_schema(
        operation_id="review_approve",
        # No request body — the action is entirely identified by the URL pk.
        request=None,
        responses={
            200: OpenApiResponse(
                description=(
                    "Review approved: the draft was applied and the version "
                    "promoted atomically (one transaction). `current_version_id` "
                    "in the response is the **newly promoted** version — it "
                    "equals `review.extraction.resume_version.pk` and is "
                    "non-null on success."
                ),
            ),
            400: OpenApiResponse(
                description=(
                    "Two distinct body shapes: "
                    '(1) **Draft validation failure** — `{"draft": <errors>}` '
                    "where `<errors>` is the service's `DraftValidationError.errors` "
                    "(field-level validation on the review draft; render next to "
                    "the offending fields); or "
                    '(2) **Business-rule rejection** — `{"detail": "..."}` '
                    "(already-finalised review, extraction not completed, etc.)."
                )
            ),
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(
                description=(
                    "Review not found — either the pk does not exist or it "
                    "belongs to another candidate. The two cases are "
                    "intentionally indistinguishable (owner-scoped lookup)."
                )
            ),
            429: OpenApiResponse(
                description=(
                    "Throttled by the service layer — DRF `APIException` is "
                    "re-raised with its original status (e.g. `Throttled`)."
                )
            ),
            500: OpenApiResponse(
                description=(
                    "Two branches, **opposite retry semantics**: "
                    "(1) the transaction **rolled back** — nothing was applied, "
                    "safe to retry; "
                    "(2) **the approve was already committed** (draft applied "
                    "AND version promoted) and only the response serialization "
                    "failed — do **not** retry; refresh to see the current "
                    "state, because a retry hits the already-finalised 400."
                )
            ),
        },
    )
    def post(self, request, pk):
        logger.info(
            "Review approval requested: review_pk=%s user=%s",
            pk,
            request.user.email,
        )

        try:
            review = self.get_review()
        except Http404:
            # Owner-scoped lookup: 404 covers both "doesn't exist" and
            # "owned by someone else" — intentionally indistinguishable.
            logger.warning(
                "Review approval rejected: review_pk=%s not found or not owned by user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load review before approval: review_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to approve review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            review = services.approve_review(review, request.user)
        except services.DraftValidationError as exc:
            # Field-level validation failures on the draft; the service already
            # logged review_pk + errors. Add the request-side context.
            logger.warning(
                "Review approval rejected: draft validation failed review_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response({"draft": exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        except ValueError as exc:
            # Business-rule rejections: already-finalized review, extraction
            # not completed, etc. The service logged the specific status.
            logger.warning(
                "Review approval rejected: review_pk=%s user=%s reason=%s",
                pk,
                request.user.email,
                exc,
            )
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except APIException:
            # DRF exceptions from the service layer (e.g. Throttled) keep
            # their status code instead of becoming a 500.
            logger.warning(
                "Review approval rejected by DRF exception: review_pk=%s user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            # approve_review touches multiple rows in one transaction; a raise
            # here means the transaction rolled back. The service already
            # logged the traceback, so we only convert to a clean 500 body.
            logger.exception(
                "Unexpected error approving review: review_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to approve review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            payload = {
                "review": ExtractionReviewSerializer(review).data,
                "current_version_id": (review.extraction.resume_version.resume.current_version_id),
            }
        except Exception:
            # If this fails, the approval has ALREADY been committed — the
            # client gets a 500 even though the state moved. Log everything
            # needed to reconcile: review/version IDs and the acting user.
            logger.exception(
                "Approval committed but response serialization failed: "
                "review_pk=%s version_pk=%s user=%s",
                pk,
                getattr(review.extraction.resume_version, "pk", None),
                request.user.email,
            )
            return Response(
                {
                    "detail": (
                        "Review was approved, but the response could not be "
                        "built. Please refresh to see the current state."
                    )
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Review approved: review_pk=%s version_pk=%s resume_pk=%s status=%s user=%s",
            pk,
            getattr(review.extraction.resume_version, "pk", None),
            getattr(review.extraction.resume_version.resume, "pk", None),
            getattr(review, "status", None),
            request.user.email,
        )
        return Response(payload, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Review Reject View
# ---------------------------------------------------------------------------


class ReviewRejectView(APIView):
    """Reject a review: keeps the previous current version and applies nothing."""

    permission_classes = [IsAuthenticated]

    def get_review(self):
        return get_object_or_404(
            ExtractionReview,
            pk=self.kwargs["pk"],
            extraction__resume_version__resume__candidate_profile__user=self.request.user,
        )

    @extend_schema(
        operation_id="review_reject",
        request=None,
        responses={
            200: OpenApiResponse(
                description=(
                    "Review was rejected. The `current_version_id` in the "
                    "response is the resume's **previous** current version — "
                    "rejection applies nothing, so it may be `null` if no "
                    "version was ever promoted."
                ),
            ),
            400: OpenApiResponse(
                description=(
                    "Business rejection: the review is already finalised "
                    "(APPROVED or REJECTED) and cannot be rejected again. "
                    'Body: `{"detail": "..."}`.'
                )
            ),
            401: OpenApiResponse(description="Not authenticated."),
            404: OpenApiResponse(
                description=(
                    "Review not found — either the pk does not exist or it "
                    "belongs to another candidate. The two cases are "
                    "intentionally indistinguishable (owner-scoped lookup)."
                )
            ),
            429: OpenApiResponse(
                description=(
                    "Throttled by the service layer (DRF `APIException` is "
                    "re-raised with its original status)."
                )
            ),
            500: OpenApiResponse(
                description=(
                    "Two branches return 500 and they **must not be treated "
                    "alike**: "
                    "(1) the reject failed and rolled back — safe to retry; "
                    "(2) **the reject was already committed and only the "
                    "response serialization failed** — do **not** retry, "
                    "refresh the resource instead. Retrying case (2) will hit "
                    "the already-finalised 400 path."
                )
            ),
        },
    )
    def post(self, request, pk):
        logger.info(
            "Review rejection requested: review_pk=%s user=%s",
            pk,
            request.user.email,
        )

        try:
            review = self.get_review()
        except Http404:
            # Owner-scoped lookup: 404 covers both "doesn't exist" and
            # "owned by someone else" — intentionally indistinguishable.
            logger.warning(
                "Review rejection rejected: review_pk=%s not found or not owned by user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load review before rejection: review_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to reject review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            review = services.reject_review(review, request.user)
        except ValueError as exc:
            # Business-rule rejection: already-finalized review. The service
            # logged the specific status; this line adds request-side context.
            logger.warning(
                "Review rejection rejected: review_pk=%s user=%s reason=%s",
                pk,
                request.user.email,
                exc,
            )
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except APIException:
            # DRF exceptions from the service layer (e.g. Throttled) keep
            # their status code instead of becoming a 500.
            logger.warning(
                "Review rejection rejected by DRF exception: review_pk=%s user=%s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            # reject_review is a single-row transaction; a raise here means
            # it rolled back. The service already logged the traceback, so we
            # only convert to a clean 500 body.
            logger.exception(
                "Unexpected error rejecting review: review_pk=%s user=%s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to reject review. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            payload = {
                "review": ExtractionReviewSerializer(review).data,
                "current_version_id": (review.extraction.resume_version.resume.current_version_id),
            }
        except Exception:
            # By this point the rejection has ALREADY been committed. A plain
            # 500 would mislead the client into thinking the reject failed
            # (and possibly retrying — hitting the "already finalized" path).
            # Log everything needed to reconcile and tell the client the
            # state has moved.
            logger.exception(
                "Rejection committed but response serialization failed: "
                "review_pk=%s version_pk=%s user=%s",
                pk,
                getattr(review.extraction.resume_version, "pk", None),
                request.user.email,
            )
            return Response(
                {
                    "detail": (
                        "Review was rejected, but the response could not be "
                        "built. Please refresh to see the current state."
                    )
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Review rejected: review_pk=%s version_pk=%s resume_pk=%s status=%s user=%s",
            pk,
            getattr(review.extraction.resume_version, "pk", None),
            getattr(review.extraction.resume_version.resume, "pk", None),
            getattr(review, "status", None),
            request.user.email,
        )
        return Response(payload, status=status.HTTP_200_OK)
