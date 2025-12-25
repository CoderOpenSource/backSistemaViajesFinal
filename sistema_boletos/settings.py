"""
Django settings for sistema_boletos project.
"""

from pathlib import Path
from datetime import timedelta

from decouple import config
import cloudinary

import os

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# 📂 Carpeta donde guardas tus datasets de entrada (Excel/CSV)
AI_DATA_DIR = BASE_DIR / "inteligencia_artificial" / "data"

# 📂 Carpeta donde se guardarán los modelos entrenados (JSON, joblib, etc.)
AI_MODELS_DIR = BASE_DIR / "modelos_inteligencia_artificial"
AI_MODELS_DIR.mkdir(parents=True, exist_ok=True)  # crea la carpeta si no existe

# Quick-start development settings - unsuitable for production

SECRET_KEY = config('SECRET_KEY', default='unsafe-secret-key')

DEBUG = config('DEBUG', default=False, cast=bool)

CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:5174"
]
CORS_ALLOW_CREDENTIALS = True  # si vas a usar cookies; con JWT no es necesario
CSRF_TRUSTED_ORIGINS = ["http://localhost:5173"]  # útil si alguna vista usa CSRF


# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'cloudinary_storage',
    'django.contrib.staticfiles',
    'cloudinary',
    'rest_framework',
    'django_filters',
    'corsheaders',
    'usuarios',
    'operaciones',
    'pasajeros',
    'ventas',
    'correo',
    'reportes',
    'inteligencia_artificial'

]
# --- OpenAI ---
OPENAI_API_KEY = config("OPENAI_API_KEY", default="")
OPENAI_MODEL   = config("OPENAI_MODEL", default="gpt-4o-mini")
CLOUDINARY_STORAGE = {
    'CLOUD_NAME':  config('CLOUDINARY_CLOUD_NAME'),
    'API_KEY':     config('CLOUDINARY_API_KEY'),
    'API_SECRET':  config('CLOUDINARY_API_SECRET'),
}

# Config explícita para evitar “Must supply api_key”
cloudinary.config(
    cloud_name=CLOUDINARY_STORAGE['CLOUD_NAME'],
    api_key=CLOUDINARY_STORAGE['API_KEY'],
    api_secret=CLOUDINARY_STORAGE['API_SECRET'],
    secure=True,
)

# --- Brevo ---
BREVO = {
    "API_KEY": config("BREVO_API_KEY"),
    "SENDER_NAME": config("BREVO_SENDER_NAME"),
    "SENDER_EMAIL": config("BREVO_SENDER_EMAIL"),
}
DEFAULT_FILE_STORAGE = 'cloudinary_storage.storage.MediaCloudinaryStorage'
MEDIA_URL = '/media/'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    "usuarios.middleware.DBAuditContextMiddleware",
    'usuarios.middleware.PasswordExpiryEnforcer'
]

ROOT_URLCONF = 'sistema_boletos.urls'

# settings.py
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
        # Si quieres que todas las vistas tengan búsqueda/orden por defecto:
        # 'rest_framework.filters.SearchFilter',
        # 'rest_framework.filters.OrderingFilter',
    ),
    # 👇 Paginación global: 10 por página
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 10,
}

ACCESS_TOKEN_MINUTES = config('ACCESS_TOKEN_MINUTES', cast=int, default=60)   # 1 hora
REFRESH_TOKEN_DAYS   = config('REFRESH_TOKEN_DAYS',   cast=int, default=30)   # 30 días

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=ACCESS_TOKEN_MINUTES),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=REFRESH_TOKEN_DAYS),
    'ROTATE_REFRESH_TOKENS': True,        # opcional
    'BLACKLIST_AFTER_ROTATION': True,     # opcional (necesita app blacklist)
    'AUTH_HEADER_TYPES': ('Bearer',),
}
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'sistema_boletos.wsgi.application'

# Database
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': config('DB_NAME', default='sistema_boletos'),
        'USER': config('DB_USER', default='mosito'),
        'PASSWORD': config('DB_PASS', default='1000'),
        'HOST': config('DB_HOST', default='127.0.0.1'),
        'PORT': config('DB_PORT', default='5432'),
    }
}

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
LANGUAGE_CODE = 'es'

TIME_ZONE = 'America/La_Paz'

USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = 'static/'

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTH_USER_MODEL = 'usuarios.User'
PASSWORD_MAX_AGE_DAYS = 90
REQUIRE_FIRST_LOGIN_CHANGE = False
AI_FORECAST_DEBUG = True

# ======================================================
# AI Forecast - Normalización / Aliases (Solución rápida #2)
# ======================================================
# Activa logs del forecast
AI_FORECAST_DEBUG = True

# Defaults por prefijo (sirve si mañana agregas más rutas sin tocar aliases)
AI_FORECAST_PREFIX_DEFAULTS = {
    "SCZ": "SCZ-MON",
    "CBB": "CBB-01 → CBB-02",
    "LPZ": "LPZ-SCZ",
    "ORU": "SCZ-LPZ",
    "PTS": "SCZ-LPZ",
    "TRJ": "SCZ-LPZ",
}

# Alias exactos para TODAS las rutas del seeder
AI_FORECAST_ROUTE_ALIASES = {
    # =========================
    # SANTA CRUZ (4 rutas)
    # =========================
    "SCZ-01 → SCZ-02 (via SCZ-03)": "SCZ-MON",
    "SCZ-01 → SCZ-04": "SCZ-MON",
    "SCZ-01 → SCZ-05": "SCZ-MON",
    "SCZ-02 → SCZ-01 (via SCZ-03)": "SCZ-MON",

    # =========================
    # COCHABAMBA (4 rutas)
    # =========================
    "CBB-01 → CBB-02 (via CBB-06, CBB-05, CBB-04, CBB-03)": "CBB-01 → CBB-02",
    "CBB-02 → CBB-04 (via CBB-03)": "CBB-01 → CBB-02",
    "CBB-01 → CBB-06 (via CBB-05)": "CBB-01 → CBB-02",
    "CBB-01 → CBB-02": "CBB-01 → CBB-02",

    # =========================
    # LA PAZ (4 rutas)
    # =========================
    "LPZ-01 → LPZ-03 (via LPZ-02)": "LPZ-SCZ",
    "LPZ-01 → LPZ-04": "LPZ-SCZ",
    "LPZ-02 → LPZ-01": "LPZ-SCZ",
    "LPZ-03 → LPZ-04 (via LPZ-01)": "LPZ-SCZ",

    # =========================
    # ORURO (4 rutas)
    # =========================
    "ORU-01 → ORU-02": "SCZ-LPZ",
    "ORU-01 → ORU-03": "SCZ-LPZ",
    "ORU-01 → ORU-04": "SCZ-LPZ",
    "ORU-02 → ORU-03 (via ORU-01)": "SCZ-LPZ",

    # =========================
    # POTOSÍ (4 rutas)
    # =========================
    "PTS-01 → PTS-02": "SCZ-LPZ",
    "PTS-01 → PTS-03": "SCZ-LPZ",
    "PTS-03 → PTS-04": "SCZ-LPZ",
    "PTS-01 → PTS-04 (via PTS-03)": "SCZ-LPZ",

    # =========================
    # TARIJA (4 rutas)
    # =========================
    "TRJ-01 → TRJ-02": "SCZ-LPZ",
    "TRJ-01 → TRJ-03": "SCZ-LPZ",
    "TRJ-02 → TRJ-03 (via TRJ-01)": "SCZ-LPZ",
    "TRJ-03 → TRJ-01": "SCZ-LPZ",
}


# 2) Mapeo de nodos/códigos internos a ciudades/labels del modelo
#    Sirve para que rutas tipo "SCZ-01 → SCZ-05" se conviertan en "SCZ-MON"
AI_FORECAST_NODE_MAP = {
    # Ejemplos (AJUSTA A TU REALIDAD):
    # "SCZ-01": "SCZ",
    # "SCZ-05": "MON",
    # "LPZ-01": "LPZ",
    # "CBB-01": "CBB",
}
