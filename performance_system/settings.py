import os
from pathlib import Path

from .environment import load_env_file

BASE_DIR = Path(__file__).resolve().parent.parent
load_env_file(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "django-insecure-development-key-change-in-production")
DEBUG = os.environ.get("DJANGO_DEBUG", "True").casefold() in {"1", "true", "yes"}
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "students",
    "academics",
    "chatbot",
    "predictions",
    "reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "performance_system.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "performance_system.wsgi.application"
ASGI_APPLICATION = "performance_system.asgi.application"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard_redirect"
LOGOUT_REDIRECT_URL = "home"

CHATBOT_PROVIDER = os.environ.get("CHATBOT_PROVIDER", "openai_compatible")
CHATBOT_API_KEY = os.environ.get("CHATBOT_API_KEY", "")
CHATBOT_API_URL = os.environ.get("CHATBOT_API_URL", "https://api.openai.com/v1/chat/completions")
CHATBOT_MODEL = os.environ.get("CHATBOT_MODEL", "gpt-4.1-mini")
CHATBOT_TIMEOUT_SECONDS = int(os.environ.get("CHATBOT_TIMEOUT_SECONDS", "20"))
CHATBOT_HISTORY_LIMIT = int(os.environ.get("CHATBOT_HISTORY_LIMIT", "10"))
CHATBOT_CONTEXT_RECORD_LIMIT = int(os.environ.get("CHATBOT_CONTEXT_RECORD_LIMIT", "50"))
CHATBOT_RATE_LIMIT_REQUESTS = int(os.environ.get("CHATBOT_RATE_LIMIT_REQUESTS", "10"))
CHATBOT_RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("CHATBOT_RATE_LIMIT_WINDOW_SECONDS", "60"))

ML_ARTIFACT_DIR = BASE_DIR / "model_artifacts"
ML_MIN_TRAINING_RECORDS = int(os.environ.get("ML_MIN_TRAINING_RECORDS", "10"))
ML_RANDOM_STATE = 42
