"""JobSource management API."""

import logging

from django.http import Http404

from rest_framework import generics
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework import status

from apps.job_sources.models import JobSource
from apps.job_sources.serializers import JobSourceSerializer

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
