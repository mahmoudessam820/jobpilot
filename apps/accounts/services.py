from django.contrib.auth import get_user_model
from django.db import transaction

from rest_framework.authtoken.models import Token

from apps.candidates.services import create_onboarding_records 

User = get_user_model()


# Keep user and token creation in a single transaction.
@transaction.atomic
def register_user(email, password):
    """Create the user, issue the first token, and create onboarding records."""
    user = User.objects.create_user(email, password)
    token = Token.objects.create(user=user)
    create_onboarding_records(user)
    return user, token


def issue_token(user):
    """Issue a token for the user if they don't already have one"""
    token, _created = Token.objects.get_or_create(user=user)
    return token


# Keep token rotation atomic.
@transaction.atomic
def rotate_token(user):
    """Delete the old token and issue a new one"""
    Token.objects.filter(user=user).delete()
    return Token.objects.create(user=user)


def revoke_token(user):
    """Delete the token for the user"""
    deleted, _count = Token.objects.filter(user=user).delete()
    return deleted > 0
