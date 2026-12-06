import pytest

from django.contrib.auth import get_user_model
from django.db import IntegrityError

User = get_user_model()

pytestmark = pytest.mark.django_db


def test_create_user_stores_lowercase_email_and_hashes_password():
    user = User.objects.create_user("Candidate@Example.COM", "s3cret-pass")
    assert user.email == "candidate@example.com"
    assert user.password != "s3cret-pass"
    assert user.check_password("s3cret-pass")
    assert user.is_active and not user.is_staff and not user.is_superuser


def test_create_user_requires_email():
    with pytest.raises(ValueError):
        User.objects.create_user("", "s3cret-pass")


def test_email_uniqueness_is_case_insensitive():
    User.objects.create_user("dup@example.com", "s3cret-pass")
    with pytest.raises(IntegrityError):
        User.objects.create_user("DUP@example.com", "other-pass")


def test_create_superuser_flags():
    admin = User.objects.create_superuser("admin@example.com", "s3cret-pass")
    assert admin.is_staff and admin.is_superuser
