import os

from django.core.exceptions import ImproperlyConfigured

from .settings import *


if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("These test settings require PostgreSQL.")

TEST_DATABASE_NAME = os.environ.get("DJANGO_TEST_DATABASE_NAME", "")
if not TEST_DATABASE_NAME.startswith("test_gc_reservation_"):
    raise ImproperlyConfigured(
        "Set DJANGO_TEST_DATABASE_NAME to a unique test_gc_reservation_* database name."
    )

DATABASES["default"].setdefault("TEST", {})["NAME"] = TEST_DATABASE_NAME
