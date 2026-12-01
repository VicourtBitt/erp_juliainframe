"""
Django settings for the JuContract ERP.

All environment-specific values come from environment variables (or a local
``.env`` file). See ``.env.example`` for the full list.
"""

import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-secret-key"
    else:
        raise RuntimeError("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is off.")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "axes",
    # Local apps
    "core",
    "finance",
    "receipts",
    "contracts",
    "market",
    "clients",
    "asaas",
    "telegram_bot",
    "agenda",
    "ads",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Must be last: turns a locked-out login into the lockout response.
    "axes.middleware.AxesMiddleware",
]

AUTHENTICATION_BACKENDS = [
    # Must be first: refuses authentication for locked-out username/IP pairs.
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

ROOT_URLCONF = "config.urls"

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
                "core.context_processors.navigation",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Database: SQLite by default, any URL supported by dj-database-url otherwise
# (e.g. the Supabase Postgres connection string).
DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

# --- Login brute-force protection (django-axes) -----------------------------
# Covers both /login/ and /admin/login/. After AXES_FAILURE_LIMIT wrong
# passwords for the same username from the same IP, that pair is blocked for
# AXES_COOLOFF_MINUTES. Unlock early with: python manage.py axes_reset
AXES_ENABLED = env_bool("AXES_ENABLED", True)
AXES_FAILURE_LIMIT = int(os.getenv("AXES_FAILURE_LIMIT", "5"))
AXES_COOLOFF_TIME = timedelta(minutes=int(os.getenv("AXES_COOLOFF_MINUTES", "30")))
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "registration/locked_out.html"
AXES_CLIENT_IP_CALLABLE = "core.security.client_ip"
# Proxies in front of the app that append to X-Forwarded-For (Heroku router = 1).
TRUSTED_PROXY_HOPS = int(os.getenv("TRUSTED_PROXY_HOPS", "0" if DEBUG else "1"))

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "login"

# Static & media files
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "media/"
MEDIA_ROOT = Path(os.getenv("DJANGO_MEDIA_ROOT", BASE_DIR / "media"))

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

# Optional S3-compatible storage for uploaded files (needed on hosts with an
# ephemeral filesystem such as Heroku). Requires `django-storages[boto3]`.
if os.getenv("AWS_STORAGE_BUCKET_NAME"):
    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": os.getenv("AWS_STORAGE_BUCKET_NAME"),
            "endpoint_url": os.getenv("AWS_S3_ENDPOINT_URL") or None,
            "region_name": os.getenv("AWS_S3_REGION_NAME") or None,
            "default_acl": None,
            "querystring_auth": True,
            "file_overwrite": False,
            # Supabase Storage's S3 endpoint only supports path-style URLs.
            "addressing_style": os.getenv("AWS_S3_ADDRESSING_STYLE") or (
                "path" if os.getenv("AWS_S3_ENDPOINT_URL") else "auto"
            ),
        },
    }

DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
MAX_CONTRACT_UPLOAD_MB = int(os.getenv("MAX_CONTRACT_UPLOAD_MB", "15"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Allow the app's own pages (file previews) to be framed by itself only.
X_FRAME_OPTIONS = "SAMEORIGIN"

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    # Opt-in: only enable once the whole domain is served over HTTPS.
    SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_HSTS_SECONDS", "0"))

# --- AI (Google Gemini) ---------------------------------------------------
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
# AI calls made inside a request must finish before Heroku's 30 s router limit.
AI_TIMEOUT_SECONDS = int(os.getenv("AI_TIMEOUT_SECONDS", "25"))
# Contract generation runs in the background and may take longer.
AI_BACKGROUND_TIMEOUT_SECONDS = int(os.getenv("AI_BACKGROUND_TIMEOUT_SECONDS", "240"))
# Run background jobs inline (tests).
BACKGROUND_TASKS_SYNC = env_bool("BACKGROUND_TASKS_SYNC", False)

# --- Asaas (payments) ------------------------------------------------------
# Keys come from the Asaas panel (Integrações > Chave de API). Use the sandbox
# first; the production key only works with ASAAS_ENVIRONMENT=production.
ASAAS_API_KEY = os.getenv("ASAAS_API_KEY", "")
ASAAS_ENVIRONMENT = os.getenv("ASAAS_ENVIRONMENT", "sandbox").strip().lower()
ASAAS_BASE_URL = os.getenv("ASAAS_BASE_URL") or (
    "https://api.asaas.com/v3" if ASAAS_ENVIRONMENT == "production" else "https://api-sandbox.asaas.com/v3"
)
# Token you type when registering the webhook in Asaas; sent back on every call.
ASAAS_WEBHOOK_TOKEN = os.getenv("ASAAS_WEBHOOK_TOKEN", "")
ASAAS_TIMEOUT = int(os.getenv("ASAAS_TIMEOUT", "20"))
# Generate a PDF receipt automatically when Asaas confirms a payment.
ASAAS_AUTO_RECEIPT = env_bool("ASAAS_AUTO_RECEIPT", True)
# Issuer data for automatic receipts (falls back to the most recent receipt).
RECEIPT_PAYEE_NAME = os.getenv("RECEIPT_PAYEE_NAME", "")
RECEIPT_PAYEE_DOCUMENT = os.getenv("RECEIPT_PAYEE_DOCUMENT", "")
RECEIPT_LOCATION = os.getenv("RECEIPT_LOCATION", "")

# --- Telegram bot ------------------------------------------------------------
# Token from @BotFather; the secret is any random string, checked on every
# webhook call; only the listed chat IDs can use the bot (comma-separated).
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
TELEGRAM_ALLOWED_CHAT_IDS = [int(x) for x in env_list("TELEGRAM_ALLOWED_CHAT_IDS") if x.lstrip("-").isdigit()]

# --- Google Calendar (agenda) ---------------------------------------------------
# Service account key (the JSON file's content, raw or base64) and the calendar
# shared with it - for a personal account, your Gmail address.
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "")
GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "")

# --- Ads (Meta + Google Ads) ---------------------------------------------------
# Meta: system-user access token with ads_read, and ad account IDs (with or without "act_").
META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN", "")
META_AD_ACCOUNT_IDS = env_list("META_AD_ACCOUNT_IDS")
META_API_VERSION = os.getenv("META_API_VERSION", "v23.0")
# Meta "actions" counted as results (leads, conversations started...).
META_RESULT_ACTION_TYPES = env_list(
    "META_RESULT_ACTION_TYPES",
    "lead,onsite_conversion.lead_grouped,onsite_conversion.messaging_conversation_started_7d",
)
# Google Ads: developer token, OAuth client + refresh token, and customer IDs (dashes allowed).
GOOGLE_ADS_DEVELOPER_TOKEN = os.getenv("GOOGLE_ADS_DEVELOPER_TOKEN", "")
GOOGLE_ADS_CLIENT_ID = os.getenv("GOOGLE_ADS_CLIENT_ID", "")
GOOGLE_ADS_CLIENT_SECRET = os.getenv("GOOGLE_ADS_CLIENT_SECRET", "")
GOOGLE_ADS_REFRESH_TOKEN = os.getenv("GOOGLE_ADS_REFRESH_TOKEN", "")
GOOGLE_ADS_CUSTOMER_IDS = env_list("GOOGLE_ADS_CUSTOMER_IDS")
GOOGLE_ADS_LOGIN_CUSTOMER_ID = os.getenv("GOOGLE_ADS_LOGIN_CUSTOMER_ID", "")  # manager (MCC) account, if any
GOOGLE_ADS_API_VERSION = os.getenv("GOOGLE_ADS_API_VERSION", "v21")

# --- External e-signature dashboards -------------------------------------
AUTENTIQUE_URL = os.getenv("AUTENTIQUE_URL", "https://painel.autentique.com.br/documentos/todos")
ZAPSIGN_URL = os.getenv("ZAPSIGN_URL", "https://app.zapsign.com.br/conta/documentos/novo")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.getenv("DJANGO_LOG_LEVEL", "INFO")},
    # WeasyPrint's font subsetting is extremely chatty at INFO.
    "loggers": {"fontTools": {"level": "WARNING"}, "weasyprint": {"level": "WARNING"}},
}
