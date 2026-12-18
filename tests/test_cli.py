import pytest
from click.testing import CliRunner
from flask import Flask
from flask.cli import FlaskGroup


@pytest.fixture
def invoke(monkeypatch):
    """Runs `flask ngrok run ...` against an app, with the server replaced. Returns the
    result and the run_simple calls."""
    served = []
    monkeypatch.setattr("flask.cli.run_simple", lambda *args, **kwargs: served.append((args, kwargs)))

    def invoke(args, config=None, env=None):
        app = Flask(__name__)
        app.config.update(config or {})
        # Loads `flask ngrok` from the installed package's entry point, as `flask` does.
        cli = FlaskGroup(create_app=lambda: app)
        return CliRunner().invoke(cli, args, env=env), served

    return invoke


def test_registers_through_the_flask_commands_entry_point(invoke, opened):
    result, served = invoke(["ngrok", "run", "--port", "5123"], config={"NGROK_POOLING": True})

    assert result.exit_code == 0, result.output
    assert opened[0][0].pooling is True
    assert opened[0][1] == "http://127.0.0.1:5123"
    assert served[0][0][:2] == ("127.0.0.1", 5123)
    assert "https://example.ngrok.app" in result.output


def test_url_flag_overrides_app_config(invoke, opened):
    invoke(["ngrok", "run", "--url", "https://b.ngrok.app"], config={"NGROK_URL": "https://a.ngrok.app"})

    assert opened[0][0].url == "https://b.ngrok.app"


def test_reads_flask_runs_environment_variables(invoke, opened):
    result, served = invoke(["ngrok", "run"], env={"FLASK_RUN_PORT": "5124"})

    assert result.exit_code == 0, result.output
    assert opened[0][1] == "http://127.0.0.1:5124"


def test_debug_turns_on_the_reloader_and_the_warning(invoke, opened):
    result, served = invoke(["ngrok", "run", "--debug"])

    assert served[0][1]["use_reloader"] is True
    assert "debug mode is on" in result.output


def test_reloader_child_serves_without_opening(invoke, opened):
    result, served = invoke(["ngrok", "run", "--debug"], env={"WERKZEUG_RUN_MAIN": "true"})

    assert result.exit_code == 0, result.output
    assert opened == []
    assert len(served) == 1


def test_invalid_settings_fail_before_the_server_starts(invoke, opened):
    result, served = invoke(["ngrok", "run"], config={"NGROK_POLICY": "x"})

    assert result.exit_code != 0
    assert "NGROK_POLICY" in str(result.exception)
    assert served == []
