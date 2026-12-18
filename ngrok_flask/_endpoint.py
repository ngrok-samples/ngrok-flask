"""Options, validation, and opening the endpoint. Shared by `run()` and `flask ngrok run`."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, fields
from typing import Any, List, Mapping, Optional, Tuple
from urllib.parse import urlsplit

import click
import ngrok
import yaml

from ._version import __version__

# app.config key -> Options field.
CONFIG_KEYS = {
    "NGROK_URL": "url",
    "NGROK_POOLING": "pooling",
    "NGROK_TRAFFIC_POLICY": "traffic_policy",
    "NGROK_FORWARDED_HEADERS": "forwarded_headers",
    "NGROK_BINDING": "binding",
}


@dataclass(frozen=True)
class Options:
    """Settings for the app's ngrok endpoint. Deliberately minimal, as in the sibling
    libraries: Traffic Policy supersedes the SDK's per-module options (OAuth, basic auth,
    IP restrictions, headers), so configure those with `traffic_policy`."""

    # The public URL, such as https://myapp.ngrok.app. None uses the account's dev domain.
    url: Optional[str] = None
    # Let several endpoints share one URL, with ngrok load-balancing between them.
    pooling: bool = False
    # A Traffic Policy document, in YAML or JSON. See https://ngrok.com/docs/traffic-policy/.
    traffic_policy: Optional[str] = None
    # Replace any X-Forwarded-* headers a visitor sent with ngrok's own values, at ngrok's
    # edge, so ProxyFix can trust them. Runs before the rules in `traffic_policy`.
    forwarded_headers: bool = False
    # Not usable yet: ngrok-python has no .binding() on any builder (AGENT-1579).
    binding: Optional[str] = None


def resolve_options(config: Mapping[str, Any], **overrides: Any) -> Options:
    """Options from `app.config`'s NGROK_* keys, with non-None `overrides` taking precedence.
    Raises on anything it can check without connecting, so nothing is half-opened."""
    unknown = sorted(k for k in config if k.startswith("NGROK_") and k not in CONFIG_KEYS)
    if "NGROK_AUTHTOKEN" in unknown:
        raise ValueError(
            "app.config['NGROK_AUTHTOKEN'] isn't read. Set the NGROK_AUTHTOKEN environment "
            "variable instead, so the token stays out of your app's config."
        )
    if unknown:
        raise ValueError(
            f"Unknown ngrok setting(s) in app.config: {', '.join(unknown)}. "
            f"Expected any of: {', '.join(CONFIG_KEYS)}."
        )

    values = {field: config[key] for key, field in CONFIG_KEYS.items() if key in config}
    values.update({k: v for k, v in overrides.items() if v is not None})
    options = Options(**values)

    for f in fields(Options):
        value = getattr(options, f.name)
        expected = bool if f.name in ("pooling", "forwarded_headers") else str
        if value is not None and not isinstance(value, expected):
            raise TypeError(f"ngrok setting {f.name} must be a {expected.__name__}, got {value!r}.")
    if options.binding is not None:
        raise NotImplementedError(
            f"binding={options.binding!r} isn't supported yet: ngrok-python has no .binding() "
            "method on any endpoint builder. Tracked in https://linear.app/ngrok/issue/AGENT-1579 ."
        )
    parse_url(options.url)
    if options.forwarded_headers:
        with_forwarded_headers(options.traffic_policy)
    return options


def parse_url(url: Optional[str]) -> Optional[Tuple[str, str]]:
    """(domain, scheme) for the SDK, from `https://myapp.ngrok.app` or a bare `myapp.ngrok.app`.
    None means the account's dev domain."""
    if not url:
        return None
    parts = urlsplit(url if "://" in url else f"https://{url}")
    if parts.scheme not in ("http", "https"):
        raise ValueError(
            f'url "{url}" has scheme "{parts.scheme}:". A Flask app needs an http:// or https:// URL.'
        )
    if parts.port or parts.path not in ("", "/") or parts.query or parts.fragment or not parts.hostname:
        raise ValueError(
            f'url "{url}" should be just a scheme and host, such as https://myapp.ngrok.app, '
            "with no port, path, or query."
        )
    return parts.hostname, parts.scheme.upper()


# ngrok appends its values to a visitor's X-Forwarded-For and -Proto, and passes a visitor's
# X-Forwarded-Host through, so ProxyFix would read a spoofed value. Removing all three and
# setting them again leaves exactly one value each, which is what ProxyFix(x_for=1, x_proto=1,
# x_host=1) trusts. Same rule as @ngrok/express.
FORWARDED_HEADERS_RULE = {
    "name": "NgrokFlaskForwardedHeaders",
    "actions": [
        {"type": "remove-headers", "config": {"headers": ["x-forwarded-for", "x-forwarded-proto", "x-forwarded-host"]}},
        {
            "type": "add-headers",
            "config": {
                "headers": {
                    "x-forwarded-for": "${conn.client_ip}",
                    "x-forwarded-proto": "${req.url.scheme}",
                    "x-forwarded-host": "${req.host}",
                }
            },
        },
    ],
}


def with_forwarded_headers(policy: Optional[str]) -> str:
    """`policy` with the forwarded-headers rule first in on_http_request, as JSON.
    Parses YAML or JSON, since JSON is valid YAML."""
    try:
        doc = yaml.safe_load(policy) if policy else {}
    except yaml.YAMLError as err:
        raise ValueError(f"traffic_policy isn't valid YAML or JSON: {err}") from None
    doc = doc or {}
    if not isinstance(doc, dict):
        raise ValueError("traffic_policy must be a Traffic Policy document, such as on_http_request: [...].")
    rules = doc.get("on_http_request") or []
    if not isinstance(rules, list):
        raise ValueError("traffic_policy's on_http_request must be a list of rules.")
    return json.dumps({**doc, "on_http_request": [FORWARDED_HEADERS_RULE, *rules]})


def upstream_url(host: str, port: int, https: bool) -> str:
    """Where ngrok sends traffic: the address the dev server binds, reachable from this machine."""
    if https:
        # As in the sibling libraries, ngrok talks plain HTTP to the app on this machine. Local
        # HTTPS adds nothing behind ngrok and would mean trusting a self-signed certificate.
        raise ValueError(
            "ngrok already serves your app over HTTPS, and connects to it over HTTP on this "
            "machine. Run the dev server without a certificate (drop --cert or ssl_context)."
        )
    if host.startswith("unix://"):
        raise ValueError("ngrok-flask can't forward to a Unix socket. Pass a host and port instead.")
    if port == 0:
        raise ValueError("Pass a fixed port: with port 0 the server picks one ngrok can't know in advance.")
    if host in ("", "0.0.0.0"):
        host = "127.0.0.1"
    elif host == "::":
        host = "::1"
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}"


# Session and listener for each endpoint this process opened. The SDK closes an endpoint when
# its objects are garbage-collected, so they're kept for the life of the process.
_opened: List[Tuple[Any, Any]] = []


def open_endpoint(options: Options, upstream: str) -> str:
    """Opens the endpoint, forwarding to `upstream`, and returns its public URL. Runs its own
    short-lived event loop; the SDK keeps forwarding on its own threads after it returns."""

    async def connect():
        session = (
            await ngrok.SessionBuilder()
            .authtoken_from_env()
            .client_info("ngrok-flask", __version__)
            .connect()
        )
        builder = session.http_endpoint()
        domain = parse_url(options.url)
        if domain:
            builder = builder.domain(domain[0]).scheme(domain[1])
        if options.pooling:
            builder = builder.pooling_enabled(True)
        policy = with_forwarded_headers(options.traffic_policy) if options.forwarded_headers else options.traffic_policy
        if policy:
            builder = builder.traffic_policy(policy)
        return session, await builder.listen_and_forward(upstream)

    session, listener = asyncio.run(connect())
    _opened.append((session, listener))
    return listener.url()


def describe_error(err: Exception) -> str:
    """One readable message. The SDK reports ngrok errors (no authtoken, URL already online)
    as ValueError(summary, detail, code); ours have just a message."""
    return " ".join(str(arg) for arg in err.args[1:] or err.args)


def announce(url: str, debug: bool) -> None:
    click.echo(f" * ngrok URL: {url}")
    if debug:
        click.secho(
            " * Warning: debug mode is on. When a request fails, anyone with the ngrok URL sees\n"
            "   the traceback, including source code and file paths. Turn it off before sharing the URL.",
            fg="yellow",
            err=True,
        )
