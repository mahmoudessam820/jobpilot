import logging

from django.db import IntegrityError
from django.utils.decorators import method_decorator
from django_ratelimit.decorators import ratelimit

from drf_spectacular.utils import OpenApiResponse, extend_schema

from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import services
from apps.accounts.serializers import (
    AuthTokenResponseSerializer,
    LoginSerializer,
    RegisterSerializer,
    TokenSerializer,
    UserSerializer,
)

logger = logging.getLogger(__name__)


def _client_ip(request) -> str:
    """Best-effort extraction of the client IP for logging."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


@method_decorator(ratelimit(key="ip", rate="5/h"), name="post")
class RegisterView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="auth_register",
        request=RegisterSerializer,
        responses={
            201: AuthTokenResponseSerializer,
            400: OpenApiResponse(description="Validation error, or email already registered."),
            403: OpenApiResponse(description="Rate limit exceeded (5/h per IP)."),  # or 429
            500: OpenApiResponse(description="Unexpected server error."),
        },
    )
    def post(self, request):
        logger.info("Registration attempt from IP %s", _client_ip(request))

        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"]
        try:
            user, token = services.register_user(email, serializer.validated_data["password"])
        except APIException:
            # DRF exceptions (400/401/403/…) should propagate as-is.
            logger.warning("Registration rejected by DRF exception for %s", email)
            raise
        except IntegrityError:
            logger.warning(
                "Registration failed for %s: duplicate email (IntegrityError)",
                email,
                exc_info=True,
            )
            return Response(
                {"detail": "A user with this email already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception:
            logger.exception("Unexpected error while registering user %s", email)
            return Response(
                {"detail": "An unexpected error occurred. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info("New user registered: %s", user.email)
        return Response(
            {"token": token.key, "user": UserSerializer(user).data},
            status=status.HTTP_201_CREATED,
        )


@method_decorator(ratelimit(key="ip", rate="10/h"), name="post")
class LoginView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="auth_login",
        request=LoginSerializer,
        responses={
            200: AuthTokenResponseSerializer,
            400: OpenApiResponse(description="Validation error, or invalid credentials."),
            401: OpenApiResponse(
                description="Invalid credentials."
            ),  # whichever LoginSerializer raises
            403: OpenApiResponse(description="Rate limit exceeded (10/h per IP)."),  # or 429
            500: OpenApiResponse(description="Token issuance failed."),
        },
    )
    def post(self, request):
        email = str(request.data.get("email", "<unknown>"))
        logger.info("Login attempt for %s from IP %s", email, _client_ip(request))

        serializer = LoginSerializer(data=request.data, context={"request": request})
        try:
            serializer.is_valid(raise_exception=True)
        except APIException:
            logger.warning("Login failed for %s: invalid credentials", email)
            raise

        user = serializer.validated_data["user"]

        try:
            token = services.issue_token(user)
        except APIException:
            logger.warning("Token issuance rejected for user %s", user.email)
            raise
        except Exception:
            logger.exception("Failed to issue token for user %s", user.email)
            return Response(
                {"detail": "Unable to complete login. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info("User logged in: %s", user.email)
        return Response({"token": token.key, "user": UserSerializer(user).data})


@method_decorator(ratelimit(key="user", rate="5/h"), name="post")
class RotateTokenView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="auth_token_rotate",
        request=None,
        responses={
            200: TokenSerializer,
            401: OpenApiResponse(description="Not authenticated."),
            403: OpenApiResponse(description="Rate limit exceeded (5/h per user)."),  # or 429
            500: OpenApiResponse(description="Token rotation failed."),
        },
    )
    def post(self, request):
        logger.info("Token rotation requested for user: %s", request.user.email)
        try:
            token = services.rotate_token(request.user)
        except APIException:
            logger.warning(
                "Token rotation rejected by DRF exception for user %s",
                request.user.email,
            )
            raise
        except Exception:
            logger.exception("Failed to rotate token for user %s", request.user.email)
            return Response(
                {"detail": "Unable to rotate token. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info("Token rotated successfully for user: %s", request.user.email)
        return Response({"token": token.key})


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="auth_logout",
        request=None,
        responses={
            204: OpenApiResponse(description="Token revoked; no content."),
            401: OpenApiResponse(description="Not authenticated."),
            500: OpenApiResponse(description="Revocation failed."),
        },
    )
    def post(self, request):
        logger.info("Logout requested for user: %s", request.user.email)
        try:
            services.revoke_token(request.user)
        except APIException:
            logger.warning("Logout rejected by DRF exception for user %s", request.user.email)
            raise
        except Exception:
            logger.exception("Failed to revoke token for user %s", request.user.email)
            return Response(
                {"detail": "Unable to log out. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info("User logged out: %s", request.user.email)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="auth_me",
        responses={
            200: UserSerializer,
            401: OpenApiResponse(description="Not authenticated."),
            500: OpenApiResponse(description="Serialization failed."),
        },
    )
    def get(self, request):
        logger.info("Fetching current user info for: %s", request.user.email)
        try:
            data = UserSerializer(request.user).data
        except Exception:
            logger.exception("Failed to serialize user info for %s", request.user.email)
            return Response(
                {"detail": "Unable to fetch user info. Please try again later."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response(data)
