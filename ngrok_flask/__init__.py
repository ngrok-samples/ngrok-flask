"""Run a Flask app on a public ngrok URL.

The endpoint opens from the command that starts the server, never at import: Flask has no
"server started" hook, and opening at import breaks in two of the three ways a Flask app runs
(see DESIGN.md). Three entry points:

- `flask ngrok run`: `flask run`, plus the URL. Registered through the `flask.commands` entry
  point, so it's there once the package is installed.
- `ngrok_flask.run(app)`: a drop-in for `app.run()`, for `python app.py`.
- `ngrok_flask.gunicorn.when_ready(...)`: a Gunicorn hook that opens one endpoint from the
  master process. See that module.

The first two open the endpoint only outside Werkzeug's reloader child. With the reloader on, the
parent process holds the endpoint and never restarts, so the URL survives every code reload.

Settings come from `app.config` (NGROK_URL, NGROK_POOLING, NGROK_TRAFFIC_POLICY,
NGROK_FORWARDED_HEADERS, NGROK_BINDING), or from `run()`'s keyword arguments, which win. The
authtoken comes from the NGROK_AUTHTOKEN environment variable.
"""

from __future__ import annotations

import os
import sys
from typing import Any, Optional

from flask import Flask
from flask.cli import load_dotenv as load_dotenv_files
from flask.helpers import get_debug_flag, get_load_dotenv
from werkzeug.serving import is_running_from_reloader

from ._endpoint import Options, announce, open_endpoint, resolve_options, upstream_url
from ._version import __version__

__all__ = ["Options", "run", "__version__"]


def run(
    app: Flask,
    host: Optional[str] = None,
    port: Optional[int] = None,
    debug: Optional[bool] = None,
    load_dotenv: bool = True,
    *,
    url: Optional[str] = None,
    pooling: Optional[bool] = None,
    traffic_policy: Optional[str] = None,
    forwarded_headers: Optional[bool] = None,
    binding: Optional[str] = None,
    **options: Any,
) -> None:
    """`app.run()`, with the app on a public ngrok URL. Takes `app.run()`'s arguments, plus
    the ngrok settings, which override `app.config`."""
    # Reached under Gunicorn only when run() sits outside an `if __name__ == "__main__"` guard.
    # Each worker would open its own endpoint for the same URL and start a dev server.
    if "gunicorn.arbiter" in sys.modules:
        raise RuntimeError(
            "ngrok_flask.run() starts Flask's dev server, so it doesn't belong under Gunicorn. "
            "Call it inside `if __name__ == \"__main__\":`, and open the endpoint for Gunicorn with "
            "ngrok_flask.gunicorn.when_ready in gunicorn.conf.py."
        )
    # app.run() does nothing under the flask CLI (it would block the command), so neither do we.
    if os.environ.get("FLASK_RUN_FROM_CLI") != "true" and not is_running_from_reloader():
        resolved = resolve_options(
            app.config,
            url=url,
            pooling=pooling,
            traffic_policy=traffic_policy,
            forwarded_headers=forwarded_headers,
            binding=binding,
        )
        # Resolve the address and debug flag the way app.run() will, before it blocks.
        if get_load_dotenv(load_dotenv):
            load_dotenv_files()
        if debug is not None:
            debug_on = bool(debug)
        else:
            debug_on = get_debug_flag() if "FLASK_DEBUG" in os.environ else app.debug
        sn_host, _, sn_port = (app.config.get("SERVER_NAME") or "").partition(":")
        bind_host = host or sn_host or "127.0.0.1"
        bind_port = int(port) if port or port == 0 else int(sn_port or 5000)
        upstream = upstream_url(bind_host, bind_port, options.get("ssl_context") is not None)

        public_url = open_endpoint(resolved, upstream)
        announce(public_url, debug_on)

    app.run(host=host, port=port, debug=debug, load_dotenv=load_dotenv, **options)
