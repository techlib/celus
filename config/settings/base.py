"""
Django settings for CELUS project.
"""

import logging
import os
import socket
import sys
from datetime import timedelta
from pathlib import Path
from random import randint, seed

import sentry_sdk
from celery.schedules import crontab, schedule
from decouple import Choices, Csv, config
from django.core.exceptions import ImproperlyConfigured
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.django import DjangoIntegration
from sentry_sdk.integrations.logging import ignore_logger
from sentry_sdk.integrations.redis import RedisIntegration

from . import get_version

logger = logging.getLogger(__name__)

# make random always the same based on celus instance (hostname)
seed(socket.gethostname())

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.append(str(BASE_DIR / "apps"))

USES_ERMS = config("USES_ERMS", cast=bool, default=False)

CELUS_VERSION = get_version(BASE_DIR)
DEBUG = config("DEBUG", cast=bool, default=False)
TESTING = False  # set to True in tests
OTP_ENABLED = config("OTP_ENABLED", cast=bool, default=False)
# automatically create EmailDevices when OTP_ENABLED=True
OTP_CREATE_EMAIL_DEVICES = True
# time to verify token (in seconds)
OTP_EMAIL_TOKEN_VALIDITY = config("OTP_EMAIL_TOKEN_VALIDITY", cast=int, default=60 * 30)
# how long should be verification valid (in days)
OTP_VERIFICATION_VALIDITY = config("OTP_VERIFICATION_VALIDITY", cast=int, default=90)

# Application definition

INSTALLED_APPS = [
    # `core` is here before `auth` because it overrides some templates in registration
    "core.apps.CoreConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "dal",  # must be before admin
    "dal_select2",  # must be before admin
    "modeltranslation",  # must be before admin
    "core.apps.CelusAdminConfig",  # replaces Django's admin
    "rest_framework",
    "django_celery_results",
    "mptt",
    "reversion",
    "dj_rest_auth",
    "django.contrib.sites",
    "dj_rest_auth.registration",
    "publications.apps.PublicationsConfig",
    "logs.apps.LogsConfig",
    "organizations.apps.OrganizationsConfig",
    "sushi.apps.SushiConfig",
    "charts.apps.ChartsConfig",
    "annotations.apps.AnnotationsConfig",
    "scheduler.apps.SchedulerConfig",
    "cost.apps.CostConfig",
    "activity.apps.ActivityConfig",
    "deployment.apps.DeploymentConfig",
    "api.apps.ApiConfig",
    "recache.apps.RecacheConfig",
    "knowledgebase.apps.KnowledgebaseConfig",
    "nibbler.apps.NibblerConfig",
    "export.apps.ExportConfig",
    "ch_export.apps.ChExportConfig",
    "tags.apps.TagsConfig",
    "releases.apps.ReleasesConfig",
    "necronomicon.apps.NecronomiconConfig",
    "events.apps.EventsConfig",
    "import_export",
    "rest_framework_api_key",
    "django.contrib.postgres",
    "impersonate",
    "colorfield",
    "django_otp",
    "django_otp.plugins.otp_email",
    "reporting.apps.ReportingConfig",
    "validator.apps.ValidatorConfig",
    # allauth is at the end so that we can easily override its templates
    "allauth",
    "allauth.socialaccount",
    "allauth.account",
    "django_celus_registry",
    "counter_registry",
]

USE_REGISTRY_AS_KNOWLEDGEBASE = config("USE_REGISTRY_AS_KNOWLEDGEBASE", cast=bool, default=False)

DISABLE_CACHALOT = config("DISABLE_CACHALOT", cast=bool, default=False)
if not DISABLE_CACHALOT:
    INSTALLED_APPS.append("cachalot")
else:
    print("cachalot disabled", file=sys.stderr)

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "core.middleware.CookieOTPMiddleware",
    "impersonate.middleware.ImpersonateMiddleware",  # should be place after auth middlewares
    "core.middleware.CelusVersionHeaderMiddleware",
    "core.middleware.ClickhouseIntegrationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "core.middleware.UserLanguageMiddleware",
    "core.middleware.QueryLoggingMiddleware",
]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "sesame.backends.ModelBackend",
]

ALLOW_EMAIL_LOGIN = config("ALLOW_EMAIL_LOGIN", cast=bool, default=True)
if ALLOW_EMAIL_LOGIN:
    AUTHENTICATION_BACKENDS.append("allauth.account.auth_backends.AuthenticationBackend")

# EDUID is mutually exclusive with email login, so we can derive default from ALLOW_EMAIL_LOGIN
ALLOW_EDUID_LOGIN = config("ALLOW_EDUID_LOGIN", cast=bool, default=not ALLOW_EMAIL_LOGIN)
if ALLOW_EDUID_LOGIN:
    # insert EDUIdAuthenticationBackend after allauth's AuthenticationBackend
    idx = MIDDLEWARE.index("allauth.account.middleware.AccountMiddleware")
    MIDDLEWARE.insert(idx + 1, "core.middleware.EDUIdHeaderMiddleware")
    AUTHENTICATION_BACKENDS.append("apps.core.auth.EDUIdAuthenticationBackend")


ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

WSGI_APPLICATION = "config.wsgi.application"


# Database
# https://docs.djangoproject.com/en/2.2/ref/settings/#databases

DB_OPTIONS = {}
PSQL_POOL_ENABLED = config("PSQL_POOL_ENABLED", cast=bool, default=False)
if PSQL_POOL_ENABLED:
    DB_OPTIONS["pool"] = True


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("DB_NAME", default="celus"),
        "USER": config("DB_USER", default="celus"),
        "PASSWORD": config("DB_PASSWORD"),
        "HOST": config("DB_HOST", default="localhost"),
        "PORT": config("DB_PORT", cast=int, default=5432),
        "ATOMIC_REQUESTS": True,
        "OPTIONS": DB_OPTIONS,
    }
}

print(f"Using database: {DATABASES['default']['NAME']}", file=sys.stderr)

DB_NAME_OLD = config("DB_NAME_OLD", default="")
if DB_NAME_OLD:
    DATABASES["old"] = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": DB_NAME_OLD,
        "USER": config("DB_USER", default="celus"),
        "PASSWORD": config("DB_PASSWORD"),
        "HOST": config("DB_HOST", default="localhost"),
        "PORT": config("DB_PORT", cast=int, default=5432),
        "ATOMIC_REQUESTS": True,
    }

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"


# Password validation
# https://docs.djangoproject.com/en/2.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Custom user model
AUTH_USER_MODEL = "core.User"


# Internationalization
# https://docs.djangoproject.com/en/2.2/topics/i18n/

LANGUAGE_CODE = "en-us"
TIME_ZONE = config("TIME_ZONE", default="Europe/Prague")
USE_I18N = True
USE_L10N = True
USE_TZ = True

gettext = lambda s: s  # noqa: E731
AVAILABLE_LANGUAGES = (("en", gettext("English")), ("cs", gettext("Czech")))
MODELTRANSLATION_LANGUAGES = [code for code, lang in AVAILABLE_LANGUAGES]
used_languages = config("USED_LANGUAGES", default="en", cast=Csv())
LANGUAGES = [lang for lang in AVAILABLE_LANGUAGES if lang[0] in used_languages]
LOCALE_PATHS = [BASE_DIR / "locale"]

ALLOWED_MIME_TYPES_XLS = config(
    "ALLOWED_MIME_TYPES_XLS",
    default=",".join(
        [
            "application/vnd.ms-excel",
            "application/CDFV2",
            "application/x-ole-storage",
            "application/octet-stream",
        ]
    ),
    cast=Csv(),
)
ALLOWED_MIME_TYPES_XLSX = config(
    "ALLOWED_MIME_TYPES_XLSX",
    default=",".join(
        [
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/octet-stream",
        ]
    ),
    cast=Csv(),
)
ALLOWED_MIME_TYPES_JSON = config(
    "ALLOWED_MIME_TYPES_JSON", default=",".join(["text/plain", "application/json"]), cast=Csv()
)
ALLOWED_MIME_TYPES_CSV_AND_TSV = config(
    "ALLOWED_MIME_TYPES_CSV_AND_TSV ",
    default=",".join(
        [
            "text/csv",
            "text/plain",
            "application/csv",
            "text/x-Algol68",
            "application/x-dosexec",  # Japanese (SHIFT_JIS) encoding
        ]
    ),
    cast=Csv(),
)
ALLOWED_MIME_TYPES = {
    "xls": ALLOWED_MIME_TYPES_XLS,
    "xlsx": ALLOWED_MIME_TYPES_XLSX,
    "json": ALLOWED_MIME_TYPES_JSON,
    "csv": ALLOWED_MIME_TYPES_CSV_AND_TSV,
    "tsv": ALLOWED_MIME_TYPES_CSV_AND_TSV,
}

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/2.2/howto/static-files/

STATIC_URL = "/static/"
MEDIA_URL = "/media/"
MEDIA_ROOT = config("MEDIA_ROOT", default=str(BASE_DIR / "media/"))

STATICFILES_FINDERS = (
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
)
STATIC_ROOT = config("STATIC_ROOT", default=BASE_DIR / "static_compiled")


# REST framework

REST_FRAMEWORK = {
    "COERCE_DECIMAL_TO_STRING": False,
    "DEFAULT_PERMISSION_CLASSES": ("config.permissions.IsAuthenticatedWithOptional2FA",),
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["core.authentication.SessionAuthentication401"],
    "EXCEPTION_HANDLER": "requestlogs.views.exception_handler",
    # 'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    # 'PAGE_SIZE': 10
    "DEFAULT_THROTTLE_RATES": {
        # 'remote_api' - number of calls per API key per the specified period
        # used by the APIKeyBasedThrottle
        "remote_api": config("REMOTE_API_THROTTLE_RATE", cast=str, default="20/minute")
    },
}

# CACHE
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://127.0.0.1:6379/1",
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "COMPRESSOR": "django_redis.compressors.lz4.Lz4Compressor",
        },
        "VERSION": 1,
    }
}

# Cachalot related settings
CACHALOT_DATABASES = ["default"]
CACHALOT_ONLY_CACHABLE_TABLES = frozenset(
    (
        "charts_chartdefinition",
        "charts_dimensionfilter",
        "charts_reportdataview",
        "charts_reportviewtocharttype",
        "core_user",
        "logs_accesslog",
        "logs_dimension",
        "logs_dimensiontext",
        "logs_interestgroup",
        "logs_metric",
        "logs_organizationplatform",
        "logs_reportinterestmetric",
        "logs_reporttype",
        "logs_reporttypetodimension",
        "logs_reportmaterializationspec",
        "organizations_organization",
        "organizations_userorganization",
        "publications_platform",
        "publications_platformtitle",
        "publications_title",
        "sushi_counterreporttype",
        "tags_tag",
        "tags_tagclass",
        "tags_itemtag",
        "tags_titletag",
        "tags_organizationtag",
        "tags_platformtag",
    )
)
# CACHALOT_UNCACHABLE_TABLES = frozenset(('django_migrations',))

# Clickhouse integration
# should data be synced to clickhouse on write?
CLICKHOUSE_SYNC_ACTIVE = config("CLICKHOUSE_SYNC_ACTIVE", cast=bool, default=False)
# should data from clickhouse be used when answering queries?
CLICKHOUSE_QUERY_ACTIVE = config("CLICKHOUSE_QUERY_ACTIVE", cast=bool, default=False)
CLICKHOUSE_DB = config("CLICKHOUSE_DB", default="celus")
CLICKHOUSE_USER = config("CLICKHOUSE_USER", default="celus")
CLICKHOUSE_PASSWORD = config("CLICKHOUSE_PASSWORD", default="celus")
CLICKHOUSE_HOST = config("CLICKHOUSE_HOST", default="localhost")
CLICKHOUSE_PORT = config("CLICKHOUSE_PORT", default=9000, cast=int)
CLICKHOUSE_SECURE = config("CLICKHOUSE_SECURE", default=False, cast=bool)
# in clickhouse-driver above 0.2.8, the default is True, but we use self-signed certificates
# in production, so we need a way to disable the verification
CLICKHOUSE_VERIFY = config("CLICKHOUSE_VERIFY", default=False, cast=bool)
# the following can be used to pass Postgres container name to Clickhouse when both run in Docker
POSTGRES_FOR_CLICKHOUSE = config("POSTGRES_FOR_CLICKHOUSE", default=DATABASES["default"]["HOST"])
# 256k chars is the default max limit of clickhouse query
# it can be increased by setting max_query_size in config.xml, so we make it configurable.
# It influences how many IDs may be passed to the clickhouse database in one "IN" query
CLICKHOUSE_QUERY_SIZE_LIMIT = config("CLICKHOUSE_QUERY_SIZE_LIMIT", default=250_000, cast=int)

print(
    f"Clickhouse db: {CLICKHOUSE_DB}; sync: {CLICKHOUSE_SYNC_ACTIVE}; "
    f"query: {CLICKHOUSE_QUERY_ACTIVE}",
    file=sys.stderr,
)

# CELUS-Maximus integration
MAXIMUS_URL = config("MAXIMUS_URL", default="")
MAXIMUS_TOKEN = config("MAXIMUS_TOKEN", default="")

# Knowledgebase integration
KNOWLEDGEBASE_TOKEN = config("KNOWLEDGEBASE_TOKEN", default="")
KNOWLEDGEBASE_EXPORT_DATA = config("KNOWLEDGEBASE_EXPORT_DATA", default=False, cast=bool)

# OpenAlex integration
OPENALEX_API_KEY = config("OPENALEX_API_KEY", default="")

# Celery
CELERY_RESULT_BACKEND = "django-db"
CELERY_BROKER_URL = "redis://localhost"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True

# Note about priorities - it is not clear from the Celery documentation, but from my experiments
# it looks like:
# - 0 means "higher" priority - it gets processed first
#   9 is the "lowest" priority - gets processed last
# - default priority is 0 (or 1 or 2 - these end up in the same list)

CELERY_BROKER_TRANSPORT_OPTIONS = {"queue_order_strategy": "priority"}

# default route in Celery is called 'celery'
CELERY_TASK_DEFAULT_QUEUE = "celery"  # just making the default explicit
# in production, we remap this queue to the name 'normal', but here it should either be omitted
# or explicitly set to 'celery'
CELERY_TASK_ROUTES = {
    "core.tasks.empty_task_export": {"queue": "export"},
    "core.tasks.flush_request_logs_to_clickhouse": {"queue": "celery"},
    "core.tasks.sync_with_maximus_task": {"queue": "celery"},
    "core.tasks.update_prometheus_db_stats": {"queue": "celery"},
    "core.tasks.erms_sync_users_and_identities_task": {"queue": "celery"},
    "core.tasks.async_mail_admins": {"queue": "celery"},
    "core.tasks.async_mail_customer_care_admins": {"queue": "celery"},
    "core.tasks.fail_intentionally_task": {"queue": "celery"},
    "events.tasks.send_unsent_event_emails_task": {"queue": "celery"},
    "export.tasks.delete_expired_flexible_data_exports_task": {"queue": "celery"},
    "export.tasks.process_flexible_export_task": {"queue": "export"},
    "export.tasks.process_flexible_api_export_task": {"queue": "export"},
    "knowledgebase.tasks.sync_all_with_knowledgebase_task": {"queue": "celery"},
    "knowledgebase.tasks.sync_parser_definitions_with_knowledgebase_task": {"queue": "celery"},
    "knowledgebase.tasks.sync_platforms_with_knowledgebase_task": {"queue": "celery"},
    "knowledgebase.tasks.sync_report_types_with_knowledgebase_task": {"queue": "celery"},
    "knowledgebase.tasks.sync_key_prefixes_with_knowledgebase_task": {"queue": "celery"},
    "knowledgebase.tasks.sync_key_prefixes_with_all_knowledgebases_task": {"queue": "celery"},
    "knowledgebase.tasks.update_platforms": {"queue": "celery"},
    "knowledgebase.tasks.update_report_types": {"queue": "celery"},
    "knowledgebase.tasks.update_parser_definitions": {"queue": "celery"},
    "logs.tasks.compare_db_with_clickhouse_delayed_task": {"queue": "celery"},
    "logs.tasks.compare_db_with_clickhouse_task": {"queue": "import"},
    "logs.tasks.export_raw_data_task": {"queue": "export"},
    "logs.tasks.find_split_accesslogs_with_the_same_title_task": {"queue": "import"},
    "logs.tasks.import_manual_upload_data": {"queue": "import"},
    "logs.tasks.import_new_sushi_attempts_task": {"queue": "import"},
    "logs.tasks.import_one_sushi_attempt_task": {"queue": "import"},
    "logs.tasks.prepare_preflight": {"queue": "preflight"},
    "logs.tasks.prepare_preflights": {"queue": "preflight"},
    "logs.tasks.process_outstanding_import_batch_sync_logs_task": {"queue": "celery"},
    "logs.tasks.reprocess_mdu_task": {"queue": "import"},
    "logs.tasks.send_due_report_mailings_task": {"queue": "export"},
    "logs.tasks.smart_interest_sync_task": {"queue": "interest"},
    "logs.tasks.sync_materialized_reports_task": {"queue": "interest"},
    "logs.tasks.sync_organizationplatform_records_task": {"queue": "celery"},
    "logs.tasks.update_report_approx_record_count_task": {"queue": "interest"},
    "logs.tasks.sync_interest_for_superseded_import_batches_task": {"queue": "interest"},
    "logs.tasks.process_one_import_batch_sync_log_task": {"queue": "celery"},
    "logs.tasks.unstuck_import_manual_upload_data": {"queue": "celery"},
    "logs.tasks.send_report_mailing_raw_task": {"queue": "celery"},
    "necronomicon.tasks.prepare_batches": {"queue": "celery"},
    "necronomicon.tasks.delete_batches_targets": {"queue": "celery"},
    "necronomicon.tasks.clean_expired": {"queue": "celery"},
    "necronomicon.tasks.delete_batch_targets": {"queue": "celery"},
    "necronomicon.tasks.prepare_batch": {"queue": "celery"},
    "organizations.tasks.erms_sync_organizations_task": {"queue": "celery"},
    "publications.tasks.sync_platform_title_links_task": {"queue": "interest"},
    "publications.tasks.delete_platform_data_task": {"queue": "import"},
    "publications.tasks.merge_titles_task": {"queue": "interest"},
    "publications.tasks.process_title_overlap_batch_task": {"queue": "celery"},
    "publications.tasks.update_all_arrival_curves_task": {"queue": "celery"},
    "publications.tasks.erms_sync_platforms_task": {"queue": "celery"},
    "recache.tasks.find_and_renew_first_due_cached_query_task": {"queue": "celery"},
    "recache.tasks.renew_cached_query_task": {"queue": "celery"},
    "recache.tasks.remove_old_cached_queries_task": {"queue": "celery"},
    "scheduler.tasks.plan_schedulers_triggering": {"queue": "sushi"},
    "scheduler.tasks.trigger_scheduler": {"queue": "sushi"},
    "scheduler.tasks.update_automatic_harvesting": {"queue": "sushi"},
    "sushi.tasks.plan_to_delete_credentials_task": {"queue": "sushi"},
    "sushi.tasks.send_harvesting_report_task": {"queue": "celery"},
    "sushi.tasks.send_harvesting_reports_task": {"queue": "celery"},
    "sushi.tasks.send_grouped_harvesting_report_task": {"queue": "celery"},
    "sushi.tasks.send_grouped_harvesting_reports_task": {"queue": "celery"},
    "tags.tasks.reprocess_due_tagging_batches_task": {"queue": "celery"},
    "tags.tasks.tagging_batch_assign_tag_task": {"queue": "celery"},
    "tags.tasks.tagging_batch_preflight_task": {"queue": "celery"},
    "tags.tasks.tagging_batch_unassign_task": {"queue": "celery"},
    "django_celus_registry.tasks.update_registry_models": {"queue": "celery"},
    "ch_export.tasks.export_to_ch_task": {"queue": "ch_export"},
    "ch_export.tasks.start_export_tasks": {"queue": "ch_export"},
}


# FlexibleDataExport settings
EXPORT_DELETING_PERIOD = timedelta(days=config("EXPORT_DELETING_DAYS", cast=int, default=7))


def randmin(a=0, b=59):
    return str(randint(a, b))


CELERY_BEAT_SCHEDULE = {
    "smart_interest_sync_task": {
        "task": "logs.tasks.smart_interest_sync_task",
        "schedule": schedule(run_every=timedelta(minutes=10)),
        "options": {"expires": 10 * 60},
    },
    "sync_materialized_reports_task": {
        "task": "logs.tasks.sync_materialized_reports_task",
        "schedule": schedule(run_every=timedelta(minutes=37)),
        "options": {"expires": 37 * 60},
    },
    "import_new_sushi_attempts_task": {
        "task": "logs.tasks.import_new_sushi_attempts_task",
        "schedule": schedule(run_every=timedelta(minutes=5)),
        "options": {"expires": 5 * 60},
    },
    "find_and_renew_first_due_cached_query_task": {
        "task": "recache.tasks.find_and_renew_first_due_cached_query_task",
        "schedule": schedule(run_every=timedelta(minutes=29)),
        "options": {"expires": 29 * 60},
    },
    "scheduler_plan_fetching": {
        "task": "scheduler.tasks.plan_schedulers_triggering",
        "schedule": schedule(run_every=timedelta(minutes=1)),
        "options": {"expires": 60},
    },
    "plan_to_delete_credentials_task": {
        "task": "sushi.tasks.plan_to_delete_credentials_task",
        "schedule": schedule(run_every=timedelta(minutes=5)),
        "options": {"expires": 60},
    },
    "process_outstanding_import_batch_sync_logs_task": {
        "task": "logs.tasks.process_outstanding_import_batch_sync_logs_task",
        "schedule": schedule(run_every=timedelta(minutes=7)),
        "options": {"expires": 7 * 60},
    },
    "mdu_prepare_preflights": {
        "task": "logs.tasks.prepare_preflights",
        "schedule": schedule(run_every=timedelta(minutes=5)),
        "options": {"expires": 5 * 60},
    },
    "mdu_unstuck_manual_imports": {
        "task": "logs.tasks.unstuck_import_manual_upload_data",
        "schedule": schedule(run_every=timedelta(minutes=5)),
        "options": {"expires": 5 * 60},
    },
    "empty_task_export": {
        "task": "core.tasks.empty_task_export",
        "schedule": schedule(run_every=timedelta(minutes=8)),
        "options": {"expires": 8 * 60},
    },
    "necronomicon_prepare": {
        "task": "necronomicon.tasks.prepare_batches",
        "schedule": schedule(run_every=timedelta(hours=1)),
        "options": {"expires": 60 * 60},
    },
    "necronomicon_delete": {
        "task": "necronomicon.tasks.delete_batches_targets",
        "schedule": schedule(run_every=timedelta(hours=1)),
        "options": {"expires": 60 * 60},
    },
    "necronomicon_expired": {
        "task": "necronomicon.tasks.clean_expired",
        "schedule": crontab(hour="1", minute="0"),
        "options": {"expires": 60 * 60},
    },
    "update_prometheus_db_stats": {
        "task": "core.tasks.update_prometheus_db_stats",
        "schedule": schedule(run_every=timedelta(minutes=57)),
        "options": {"expires": 57 * 60},
    },
    "send_unsent_event_emails_task": {
        "task": "events.tasks.send_unsent_event_emails_task",
        "schedule": schedule(run_every=timedelta(minutes=15)),
        "options": {"expires": 15 * 60},
    },
    # crontab schedules - daily stuff
    "sync_organizationplatform_records_task": {
        "task": "logs.tasks.sync_organizationplatform_records_task",
        "schedule": crontab(hour="23", minute=randmin(0, 40)),  # every day at 23:00-23:40
        "options": {"expires": 24 * 60 * 60},
    },
    "scheduler_update_automatic_harvesting": {
        "task": "scheduler.tasks.update_automatic_harvesting",
        "schedule": crontab(hour="23", minute="50"),  # every day at 23:50
        "options": {"expires": 24 * 60 * 60},
    },
    "sync_platform_title_links_task": {
        "task": "publications.tasks.sync_platform_title_links_task",
        "schedule": crontab(hour="0", minute=randmin(0, 29)),  # every day at 0:00-0:29
        "options": {"expires": 24 * 60 * 60},
    },
    "merge_titles_task": {
        "task": "publications.tasks.merge_titles_task",
        "schedule": crontab(hour="0", minute=randmin(30, 59)),  # every day at 0:30-0:59
        "options": {"expires": 24 * 60 * 60},
    },
    "update_report_approx_record_count_task": {
        "task": "logs.tasks.update_report_approx_record_count_task",
        "schedule": crontab(hour="1", minute=randmin()),  # every day between 1:00 and 1:59
        "options": {"expires": 24 * 60 * 60},
    },
    "remove_old_cached_queries_task": {
        "task": "recache.tasks.remove_old_cached_queries_task",
        "schedule": crontab(hour="2", minute="17"),  # every day at 2:17
        "options": {"expires": 24 * 60 * 60},
    },
    "delete_expired_flexible_data_exports_task": {
        "task": "export.tasks.delete_expired_flexible_data_exports_task",
        "schedule": crontab(hour="3", minute="0"),  # every day at 3:00
        "options": {"expires": 24 * 60 * 60},
    },
    "reprocess_due_tagging_batches_task": {
        "task": "tags.tasks.reprocess_due_tagging_batches_task",
        "schedule": crontab(hour="3", minute=randmin()),  # between 3:00 and 3:59
        "options": {"expires": 24 * 60 * 60},
    },
    "update_all_arrival_curves_task": {
        "task": "publications.tasks.update_all_arrival_curves_task",
        "schedule": crontab(day_of_month="1", hour="0", minute="1"),  # on each month start
        "options": {"expires": 60 * 60},
    },
    "send_harvesting_reports_task": {
        "task": "sushi.tasks.send_harvesting_reports_task",
        "schedule": crontab(day_of_month="1", hour="0", minute="1"),  # on each month start
        "options": {"expires": 60 * 60},
    },
    "send_due_report_mailings_task": {
        # in the present version of the code, the task only makes sense on the last day of the month
        # but to make sure that if we change the code, the task is not run on the wrong day,
        # we run it every day - it will just do nothing if there are no mailings to send
        "task": "logs.tasks.send_due_report_mailings_task",
        "schedule": crontab(hour="4", minute=randmin(0, 59)),  # every day at 4:00-4:59
        "options": {"expires": 24 * 60 * 60},
    },
    "send_grouped_harvesting_reports_task": {
        "task": "sushi.tasks.send_grouped_harvesting_reports_task",
        "schedule": crontab(day_of_month="1", hour="0", minute="30"),  # on each month start
        "options": {"expires": 60 * 60},
    },
    "update_registry_models_task": {
        "task": "django_celus_registry.tasks.update_registry_models",
        "schedule": crontab(hour="2", minute=randmin()),  # between 2:00 and 2:59
        "options": {"expires": 60 * 60},
    },
}


if not USE_REGISTRY_AS_KNOWLEDGEBASE:
    # We are using regular knowledgebase => add the sync tasks
    CELERY_BEAT_SCHEDULE["sync_key_prefixes_with_all_knowledgebases_task"] = {
        "task": "knowledgebase.tasks.sync_key_prefixes_with_all_knowledgebases_task",
        "schedule": crontab(hour="3", minute=randmin()),  # between 3:00 and 3:59
        "options": {"expires": 24 * 60 * 60},
    }
    CELERY_BEAT_SCHEDULE["sync_all_with_knowledgebase_task"] = {
        "task": "knowledgebase.tasks.sync_all_with_knowledgebase_task",
        "schedule": crontab(hour="2", minute=randmin()),  # between 2:00 and 2:59
        "options": {"expires": 24 * 60 * 60},
    }

# add ERMS related tasks
ERMS_CELERY_SCHEDULE = {
    "erms_sync_platforms_task": {
        "task": "publications.tasks.erms_sync_platforms_task",
        "schedule": schedule(run_every=timedelta(minutes=30)),
        "options": {"expires": 30 * 60},
    },
    "erms_sync_organizations_task": {
        "task": "organizations.tasks.erms_sync_organizations_task",
        "schedule": schedule(run_every=timedelta(days=1)),
        "options": {"expires": 24 * 60 * 60},
    },
    "erms_sync_users_and_identities_task": {
        "task": "core.tasks.erms_sync_users_and_identities_task",
        "schedule": schedule(run_every=timedelta(minutes=30)),
        "options": {"expires": 30 * 60},
    },
}
if USES_ERMS:
    CELERY_BEAT_SCHEDULE.update(ERMS_CELERY_SCHEDULE)


# add clickhouse related tasks
CLICKHOUSE_CELERY_SCHEDULE = {
    "compare_db_with_clickhouse_delayed_task": {
        "task": "logs.tasks.compare_db_with_clickhouse_delayed_task",
        "schedule": crontab(hour="22", minute=randmin()),  # every day between 22:00 and 22:59
        "options": {"expires": 22 * 60 * 60},  # expires in 22 hours to leave room for random delays
    },
    # the following task is not strictly speaking clickhouse targeted task, but it needs clickhouse,
    # so it is bundled with the other clickhouse tasks
    "find_split_accesslogs_with_the_same_title_task": {
        "task": "logs.tasks.find_split_accesslogs_with_the_same_title_task",
        "schedule": crontab(hour="23", minute=randmin()),  # every day between 23:00 and 23:59
        "options": {"expires": 22 * 60 * 60},
    },
}
if CLICKHOUSE_SYNC_ACTIVE:
    CELERY_BEAT_SCHEDULE.update(CLICKHOUSE_CELERY_SCHEDULE)

MAXIMUS_CELERY_SCHEDULE = {
    "sync_with_maximus_task": {
        "task": "core.tasks.sync_with_maximus_task",
        "schedule": crontab(minute=randmin(0, 20)),  # every hour at 0-20 minutes
        "options": {"expires": 30 * 60},
    }
}

if MAXIMUS_URL and MAXIMUS_TOKEN:
    CELERY_BEAT_SCHEDULE.update(MAXIMUS_CELERY_SCHEDULE)

# allauth config
ACCOUNT_EMAIL_REQUIRED = True
ACCOUNT_USERNAME_REQUIRED = False
ACCOUNT_AUTHENTICATION_METHOD = "email"
ACCOUNT_EMAIL_VERIFICATION = "optional"  # send verification email, but not required for login
ACCOUNT_EMAIL_CONFIRMATION_HMAC = False  # Confirmation will be stored in db
ACCOUNT_ADAPTER = "core.account.CelusAccountAdapter"
# EMAIL_CONFIRMATION_COOLDOWN means how long the user has to wait before they can request another
# confirmation email. The default is 3 minutes, but we set it to 1 second in DEBUG mode
# to make testing easier
EMAIL_CONFIRMATION_COOLDOWN = config("EMAIL_CONFIRMATION_COOLDOWN", default=1 if DEBUG else 3 * 60)
REST_AUTH = {"REGISTER_SERIALIZER": "core.account.CelusRegisterSerializer", "TOKEN_MODEL": None}

# impersonate
IMPERSONATE = {
    "CUSTOM_USER_QUERYSET": "impersonate_api.permissions.users_impersonable",
    "CUSTOM_ALLOW": "impersonate_api.permissions.check_allow_impersonate",
    "ADMIN_DELETE_PERMISSION": True,
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"level": "DEBUG", "class": "logging.StreamHandler", "formatter": "colored"},
        "errorlog": {
            "class": "logging.handlers.WatchedFileHandler",
            "filename": BASE_DIR / "error.log",
        },
        "mail_admins": {
            "level": "ERROR",
            "class": "django.utils.log.AdminEmailHandler",
            "email_backend": "django_ntfy.ExponentialRateLimitBackends",
        },
    },
    "loggers": {
        "celus_pycounter": {"level": "INFO"},
        "django.db": {"level": "INFO"},
        "requests": {"level": "INFO"},
        "django": {"level": "ERROR", "handlers": ["errorlog", "mail_admins"], "propagate": True},
        "logs.logic.materialized_interest": {"level": "INFO"},
        "postgres_copy": {"level": "ERROR"},
        "django_cachalot": {"level": "DEBUG"},
        "core.middleware": {"level": "DEBUG"},
        "celus_nibbler": {"level": "INFO"},
        "factory": {"level": "INFO"},
        "faker": {"level": "INFO"},
        "clickhouse_driver": {
            "level": config(
                "CLICKHOUSE_DRIVER_LOG_LEVEL",
                default="INFO",
                cast=Choices(["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]),
            )
        },
    },
    "formatters": {
        "colored": {"()": "colorlog.ColoredFormatter", "format": "%(log_color)s%(message)s"}
    },
    "root": {"level": "DEBUG", "handlers": ["console"]},
}

# the following is used by the QueryLoggingMiddleware to log all queries to the console if True
LOG_ALL_QUERIES = config("LOG_ALL_QUERIES", default=False, cast=bool)

# requestlogs
CLICKHOUSE_REQUEST_LOGGING = config("CLICKHOUSE_REQUEST_LOGGING", default=False, cast=bool)
CLICKHOUSE_CELERY_TASK_LOGGING = config("CLICKHOUSE_CELERY_TASK_LOGGING", default=False, cast=bool)
CLICKHOUSE_LOGGING_DB = config("CLICKHOUSE_LOGGING_DB", default=CLICKHOUSE_DB)
CLICKHOUSE_LOGGING_USER = config("CLICKHOUSE_LOGGING_USER", default=CLICKHOUSE_USER)
CLICKHOUSE_LOGGING_PASSWORD = config("CLICKHOUSE_LOGGING_PASSWORD", default=CLICKHOUSE_PASSWORD)
CLICKHOUSE_LOGGING_HOST = config("CLICKHOUSE_LOGGING_HOST", default=CLICKHOUSE_HOST)
CLICKHOUSE_LOGGING_PORT = config("CLICKHOUSE_LOGGING_PORT", default=CLICKHOUSE_PORT, cast=int)
CLICKHOUSE_LOGGING_SECURE = config(
    "CLICKHOUSE_LOGGING_SECURE", default=CLICKHOUSE_SECURE, cast=bool
)
CLICKHOUSE_LOGGING_VERIFY = config("CLICKHOUSE_LOGGING_VERIFY", default=False, cast=bool)

CLICKHOUSE_EXPORT_USER = config("CLICKHOUSE_EXPORT_USER", default="")
CLICKHOUSE_EXPORT_PASSWORD = config("CLICKHOUSE_EXPORT_PASSWORD", default="")
CLICKHOUSE_EXPORT_HOST = config("CLICKHOUSE_EXPORT_HOST", default="")
CLICKHOUSE_EXPORT_PORT = config("CLICKHOUSE_EXPORT_PORT", default=9000, cast=int)
CLICKHOUSE_EXPORT_SECURE = config("CLICKHOUSE_EXPORT_SECURE", default=False, cast=bool)
CLICKHOUSE_EXPORT_VERIFY = config("CLICKHOUSE_EXPORT_VERIFY", default=False, cast=bool)
CLICKHOUSE_EXPORT_PASSWORD_LENGTH = config(
    "CLICKHOUSE_EXPORT_PASSWORD_LENGTH", default=24, cast=int
)
CLICKHOUSE_EXPORT_MANUAL_COOLDOWN_HOURS = config(
    "CLICKHOUSE_EXPORT_MANUAL_COOLDOWN_HOURS", default=10, cast=int
)
# will be displayed in UI + part of API
CLICKHOUSE_DATA_HUB_HTTP_PORT = config("CLICKHOUSE_DATA_HUB_HTTP_PORT", default=8443, cast=int)
CLICKHOUSE_DATA_HUB_TCP_PORT = config("CLICKHOUSE_DATA_HUB_TCP_PORT", default=9440, cast=int)
PAID_DATA_HUB = config("PAID_DATA_HUB", default=False, cast=bool)

if CLICKHOUSE_EXPORT_HOST:
    CELERY_BEAT_SCHEDULE["regular_export_to_data_hub"] = {
        "task": "ch_export.tasks.start_export_tasks",
        "schedule": crontab(hour="2", minute=randmin()),  # every day at 2:00-2:59
    }

# we buffer logging messages in redis, so we can send them to clickhouse in batches
# the following defines the redis instance to use
REQUEST_LOGGING_REDIS_HOST = config("REQUEST_LOGGING_REDIS_HOST", default="localhost")
REQUEST_LOGGING_REDIS_PORT = config("REQUEST_LOGGING_REDIS_PORT", default=6379, cast=int)
REQUEST_LOGGING_REDIS_DB = config("REQUEST_LOGGING_REDIS_DB", default=0, cast=int)
REQUEST_LOGGING_REDIS_KEY = config("REQUEST_LOGGING_REDIS_KEY", default="request_logs")
CELERY_LOGGING_REDIS_KEY = config("CELERY_LOGGING_REDIS_KEY", default="celery_logs")
# names of tasks that should not be logged
CELERY_LOGGING_IGNORED_TASKS = config("CELERY_LOGGING_IGNORED_TASKS", default="", cast=Csv())
# how often should the celery task flushing request logs into external database be run (in seconds)
REQUEST_LOGGING_FLUSH_INTERVAL = config("REQUEST_LOGGING_FLUSH_INTERVAL", default=120, cast=int)
# when synchronizing request logs, do not submit more than REQUEST_LOGGING_BUFFER_SIZE
# records at once
REQUEST_LOGGING_BUFFER_SIZE = config("REQUEST_LOGGING_BUFFER_SIZE", default=10_000, cast=int)

if CLICKHOUSE_REQUEST_LOGGING:
    REQUESTLOGS = {
        "STORAGE_CLASS": "core.request_logging.capture.RedisBufferStorage",
        "ENTRY_CLASS": "requestlogs.entries.RequestLogEntry",
        "SERIALIZER_CLASS": "requestlogs.storages.BaseEntrySerializer",
        "SECRETS": ["password", "token", "password1", "password2"],
        "METHODS": ("GET", "PUT", "PATCH", "POST", "DELETE"),
        "IGNORE_PATHS": ["/metrics"],
        "JSON_ENSURE_ASCII": False,
    }
    MIDDLEWARE.insert(2, "requestlogs.middleware.RequestLogsMiddleware")
    CELERY_BEAT_SCHEDULE["flush_request_logs_to_clickhouse"] = {
        "task": "core.tasks.flush_request_logs_to_clickhouse",
        "schedule": schedule(run_every=timedelta(seconds=REQUEST_LOGGING_FLUSH_INTERVAL)),
        "options": {"expires": REQUEST_LOGGING_FLUSH_INTERVAL},
    }

# hopefully temporary hacks
SILENCED_SYSTEM_CHECKS = []

# instance configuration
# django stuff
SECRET_KEY = config("SECRET_KEY")
ALLOWED_HOSTS = config("ALLOWED_HOSTS", cast=Csv(), default=[])

# other django stuff
MAILGUN_API_KEY = config("MAILGUN_API_KEY", default="")
if MAILGUN_API_KEY:
    # if we have the mailgun api key, we activate mailgun
    INSTALLED_APPS += ["anymail"]
    EMAIL_BACKEND = "anymail.backends.mailgun.EmailBackend"
    ANYMAIL = {
        "MAILGUN_API_KEY": MAILGUN_API_KEY,
        "MAILGUN_SENDER_DOMAIN": config("MAILGUN_SENDER_DOMAIN", default="mg.celus.net"),
        "MAILGUN_API_URL": config("MAILGUN_API_URL", default="https://api.eu.mailgun.net/v3"),
    }

# NTFY stuff configuration
NTFY_BASE_URL = config("NTFY_BASE_URL", default="https://ntfy.sh/")
NTFY_DEFAULT_TOPIC = config("NTFY_DEFAULT_TOPIC", default="")
# TODO official persistent icon for celus
NTFY_DEFAULT_ICON_URL = config("NTFY_DEFAULT_ICON_URL", "https://idemo.celus.net/favicon.ico")
NTFY_DEFAULT_TAGS = config("NTFY_DEFAULT_TAGS", default="rotating_light", cast=Csv())
NTFY_DEFAULT_PRIORITY = config("NTFY_DEFAULT_PRIORITY", default=4, cast=int)
# decide which mail backends to activate by default
default_ntfy_backends = []
if MAILGUN_API_KEY:
    default_ntfy_backends.append("anymail.backends.mailgun.EmailBackend")
else:
    # use standard email backend when MG is not used
    default_ntfy_backends.append("django.core.mail.backends.smtp.EmailBackend")
if NTFY_DEFAULT_TOPIC:
    default_ntfy_backends.append("django_ntfy.NtfyBackend")
EMAIL_EXPONENTIAL_RATE_LIMIT_BACKENDS = config(
    "EMAIL_EXPONENTIAL_RATE_LIMIT_BACKENDS", default=",".join(default_ntfy_backends), cast=Csv()
)
EMAIL_EXPONENTIAL_RATE_LIMIT_TIMEOUT = config(
    "EMAIL_EXPONENTIAL_RATE_LIMIT_TIMEOUT", default=60 * 60 * 12, cast=int
)


# ERMS related stuff
ERMS_API_URL = config("ERMS_API_URL", default="https://erms.czechelib.cz/api/")
if ERMS_API_URL:
    from erms.api import ERMS, ERMSError

    try:
        ERMS.check_url(ERMS_API_URL)
    except ERMSError as e:
        raise ImproperlyConfigured("ERMS_API_URL") from e


EDUID_IDENTITY_HEADER = config("EDUID_IDENTITY_HEADER", default="HTTP_X_IDENTITY")
# organizations whose users should have access to all
MASTER_ORGANIZATIONS = config("MASTER_ORGANIZATIONS", cast=Csv(), default="NTK-61387142-CEL")
# should we try to authenticate against ERMS before trying local data?
LIVE_ERMS_AUTHENTICATION = config("LIVE_ERMS_AUTHENTICATION", cast=bool, default=USES_ERMS)
# this is the currency used for price calculation
REFERENCE_CURRENCY = config("REFERENCE_CURRENCY", default="CZK")
# quantiles to use when computing the curve of SUSHI data arrival times
SUSHI_ARRIVAL_STATS_QUANTILES = config(
    "SUSHI_ARRIVAL_STATS_QUANTILES",
    cast=Csv(float),
    default="0.01, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 1",
)

# CELUS features configuration
# is this installation intended for one consortium
CONSORTIAL_INSTALLATION = config("CONSORTIAL_INSTALLATION", cast=bool, default=True)

# user authentication and registration
# should users be allowed to create accounts themselves
ALLOW_USER_REGISTRATION = config("ALLOW_USER_REGISTRATION", cast=bool, default=False)

# Allow user to create platforms
ALLOW_USER_CREATED_PLATFORMS = config("ALLOW_USER_CREATED_PLATFORMS", cast=bool, default=False)

# Allow to manage organization users
ALLOW_USER_MANAGEMENT = config("ALLOW_USER_MANAGEMENT", cast=bool, default=False)
ALLOW_ORG_ADMINS_TO_MANAGE_USERS = config(
    "ALLOW_ORG_ADMINS_TO_MANAGE_USERS", cast=bool, default=True
)

# Allows to create new metrics during data import
# When False, user has to create metrics via admin,
# which will cause that import fails
AUTOMATICALLY_CREATE_METRICS = config("AUTOMATICALLY_CREATE_METRICS", cast=bool, default=True)

# Credentials which should be skipped during celery import
FAKE_SUSHI_URLS = ["https://sashimi.celus.net/"]

# the following influences the backend - empty data will be returned for the RTs listed below
# as of now, the computation of coverage for interest is not perfect, so we disable it by default
REPORT_TYPES_WITHOUT_COVERAGE = config(
    "REPORT_TYPES_WITHOUT_COVERAGE", cast=Csv(), default="interest"
)

# at which probability levels should automatic harvesting be planned
# see arrival_probabilities for more details
AUTO_HARVESTING_PROBABILITIES = config(
    "AUTO_HARVESTING_PROBABILITIES", cast=Csv(float), default="0.5, 0.75, 0.875, 0.95, 1.0"
)

# maximum number of columns allowed in reporting queries
REPORTING_MAXIMUM_POSSIBLE_COLUMNS = config(
    "REPORTINGMAXIMUM_POSSIBLE_COLUMNS", cast=int, default=200
)

# social authentication providers
SITE_ID = config("SITE_ID", cast=int, default=1)

# CELUS servers from which the data will be harvested.
# These IPs are displayed in frontend so that customer knows,
# which addresses to register with his provider
HARVESTER_IPV4_ADDRESSES = config("HARVESTER_IPV4_ADDRESSES", cast=Csv(), default="")
HARVESTER_IPV6_ADDRESSES = config("HARVESTER_IPV6_ADDRESSES", cast=Csv(), default="")

# User Agent which will be used to harvest data
# When empty, default nigiri User Agent will be used
HARVESTER_USER_AGENT = config("HARVESTER_USER_AGENT", default="")

# Some internal CELUS config values
# The number of records that should be processed at once in import_counter_records
# it influences RAM consumption and speed.
# A reasonable minimum is 10_000 which has almost no RAM impact, but the speed is not that great.
# The default of 50_000 leads to about 2.5x speed up over 10k for a 500k file, but requires about
# extra 150 MB of RAM (for a 400 MB total).
# If there is enough memory available, it may help to increase the size to 100k or more
# but as there are not so many so large files there anyway, it probably does not make much sense
COUNTER_RECORD_BUFFER_SIZE = config("COUNTER_RECORD_BUFFER_SIZE", cast=int, default="50_000")

# When looking for import batches which contain the same title twice as a result of title merging,
# we process data by batches of import_batches. This reduces the memory consumption in clickhouse
# Here we define the size of the batch to be able to adjust it flexibly
# The default value of 200 was arrived at by testing on a copy of K1 with 200k import batches
# and minimizes the memory consumption with some speed penalty.
# The results for info were:
# 1000: 2.4 GB, 1m24s
#  500: 2.1 GB, 1m40s
#  200: 1.6 GB, 2m14s
#  100: 1.6 GB, 3m9s
SPLIT_LOGS_BATCH_SIZE = config("SPLIT_LOGS_BATCH_SIZE", cast=int, default=200)

# When running check_materialized_reports, the following materialized reports should be checked
# This setting makes it possible to only use a subset of the reports on a specific instance
# The default value excludes "Interest without item", which takes a long time to sync and is not
# useful unless item support is enabled
ACTIVE_MATERIALIZED_REPORTS = config(
    "ACTIVE_MATERIALIZED_REPORTS",
    cast=Csv(delimiter=";"),
    default="Interest without title and item;"
    "C5 TR without title;"
    "C51 TR without title;"
    "C5 TR without title, YOP, Publisher and COUNTER Platform;"
    "C51 TR without title, YOP, Publisher and COUNTER Platform",
)

# should specialized reports marked as preview be exposed at all?
# when True, they will be shown to consortium admins only, otherwise not at all
SHOW_PREVIEW_SPECIALIZED_REPORTS = config(
    "SHOW_PREVIEW_SPECIALIZED_REPORTS", cast=bool, default=False
)

# Email
ADMINS = config("ADMINS", cast=Csv(cast=Csv(post_process=tuple), delimiter=";"), default="")
EMAIL_SUBJECT_PREFIX = config("EMAIL_SUBJECT_PREFIX", default="[Stats] ")
SERVER_EMAIL = config("SERVER_EMAIL", default="root@localhost")
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="root@localhost")
EMAIL_HOST = config("EMAIL_HOST", default="localhost")
# customer care admins - they receive emails about new users, organizations, etc.
CUSTOMER_CARE_ADMINS = (
    config(
        "CUSTOMER_CARE_ADMINS", cast=Csv(cast=Csv(post_process=tuple), delimiter=";"), default=""
    )
    or ADMINS
)

# password reset and invitation token timeout (in seconds)
# the purpose of the timeout is to guard against someone getting access to an old email account
# with unused reset tokens, so it should be safe to have it set to longer period than the default
# 3 days. It would make the invitation links much more convenient.
#
# https://docs.djangoproject.com/en/3.2/ref/settings/#password-reset-timeout
#
PASSWORD_RESET_TIMEOUT = config("PASSWORD_RESET_TIMEOUT", cast=int, default=864000)  # 10 days

# django-sesame config - this is used for the "magic link" login used by websockets
SESAME_MAX_AGE = 30  # 30 seconds

CELUS_ADMIN_SITE_PATH = config("CELUS_ADMIN_SITE_PATH", default="wsEc67YNV2sq/")

# contacts with customers
CONTACT_EMAIL = "ask@celus.net"
SUBJECT_FOR_IMPORT_CREDENTIALS_EMAIL = "Credentials - COUNTER 5 import"

# sentry
SENTRY_ENVIRONMENT = config("SENTRY_ENVIRONMENT", default="unknown")
SENTRY_RELEASE = config("SENTRY_RELEASE", default="")
SENTRY_URL = config("SENTRY_URL", default="")
if SENTRY_URL:
    from sentry_sdk.integrations.clickhouse_driver import ClickhouseDriverIntegration

    def filter_events(event, hint):
        """
        The /metrics endpoint is called very often and it is not necessary to send all of them
        to Sentry. This function filters out the /metrics endpoint calls.
        """
        if event.get("type") == "transaction" and event.get("transaction") == "/metrics":
            # I am not sure if the type=transaction is necessary, but I want to make sure
            # that other events are not filtered out by mistake
            return None
        return event

    def traces_sampler(sampling_context):
        """
        This function is used to sample traces. We use it to drop traces for celery tasks.
        In thoery, this could be done by using just `before_send_transaction` filter,
        (as `filter_events` does), but from my testing, it looks like the event filtering
        does not work without the sampling function being present (or other source of sampling).
        So we do the sampling here - it may have an added benefit of making the decision
        earlier and thus saving some CPU cycles.
        """
        if ps := sampling_context.get("parent_sampled"):
            # use the parent's sampling decision if it is available
            # recommended by Sentry documentation (https://docs.sentry.io/platforms/python/sampling/)
            return ps
        if sampling_context.get("transaction_context", {}).get("op") == "queue.task.celery":
            # drop traces for celery tasks
            name = sampling_context.get("transaction_context", {}).get("name")
            logger.debug("sentry: dropping trace for celery task: %s", name)
            return 0
        # default to 1 (sample all)
        return 1

    # we disable the clickhouse driver integration because it captures all the inserted data
    # which leads to memory issues in production when syncing a lot of data into the public
    # clickhouse. Similar issues may occur when inserting data to the normal clickhouse,
    # but the amount is not as big, so we did not spot it there before.
    sentry_sdk.init(
        dsn=SENTRY_URL,
        integrations=[DjangoIntegration(), CeleryIntegration(), RedisIntegration()],
        disabled_integrations=[ClickhouseDriverIntegration()],
        send_default_pii=True,
        environment=SENTRY_ENVIRONMENT,
        release=f"celus-{SENTRY_RELEASE}" if SENTRY_RELEASE else None,
        before_send_transaction=filter_events,
        traces_sampler=traces_sampler,
    )
    # ignore pycounter errors
    ignore_logger("celus_pycounter.sushi")

# Releases and Changelog
RELEASES_SOURCEFILE = config("RELEASES_SOURCEFILE", default="RELEASES.yaml")

# celus format import support
ALLOW_CELUS_FORMAT_IMPORT = config("ALLOW_CELUS_FORMAT_IMPORT", cast=bool, default=False)
# nibbler
ENABLE_RAW_DATA_IMPORT = config(
    "ENABLE_RAW_DATA_IMPORT", cast=Choices(["All", "PerOrg", "None"]), default="None"
)
DISABLE_NIBBLER_PARSER_VERSION_CHECK = config(
    "DISABLE_NIBBLER_PARSER_VERSION_CHECK", cast=bool, default=False
)

# export sushi credentials
TEMPLATE_FOR_SUSHI_CRED_IMPORT_CONSORTIUM = (
    Path(__file__).parent.parent.parent
    / "apps/sushi/templates/Template_for_SushiCredentials_import_consortium.xlsx"
)
TEMPLATE_FOR_SUSHI_CRED_IMPORT_SINGLE_ORG = (
    Path(__file__).parent.parent.parent
    / "apps/sushi/templates/Template_for_SushiCredentials_import_singleorg.xlsx"
)

# overrides whitelisted report type per platform using CSV file
WHITELISTED_OVERRIDE_CSV_PATH = config("WHITELISTED_OVERRIDE_CSV_PATH", default="")

# Events
CREATE_USER_WELCOME_EVENTS = config("CREATE_USER_WELCOME_EVENTS", cast=bool, default=True)

# Octopus - our "sso" solution
OCTOPUS_HMAC_KEY = config("OCTOPUS_HMAC_KEY", default="")
OCTOPUS_HMAC_ALGO = config("OCTOPUS_HMAC_ALGO", default="sha256")

# External registration URL - when set, registration link will redirect to this URL
EXTERNAL_REGISTRATION_URL = config("EXTERNAL_REGISTRATION_URL", default="")

# Management commands runnable from the UI
# the format is a semicolon-separated list of tuples (app_name, command_name)
EXPOSED_MANAGEMENT_COMMANDS = config(
    "EXPOSED_MANAGEMENT_COMMANDS",
    cast=Csv(cast=Csv(post_process=tuple), delimiter=";"),
    default="organizations,load_sushi_credentials_from_xlsx;organizations,load_sushi_credentials",
)

# COUNTER Validator integration
COUNTER_VALIDATOR_URL = config(
    "COUNTER_VALIDATOR_URL", default="https://validator.countermetrics.org/"
)

# the following settings will be made available to the frontend via the API
EXPORTED_SETTINGS = [
    "ALLOW_CELUS_FORMAT_IMPORT",
    "ALLOW_EDUID_LOGIN",
    "ALLOW_EMAIL_LOGIN",
    "ALLOW_USER_CREATED_PLATFORMS",
    "ALLOW_USER_MANAGEMENT",
    "ALLOW_ORG_ADMINS_TO_MANAGE_USERS",
    "ALLOW_USER_REGISTRATION",
    "AUTO_HARVESTING_PROBABILITIES",
    "AUTOMATICALLY_CREATE_METRICS",
    "CELUS_ADMIN_SITE_PATH",
    "CLICKHOUSE_QUERY_ACTIVE",
    "CLICKHOUSE_EXPORT_HOST",
    "CONSORTIAL_INSTALLATION",
    "CONTACT_EMAIL",
    "COUNTER_VALIDATOR_URL",
    "ENABLE_RAW_DATA_IMPORT",
    "EXPORT_DELETING_PERIOD",
    "EXTERNAL_REGISTRATION_URL",
    "HARVESTER_IPV4_ADDRESSES",
    "HARVESTER_IPV6_ADDRESSES",
    "LANGUAGES",
    "OTP_ENABLED",
    "PAID_DATA_HUB",
    "REFERENCE_CURRENCY",
    "REPORT_TYPES_WITHOUT_COVERAGE",
    "SUBJECT_FOR_IMPORT_CREDENTIALS_EMAIL",
    "USES_ERMS",
    "USE_REGISTRY_AS_KNOWLEDGEBASE",
    "CLICKHOUSE_DATA_HUB_HTTP_PORT",
    "CLICKHOUSE_DATA_HUB_TCP_PORT",
]

# set environment for this process to REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt
# to validate SSL certificates using the system CA bundle
os.environ["REQUESTS_CA_BUNDLE"] = "/etc/ssl/certs/ca-certificates.crt"

# How many times will celus try to push router prefixes to knowledgebase before it bails
SYNC_ROUTERS_ERROR_LIMIT = config("SYNC_ROUTERS_ERROR_LIMIT", cast=int, default=3)
