import pytest
from django.core.cache import cache


@pytest.fixture
def xsrf_headers():
    def _set(client, token="xsrf-test-token"):
        client.cookies["XSRF-TOKEN"] = token
        return {"HTTP_X_XSRF_TOKEN": token}

    return _set


@pytest.fixture
def throttle_cache():
    """
    Ensure throttling cache is clean for tests that explicitly exercise throttling.
    """
    cache.clear()
    yield cache
    cache.clear()
