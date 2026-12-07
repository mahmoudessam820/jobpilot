from django.contrib.auth import authenticate, get_user_model, password_validation
from rest_framework import serializers

User = get_user_model()


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)
    password = serializers.CharField(write_only=True, min_length=8)

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate_password(self, value):
        password_validation.validate_password(value)
        return value


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        email = attrs["email"].strip().lower()
        user = authenticate(
            request=self.context.get("request"),
            username=email,  # ModelBackend matches this against USERNAME_FIELD (email)
            password=attrs["password"],
        )
        if user is None:
            raise serializers.ValidationError(
                "Unable to authenticate with the provided credentials."
            )
        attrs["user"] = user
        return attrs


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "email", "created_at")
        read_only_fields = ("id", "email", "created_at")


class TokenSerializer(serializers.Serializer):
    """Response envelope for token-only operations (rotate)."""

    token = serializers.CharField(read_only=True)


class AuthTokenResponseSerializer(serializers.Serializer):
    """Response envelope for register/login: token plus minimal user payload."""

    token = serializers.CharField(read_only=True)
    user = UserSerializer(read_only=True)
