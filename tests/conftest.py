from datetime import datetime, timedelta
from unittest.mock import Mock

import matplotlib
import pytest
import requests

matplotlib.use("Agg")

import matplotlib.pyplot as plt


@pytest.fixture(autouse=True)
def offline_tests(monkeypatch):
    """Fail immediately if a test accidentally makes a real HTTP request."""
    def reject_request(*args, **kwargs):
        pytest.fail("Network access is disabled in tests; mock API requests")

    monkeypatch.setattr(requests.sessions.Session, "request", reject_request)


@pytest.fixture(autouse=True)
def close_figures():
    yield
    plt.close("all")


@pytest.fixture
def reading():
    """Build synthetic half-hourly readings with real interval boundaries."""
    def make_reading(start, consumption=1):
        end = datetime.fromisoformat(start.replace("Z", "+00:00")) + timedelta(minutes=30)
        return {
            "interval_start": start,
            "interval_end": end.isoformat(),
            "consumption": consumption,
        }

    return make_reading


@pytest.fixture
def api_response():
    def make_response(payload):
        response = Mock()
        response.json.return_value = payload
        return response

    return make_response
