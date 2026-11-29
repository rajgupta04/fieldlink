"""Base Django settings for FieldLink."""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    LINK_AUTO_SCORE_THRESHOLD=(float, 0.85),
    LINK_AUTO_MARGIN_THRESHOLD=(float, 0.15),
    LINK_WINDOW_BUFFER_DAYS=(int, 14),
    DELAY_AMBER_THRESHOLD_PTS=(float, 10.0),
    DELAY_RED_THRESHOLD_PTS=(float, 20.0),
    FORECAST_LOOKBACK_DAYS=(int, 7),
    LLM_TIMEOUT_SECONDS=(float, 8.0),
)

env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(str(env_file))

SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-insecure-change-me-in-production")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Local apps
    "apps.schedule",
    "apps.capture",
    "apps.linking",
    "apps.analytics",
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

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"

# Domain & Linking Configuration
LINK_AUTO_SCORE_THRESHOLD = env("LINK_AUTO_SCORE_THRESHOLD")
LINK_AUTO_MARGIN_THRESHOLD = env("LINK_AUTO_MARGIN_THRESHOLD")
LINK_WINDOW_BUFFER_DAYS = env("LINK_WINDOW_BUFFER_DAYS")
LINK_SCORING_WEIGHTS = {
    "text_similarity": 0.35,
    "unit_match": 0.15,
    "chainage_overlap": 0.25,
    "date_fit": 0.10,
    "work_type_match": 0.15,
}
USE_EMBEDDINGS = env.bool("USE_EMBEDDINGS", default=False)
EMBEDDING_MODEL = env("EMBEDDING_MODEL", default="all-MiniLM-L6-v2")

# Analytics Configuration
DELAY_AMBER_THRESHOLD_PTS = env("DELAY_AMBER_THRESHOLD_PTS")
DELAY_RED_THRESHOLD_PTS = env("DELAY_RED_THRESHOLD_PTS")
FORECAST_LOOKBACK_DAYS = env("FORECAST_LOOKBACK_DAYS")

# Optional LLM Configuration (falls back to regex extractor when unset or on error)
LLM_API_KEY = env("LLM_API_KEY", default="")
LLM_BASE_URL = env("LLM_BASE_URL", default="https://api.openai.com/v1")
LLM_MODEL = env("LLM_MODEL", default="gpt-4o-mini")
LLM_TIMEOUT_SECONDS = env("LLM_TIMEOUT_SECONDS")

# Synthetic demo "today" reference date (mid-project)
DEMO_AS_OF_DATE = "2026-08-15"
