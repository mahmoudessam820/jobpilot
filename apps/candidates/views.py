import logging

from django.shortcuts import get_object_or_404

from drf_spectacular.utils import extend_schema

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.candidates.models import CandidateProfile
from apps.candidates.serializers import CandidateProfileSerializer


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
        return get_object_or_404(CandidateProfile, user=self.request.user)

    @extend_schema(
        responses={200: CandidateProfileSerializer},
        description="Retrieve the authenticated candidate's own profile.",
    )
    def get(self, request):
        logger.info("GET request for candidate profile by user %s", request.user)
        return Response(CandidateProfileSerializer(self.get_object()).data)

    @extend_schema(
        request=CandidateProfileSerializer,
        responses={200: CandidateProfileSerializer},
        description="Update the authenticated candidate's own profile. Accepts partial payloads; omitted fields are not nulled.",
    )
    def patch(self, request):
        profile = self.get_object()
        serializer = CandidateProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        logger.info(
            "PATCH request for candidate profile by user %s: updated fields %s",
            request.user,
            serializer.validated_data.keys(),
        )
        return Response(serializer.data, status=status.HTTP_200_OK)
