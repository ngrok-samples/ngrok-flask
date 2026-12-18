"""`flask ngrok run`: Flask's own `run` command, with the app on a public ngrok URL."""

from __future__ import annotations

from typing import Any, Optional

import click
from flask.cli import ScriptInfo, pass_script_info, run_command
from flask.helpers import get_debug_flag
from werkzeug.serving import is_running_from_reloader

from ._endpoint import announce, open_endpoint, resolve_options, upstream_url


@pass_script_info
def _run(info: ScriptInfo, url: Optional[str], **run_kwargs: Any) -> None:
    # The reloader child re-runs this command; the parent already holds the endpoint.
    if not is_running_from_reloader():
        app = info.load_app()
        try:
            options = resolve_options(app.config, url=url)
            upstream = upstream_url(run_kwargs["host"], run_kwargs["port"], run_kwargs["cert"] is not None)
            public_url = open_endpoint(options, upstream)
        except (ValueError, TypeError, NotImplementedError) as err:
            # The SDK reports ngrok errors (no authtoken, URL already online) as
            # ValueError(summary, detail, code); ours have just a message.
            raise click.ClickException(" ".join(str(arg) for arg in err.args[1:] or err.args)) from None
        announce(public_url, get_debug_flag())
    click.get_current_context().invoke(run_command, **run_kwargs)


run = click.Command(
    "run",
    callback=_run,
    # Every `flask run` option, including --debug, so this is a drop-in replacement.
    params=[
        *run_command.params,
        click.Option(["--url"], help="The public URL, such as https://myapp.ngrok.app. Overrides NGROK_URL."),
    ],
    help="Run a development server on a public ngrok URL.\n\nTakes every `flask run` option. "
    "Reads NGROK_* settings from app.config and the authtoken from NGROK_AUTHTOKEN.",
    short_help="Run a development server on a public ngrok URL.",
    # Keep `flask run`'s environment variables (FLASK_RUN_PORT, ...) working.
    context_settings={"auto_envvar_prefix": "FLASK_RUN"},
)


@click.group("ngrok", help="Put your Flask app on a public ngrok URL.")
def ngrok_group() -> None:
    pass


ngrok_group.add_command(run)
