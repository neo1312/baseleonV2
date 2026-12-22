from dotenv import load_dotenv
from pathlib import Path
import os
import config.db as db

load_dotenv()

DATA_UPLOAD_MAX_NUMBER_FIELDS = 10000

BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv("SECRET_KEY")
DEBUG =  os.getenv("DEBUG") == "True"
ALLOWED_HOSTS = [h for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h]
# Internal Docker network aliases used for inter-instance transfer API calls.
for _internal_host in ('sistema1', 'sistema2'):
    if _internal_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_internal_host)

# CSRF & Security settings
CSRF_TRUSTED_ORIGINS = os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if os.getenv("CSRF_TRUSTED_ORIGINS") else []
if DEBUG is False:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

LOGIN_URL = 'crm:login'

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'import_export',

    'scm.apps.ScmConfig',
    'im.apps.ImConfig',
    'crm.apps.CrmConfig',
    'statModul.apps.StatmodulConfig',
    'pos.apps.PosConfig',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'crm.middleware.BuyerRestrictionMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': ['templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'crm.context_processors.user_dashboard_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database
if os.getenv('USE_POSTGRES') == '1':
    DATABASES = db.POSTGRESQL
else:
    DATABASES = db.SQLITE

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Internationalization
LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'America/Mexico_City'

USE_I18N = True

USE_TZ = True

# ─── Static files ─────────────────────────────────────────────────
STATIC_URL = os.getenv('STATIC_URL', '/static/')
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

# WhiteNoise compressed static files for stage/prod
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

# ─── Session Configuration ─────────────────────────────────────────
# Ensure sessions persist across requests and page navigation
SESSION_ENGINE = 'django.contrib.sessions.backends.db'  # Store sessions in database
SESSION_COOKIE_NAME = os.getenv('SESSION_COOKIE_NAME', 'sessionid')
CSRF_COOKIE_NAME = os.getenv('CSRF_COOKIE_NAME', 'csrftoken')
SESSION_COOKIE_AGE = 1209600  # 2 weeks in seconds
SESSION_COOKIE_HTTPONLY = True  # Prevent JavaScript access to session cookie
SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', 'False') == 'True'  # Set to True only if using HTTPS
SESSION_COOKIE_SAMESITE = 'Lax'  # CSRF protection while allowing normal navigation
SESSION_SAVE_EVERY_REQUEST = True  # Update session timestamp on every request (keeps users logged in)
CSRF_COOKIE_SECURE = os.getenv('CSRF_COOKIE_SECURE', 'False') == 'True'
CSRF_COOKIE_HTTPONLY = False  # JavaScript needs to read CSRF token
CSRF_COOKIE_SAMESITE = 'Lax'

# ─── Misc ──────────────────────────────────────────────────────────
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ─── Printing ──────────────────────────────────────────────────────
# Name shown on printed tickets/labels (per instance).
STORE_NAME = os.getenv('STORE_NAME', 'Ferreteria Leon')
# Shared secret required by the tablet print-bridge on queue endpoints.
# Leave empty to disable the check (not recommended in production).
PRINT_API_TOKEN = os.getenv('PRINT_API_TOKEN', '')
# Seconds before a queued job is considered stale.
PRINT_TTL_SECONDS = int(os.getenv('PRINT_TTL_SECONDS', '300'))

# ─── Inter-instance product transfer ───────────────────────────────
# Identifier of this instance (e.g. sistema1 / sistema2).
INSTANCE_ID = os.getenv('INSTANCE_ID', '')
# Base URL of the peer instance's Django app (internal Docker network).
PEER_TRANSFER_URL = os.getenv('PEER_TRANSFER_URL', '').rstrip('/')
# Shared secret sent as X-Transfer-Token between instances.
TRANSFER_API_TOKEN = os.getenv('TRANSFER_API_TOKEN', '')
# HTTP timeout (seconds) for peer transfer calls.
TRANSFER_HTTP_TIMEOUT = int(os.getenv('TRANSFER_HTTP_TIMEOUT', '30'))

# Barcode scanner WebSocket bridge
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'django_cache_table',
    }
}


