"""Gunicorn support: one ngrok endpoint, opened from Gunicorn's master process.

    # gunicorn.conf.py
    import ngrok_flask.gunicorn

    when_ready = ngrok_flask.gunicorn.when_ready(url="https://myapp.ngrok.app")

Opening an endpoint per worker instead is the failure this avoids: workers start at the same
moment, ngrok accepts every claim on the URL, and every request then fails with
ERR_NGROK_6030, with no error logged (DESIGN.md, finding 3). The master opens the endpoint
once, after Gunicorn has bound its socket, and forwards to it; Gunicorn spreads requests
across workers as usual. The endpoint survives worker restarts and HUP reloads, because the
master never restarts, and closes when the master exits.

Settings are arguments rather than app.config, because the master doesn't load the app
unless Gunicorn runs with --preload.
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Tuple

from ._endpoint import describe_error, open_endpoint, resolve_options, upstream_url


def when_ready(
    *,
    url: Optional[str] = None,
    pooling: Optional[bool] = None,
    traffic_policy: Optional[str] = None,
    forwarded_headers: Optional[bool] = None,
    binding: Optional[str] = None,
) -> Callable[[Any], None]:
    """A Gunicorn `when_ready` hook that opens the endpoint. Settings are checked now, when
    Gunicorn reads its config, so a mistake fails before anything starts.

    To keep a `when_ready` hook of your own, call this one from it:

        open_ngrok = ngrok_flask.gunicorn.when_ready(url="https://myapp.ngrok.app")

        def when_ready(server):
            open_ngrok(server)
            ...
    """
    options = resolve_options(
        {},
        url=url,
        pooling=pooling,
        traffic_policy=traffic_policy,
        forwarded_headers=forwarded_headers,
        binding=binding,
    )

    def hook(server: Any) -> None:
        try:
            host, port = _bound_address(server)
            public_url = open_endpoint(options, upstream_url(host, port, bool(server.cfg.is_ssl)))
        except (ValueError, TypeError) as err:
            # Gunicorn prints a RuntimeError from startup as one line and exits 1.
            raise RuntimeError(describe_error(err)) from None
        server.log.info("ngrok URL: %s", public_url)

    return hook


def _bound_address(server: Any) -> Tuple[str, int]:
    """The first TCP address Gunicorn listens on, read from the socket so `-b :0` works."""
    for listener in server.LISTENERS:
        address = listener.sock.getsockname()
        if isinstance(address, tuple):
            return address[0], address[1]
    # With reuse_port, each worker binds its own socket and the master has none.
    for address in server.cfg.address:
        if isinstance(address, tuple):
            return address[0], address[1]
    raise ValueError(
        "Gunicorn isn't listening on a TCP address ngrok can forward to. "
        "Bind a host and port, such as -b 127.0.0.1:8000."
    )
