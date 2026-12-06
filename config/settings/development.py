import os
from pathlib import Path

from dotenv import load_dotenv

from .base import *  # noqa: F401,F403,E402

# Load the git-ignored .env so host Django and Docker Compose share values.
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

DEBUG = True
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "django-insecure-dev-key-change-me")
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
