import pytest
from flask import Flask

import ngrok_flask


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    served = []
    monkeypatch.setattr(app, "run", lambda **kwargs: served.append(kwargs))
    app.served = served
    return app


def test_opens_the_endpoint_to_the_port_app_run_binds(app, opened):
    ngrok_flask.run(app, port=5123, url="https://a.ngrok.app")

    assert opened == [(ngrok_flask.Options(url="https://a.ngrok.app"), "http://127.0.0.1:5123")]
    assert app.served == [{"host": None, "port": 5123, "debug": None, "load_dotenv": True}]


def test_defaults_to_server_name_then_5000(app, opened):
    ngrok_flask.run(app)
    app.config["SERVER_NAME"] = "0.0.0.0:8080"
    ngrok_flask.run(app)

    assert [upstream for _, upstream in opened] == ["http://127.0.0.1:5000", "http://127.0.0.1:8080"]


def test_ssl_context_is_rejected_because_ngrok_serves_https(app, opened):
    with pytest.raises(ValueError, match="ngrok already serves your app over HTTPS"):
        ngrok_flask.run(app, ssl_context="adhoc")

    assert opened == []
    assert app.served == []


# Red if the reloader's child opens a second endpoint, which ngrok rejects (ERR_NGROK_334).
def test_reloader_child_serves_without_opening(app, opened, monkeypatch):
    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")
    ngrok_flask.run(app, debug=True)

    assert opened == []
    assert len(app.served) == 1


def test_under_the_flask_cli_does_what_app_run_does(app, opened, monkeypatch):
    monkeypatch.setenv("FLASK_RUN_FROM_CLI", "true")
    ngrok_flask.run(app)

    assert opened == []
    assert len(app.served) == 1


def test_warns_when_debug_is_on(app, opened, capsys):
    ngrok_flask.run(app, debug=True)
    assert "debug mode is on" in capsys.readouterr().err

    app.debug = True
    ngrok_flask.run(app)
    assert "debug mode is on" in capsys.readouterr().err

    ngrok_flask.run(app, debug=False)
    assert "debug mode is on" not in capsys.readouterr().err


def test_invalid_settings_raise_before_the_server_starts(app, opened):
    with pytest.raises(NotImplementedError):
        ngrok_flask.run(app, binding="internal")

    assert opened == []
    assert app.served == []
