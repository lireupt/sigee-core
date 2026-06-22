import os

import pytest
from django.core.cache import cache
from django.test import override_settings

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")


@pytest.fixture(autouse=True)
def clear_django_cache():
    cache.clear()
    yield


@pytest.fixture(autouse=True)
def disable_throttling(settings):
    """
    Disable DRF throttling globally in tests to avoid shared IP leakage,
    and let individual tests re-enable with override_settings.
    """
    rest_conf = settings.REST_FRAMEWORK.copy()
    rest_conf["DEFAULT_THROTTLE_CLASSES"] = []
    rest_conf["DEFAULT_THROTTLE_RATES"] = {}
    with override_settings(
        REST_FRAMEWORK=rest_conf,
        TESTING=True,
        DISABLE_THROTTLING=True,
        DISABLE_ACCOUNT_LOCKOUT=True,
    ):
        yield


@pytest.fixture
def throttle_cache():
    """
    Ensure throttling cache is clean for tests that explicitly exercise throttling.
    """
    cache.clear()
    yield cache
    cache.clear()
