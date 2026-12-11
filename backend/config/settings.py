import os
from datetime import timedelta
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
DEBUG = os.environ.get("DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "*").split(",")


from dotenv import load_dotenv

load_dotenv(BASE_DIR / ".env")
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "rest_framework", "corsheaders",
    "apps.accounts", "apps.academics", "apps.ims", "apps.events", "apps.eligibility",
    "apps.workflow", "apps.policies", "apps.agents", "apps.notifications", "apps.audit",
]
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages"]},
}]
WSGI_APPLICATION = "config.wsgi.application"
AUTH_USER_MODEL = "accounts.User"

from urllib.parse import urlparse, parse_qsl, unquote

_url = os.environ.get("DATABASE_URL")
if _url:
    _u = urlparse(_url)
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": _u.path.lstrip("/"),
        "USER": unquote(_u.username or ""),
        "PASSWORD": unquote(_u.password or ""),
        "HOST": _u.hostname,
        "PORT": _u.port or 5432,
        "OPTIONS": dict(parse_qsl(_u.query)),   # keeps sslmode=require etc.
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "flowai"),
        "USER": os.environ.get("POSTGRES_USER", "flowai"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "flowai"),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }}


AUTH_PASSWORD_VALIDATORS = [{"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"}]
STATIC_URL = "static/"
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "media/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "Asia/Kolkata"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.UserRateThrottle", "rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"user": "300/min", "anon": "20/min"},
}
SIMPLE_JWT = {"ACCESS_TOKEN_LIFETIME": timedelta(hours=4)}
CORS_ALLOWED_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

# ---- Policy parameters: PLACEHOLDERS. Confirm against HST-01 before real use. ----
POLICY = {
    "MIN_ATTENDANCE_PERCENT": 85.0,       # CEC-TAC request form: "minimum attendance requirement of 85%"
    "MIN_SUBJECT_ATTENDANCE_PERCENT": 85.0,  # TODO: confirm whether 85% also applies per subject
    "DEAN_REQUIRED_ABOVE_AMOUNT": 0,      # financial support > this => Dean step
    "PRINCIPAL_REQUIRED_ABOVE_AMOUNT": 0, # financial support > this => Principal step
    "MAX_TEAM_SIZE": 6,
}
IMS_PROVIDER = os.environ.get("IMS_PROVIDER", "mock")   # "mock" | "real" (future)
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "mock")   # "mock" | "anthropic"
LLM_MODEL = os.environ.get("LLM_MODEL", "")
