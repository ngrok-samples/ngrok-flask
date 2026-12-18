import pytest

import ngrok_flask.cli  # noqa: F401  (so monkeypatch can find it by path)


@pytest.fixture
def opened(monkeypatch):
    """Replaces the network call. Records (options, upstream) per endpoint opened."""
    calls = []

    def fake_open(options, upstream):
        calls.append((options, upstream))
        return "https://example.ngrok.app"

    monkeypatch.setattr("ngrok_flask.open_endpoint", fake_open)
    monkeypatch.setattr("ngrok_flask.cli.open_endpoint", fake_open)
    for var in ("WERKZEUG_RUN_MAIN", "FLASK_RUN_FROM_CLI", "FLASK_DEBUG"):
        monkeypatch.delenv(var, raising=False)
    return calls
