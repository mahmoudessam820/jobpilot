"""JobSource management API."""

import logging

from django.http import Http404

from rest_framework import generics
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.filters import SearchFilter
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from apps.job_sources.models import JobSource, Company, CompanyVerificationStatus
from apps.job_sources import services
from apps.job_sources.serializers import (
    JobSourceSerializer,
    CompanyAdminCreateSerializer,
    CompanyAdminSerializer,
    CompanyPublicSerializer,
    CompanySubmitSerializer,
)

logger = logging.getLogger(__name__)


class JobSourceListView(generics.ListCreateAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = JobSourceSerializer
    queryset = JobSource.objects.all()

    def list(self, request, *args, **kwargs):
        logger.info("JobSource list requested by admin user: %s", request.user.email)
        try:
            response = super().list(request, *args, **kwargs)
        except APIException:
            # DRF exceptions (filtering, pagination, throttling, …) keep
            # their proper status codes.
            logger.warning(
                "JobSource list rejected by DRF exception for admin user: %s",
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to list JobSources for admin user: %s",
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch job sources. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info("JobSource list returned to admin user: %s", request.user.email)
        return response

    def create(self, request, *args, **kwargs):
        logger.info("JobSource create requested by admin user: %s", request.user.email)

        serializer = self.get_serializer(data=request.data)
        # Validation errors propagate as 400s — the standard DRF contract.
        serializer.is_valid(raise_exception=True)

        try:
            self.perform_create(serializer)
        except APIException:
            logger.warning(
                "JobSource create rejected by DRF exception for admin user: %s",
                request.user.email,
            )
            raise
        except Exception:
            # JobSource rows are referenced by jobs; a failure here (unique
            # constraint, DB error, etc.) rolls back the create and must be
            # logged with a traceback so the cause is diagnosable.
            logger.exception(
                "Failed to create JobSource for admin user: %s",
                request.user.email,
            )
            return Response(
                {"detail": "Unable to create job source. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "JobSource created (pk=%s) by admin user: %s",
            getattr(serializer.instance, "pk", None),
            request.user.email,
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class JobSourceDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = JobSourceSerializer
    queryset = JobSource.objects.all()

    def retrieve(self, request, *args, **kwargs):
        logger.info(
            "JobSource retrieve requested (pk=%s) by admin user: %s",
            kwargs.get("pk"),
            request.user.email,
        )
        try:
            response = super().retrieve(request, *args, **kwargs)
        except Http404:
            logger.warning(
                "JobSource not found (pk=%s) for admin user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except APIException:
            logger.warning(
                "JobSource retrieve rejected by DRF exception (pk=%s) for admin user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to retrieve JobSource (pk=%s) for admin user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch job source. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "JobSource retrieved (pk=%s) by admin user: %s",
            kwargs.get("pk"),
            request.user.email,
        )
        return response

    def update(self, request, *args, **kwargs):
        logger.info(
            "JobSource update requested (pk=%s) by admin user: %s",
            kwargs.get("pk"),
            request.user.email,
        )

        try:
            instance = self.get_object()
        except Http404:
            logger.warning(
                "JobSource not found for update (pk=%s) for admin user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load JobSource (pk=%s) before update for admin user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update job source. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        partial = kwargs.pop("partial", False)
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        # Validation errors propagate as 400s — the standard DRF contract.
        serializer.is_valid(raise_exception=True)

        try:
            self.perform_update(serializer)
        except APIException:
            logger.warning(
                "JobSource update rejected by DRF exception (pk=%s) for admin user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to update JobSource (pk=%s) for admin user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update job source. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "JobSource updated (pk=%s) by admin user: %s",
            getattr(instance, "pk", None),
            request.user.email,
        )
        return Response(serializer.data)


class CompanyListView(generics.ListCreateAPIView):
    """Candidates see verified companies only; submissions enter moderation."""

    permission_classes = [IsAuthenticated]
    serializer_class = CompanyPublicSerializer
    filter_backends = [SearchFilter]
    search_fields = ["name"]

    def get_queryset(self):
        return Company.objects.filter(verification_status=CompanyVerificationStatus.VERIFIED)

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CompanySubmitSerializer
        return CompanyPublicSerializer

    def list(self, request, *args, **kwargs):
        logger.info(
            "Company listing requested by user: %s search=%r",
            request.user.email,
            request.query_params.get("search", ""),
        )
        try:
            response = super().list(request, *args, **kwargs)
        except APIException:
            logger.warning(
                "Company listing rejected by DRF exception for user: %s",
                request.user.email,
            )
            raise
        except Exception:
            logger.exception("Failed to list companies for user: %s", request.user.email)
            return Response(
                {"detail": "Unable to fetch companies. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        logger.info("Company listing returned for user: %s", request.user.email)
        return response

    def create(self, request, *args, **kwargs):
        logger.info("Company submission requested by user: %s", request.user.email)

        serializer = CompanySubmitSerializer(data=request.data)
        # Validation errors propagate as 400s — standard DRF contract.
        serializer.is_valid(raise_exception=True)

        try:
            company = services.submit_company(
                submitted_by=request.user, **serializer.validated_data
            )
        except APIException:
            logger.warning(
                "Company submission rejected by DRF exception for user: %s",
                request.user.email,
            )
            raise
        except Exception:
            # submit_company is atomic; any raise here rolls back the create
            # (e.g. a slug race hitting IntegrityError). Log with traceback
            # so the cause is diagnosable — the user sees a generic 500.
            logger.exception("Company submission failed for user: %s", request.user.email)
            return Response(
                {"detail": "Unable to submit company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Company submitted: company_pk=%s name=%r submitted_by=%s",
            company.pk,
            company.name,
            request.user.email,
        )
        return Response(CompanyPublicSerializer(company).data, status=201)


class CompanyDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CompanyPublicSerializer
    queryset = Company.objects.filter(verification_status=CompanyVerificationStatus.VERIFIED)

    def retrieve(self, request, *args, **kwargs):
        logger.info(
            "Company detail requested (pk=%s) by user: %s",
            kwargs.get("pk"),
            request.user.email,
        )
        try:
            response = super().retrieve(request, *args, **kwargs)
        except Http404:
            # Owner-agnostic filter: the lookup only finds VERIFIED companies,
            # so a 404 also covers "exists but pending/rejected" — intentionally
            # indistinguishable from "doesn't exist".
            logger.warning(
                "Company detail not found or not verified (pk=%s) for user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except APIException:
            logger.warning(
                "Company detail rejected by DRF exception (pk=%s) for user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to retrieve company (pk=%s) for user: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        logger.info(
            "Company detail returned (pk=%s) to user: %s",
            kwargs.get("pk"),
            request.user.email,
        )
        return response


class CompanyAdminListView(generics.ListCreateAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = CompanyAdminSerializer
    queryset = Company.objects.all()
    filter_backends = [SearchFilter]
    search_fields = ["name"]

    def get_queryset(self):
        queryset = Company.objects.all()
        status_filter = self.request.query_params.get("verification_status")
        if status_filter in CompanyVerificationStatus.values:
            queryset = queryset.filter(verification_status=status_filter)
        return queryset

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CompanyAdminCreateSerializer
        return CompanyAdminSerializer

    def list(self, request, *args, **kwargs):
        logger.info(
            "Admin company listing requested by admin: %s status_filter=%r search=%r",
            request.user.email,
            request.query_params.get("verification_status", ""),
            request.query_params.get("search", ""),
        )
        try:
            response = super().list(request, *args, **kwargs)
        except APIException:
            logger.warning(
                "Admin company listing rejected by DRF exception for admin: %s",
                request.user.email,
            )
            raise
        except Exception:
            logger.exception("Failed to list companies for admin: %s", request.user.email)
            return Response(
                {"detail": "Unable to fetch companies. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        logger.info("Admin company listing returned to admin: %s", request.user.email)
        return response

    def create(self, request, *args, **kwargs):
        logger.info(
            "Curated company creation requested by admin: %s",
            request.user.email,
        )

        serializer = CompanyAdminCreateSerializer(data=request.data)
        # Validation errors propagate as 400s — standard DRF contract.
        serializer.is_valid(raise_exception=True)

        try:
            company = services.create_curated_company(
                created_by=request.user, **serializer.validated_data
            )
        except APIException:
            logger.warning(
                "Curated company creation rejected by DRF exception for admin: %s",
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Curated company creation failed for admin: %s",
                request.user.email,
            )
            return Response(
                {"detail": "Unable to create company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Curated company created: company_pk=%s name=%r created_by=%s",
            company.pk,
            company.name,
            request.user.email,
        )
        return Response(CompanyAdminSerializer(company).data, status=201)


class CompanyAdminDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = CompanyAdminSerializer
    queryset = Company.objects.all()

    def retrieve(self, request, *args, **kwargs):
        logger.info(
            "Admin company detail requested (pk=%s) by admin: %s",
            kwargs.get("pk"),
            request.user.email,
        )
        try:
            response = super().retrieve(request, *args, **kwargs)
        except Http404:
            logger.warning(
                "Admin company detail not found (pk=%s) for admin: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except APIException:
            logger.warning(
                "Admin company detail rejected by DRF exception (pk=%s) for admin: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to retrieve company (pk=%s) for admin: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            return Response(
                {"detail": "Unable to fetch company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        logger.info(
            "Admin company detail returned (pk=%s) to admin: %s",
            kwargs.get("pk"),
            request.user.email,
        )
        return response

    def update(self, request, *args, **kwargs):
        logger.info(
            "Company update requested (pk=%s) by admin: %s",
            kwargs.get("pk"),
            request.user.email,
        )

        try:
            instance = self.get_object()
        except Http404:
            logger.warning(
                "Company not found for update (pk=%s) for admin: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load company (pk=%s) before update for admin: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        partial = kwargs.pop("partial", False)
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        # Validation errors propagate as 400s — standard DRF contract.
        serializer.is_valid(raise_exception=True)

        try:
            self.perform_update(serializer)
        except APIException:
            logger.warning(
                "Company update rejected by DRF exception (pk=%s) for admin: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to update company (pk=%s) for admin: %s",
                kwargs.get("pk"),
                request.user.email,
            )
            return Response(
                {"detail": "Unable to update company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Company updated (pk=%s) by admin: %s",
            getattr(instance, "pk", None),
            request.user.email,
        )
        return Response(serializer.data)


class CompanyVerifyView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        logger.info(
            "Company verification requested (pk=%s) by admin: %s",
            pk,
            request.user.email,
        )

        try:
            company = generics.get_object_or_404(Company, pk=pk)
        except Http404:
            logger.warning(
                "Company verification rejected: pk=%s not found, admin: %s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load company (pk=%s) before verification, admin: %s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to verify company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            company = services.verify_company(company, staff_user=request.user)
        except ValueError as exc:
            # Business-rule rejection: company already VERIFIED. The service
            # logged the specific status; this line adds request-side context.
            logger.warning(
                "Company verification rejected (pk=%s) for admin %s: %s",
                pk,
                request.user.email,
                exc,
            )
            return Response({"detail": str(exc)}, status=400)
        except APIException:
            logger.warning(
                "Company verification rejected by DRF exception (pk=%s) for admin: %s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Unexpected error verifying company (pk=%s) for admin: %s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to verify company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Company verified (pk=%s) by admin: %s",
            getattr(company, "pk", None),
            request.user.email,
        )
        return Response(CompanyAdminSerializer(company).data)


class CompanyRejectView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        logger.info(
            "Company rejection requested (pk=%s) by admin: %s",
            pk,
            request.user.email,
        )

        try:
            company = generics.get_object_or_404(Company, pk=pk)
        except Http404:
            logger.warning(
                "Company rejection rejected: pk=%s not found, admin: %s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Failed to load company (pk=%s) before rejection, admin: %s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to reject company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            company = services.reject_company(company, staff_user=request.user)
        except ValueError as exc:
            # Business-rule rejection: company already REJECTED.
            logger.warning(
                "Company rejection rejected (pk=%s) for admin %s: %s",
                pk,
                request.user.email,
                exc,
            )
            return Response({"detail": str(exc)}, status=400)
        except APIException:
            logger.warning(
                "Company rejection rejected by DRF exception (pk=%s) for admin: %s",
                pk,
                request.user.email,
            )
            raise
        except Exception:
            logger.exception(
                "Unexpected error rejecting company (pk=%s) for admin: %s",
                pk,
                request.user.email,
            )
            return Response(
                {"detail": "Unable to reject company. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "Company rejected (pk=%s) by admin: %s",
            getattr(company, "pk", None),
            request.user.email,
        )
        return Response(CompanyAdminSerializer(company).data)
