import os
from pathlib import Path

from dotenv import load_dotenv

# Load the .env file FIRST, before importing base settings.
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

# base.py will see the environment variables when it evaluates them.
from .base import *

DEBUG = True
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "django-insecure-dev-key-change-me")
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
