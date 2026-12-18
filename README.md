# ngrok-flask

Put your Flask app on a public [ngrok](https://ngrok.com) URL from the command that starts it, with [Traffic Policy](https://ngrok.com/docs/traffic-policy/) for authentication, IP restrictions, and more.

```sh
pip install ngrok-flask
export NGROK_AUTHTOKEN=<YOUR_AUTHTOKEN>
flask --app app ngrok run --debug
```

```
 * ngrok URL: https://example.ngrok.app
 * Serving Flask app 'app'
 * Debug mode: on
```

Get your authtoken from the [ngrok dashboard](https://dashboard.ngrok.com/get-started/your-authtoken).

## Usage

### `flask ngrok run`

`flask ngrok run` is `flask run` with a public URL. It takes every `flask run` option (`--debug`, `--port`, `--host`, and the rest, except `--cert`) and reads the same environment variables, such as `FLASK_RUN_PORT`. Installing the package adds the command, so your app's code doesn't change.

With `--debug`, the URL stays the same while the reloader restarts your app on every save.

### `ngrok_flask.run()`

If you start your app with `python app.py`, replace `app.run()` with `ngrok_flask.run(app)`. It takes the same arguments:

```python
from flask import Flask
import ngrok_flask

app = Flask(__name__)

if __name__ == "__main__":
    ngrok_flask.run(app, port=5000, debug=True)
```

## Settings

Set these in `app.config`, or pass them to `ngrok_flask.run()` in lowercase, without the `NGROK_` prefix (`url=...`). Arguments win over `app.config`, and `flask ngrok run --url` wins over `NGROK_URL`.

| `app.config` key | Type | Description |
| --- | --- | --- |
| `NGROK_URL` | `str` | The public URL, such as `https://myapp.ngrok.app`. Defaults to your account's dev domain. |
| `NGROK_TRAFFIC_POLICY` | `str` | A [Traffic Policy](https://ngrok.com/docs/traffic-policy/) document, in YAML or JSON. |
| `NGROK_FORWARDED_HEADERS` | `bool` | Replace any `X-Forwarded-*` headers a visitor sent with ngrok's own values. See [`request.scheme` is `http` behind ngrok](#requestscheme-is-http-behind-ngrok). |
| `NGROK_POOLING` | `bool` | Share the URL with other endpoints, with ngrok load-balancing between them. Required when something else already serves the same URL. |
| `NGROK_BINDING` | `str` | Not supported yet. The Python SDK can't set an endpoint's binding ([AGENT-1579](https://linear.app/ngrok/issue/AGENT-1579)), so setting it raises an error. |

A misspelled `NGROK_*` key raises an error instead of being ignored. The authtoken comes only from the `NGROK_AUTHTOKEN` environment variable, so it stays out of your app's config.

To set these from environment variables, load them with Flask's `app.config.from_prefixed_env()`. It reads `FLASK_NGROK_URL` into `NGROK_URL`, for example.

For example, to require a username and password:

```python
app.config["NGROK_TRAFFIC_POLICY"] = """
on_http_request:
  - actions:
      - type: basic-auth
        config:
          credentials:
            - "user:password123"
"""
```

## Debug mode on a public URL

When debug mode is on and a request fails, Werkzeug's error page shows the traceback, including your source code and file paths. Through ngrok, anyone with the URL sees it. ngrok-flask prints a warning when debug mode is on. Turn debug mode off before sharing the URL.

Werkzeug 3.0.3 and later won't serve the debugger's interactive console to a request whose `Host` header isn't local, which covers requests through ngrok. This package requires that version. Don't add a Traffic Policy rule that rewrites `Host` to `localhost`, because that would make the console reachable again.

## `request.scheme` is `http` behind ngrok

ngrok connects to your app over plain HTTP on your machine, so `request.scheme` is `http` and `url_for(..., _external=True)` builds `http://` URLs, which breaks OAuth redirect URIs, for example.

Flask's usual fix is Werkzeug's `ProxyFix`, which reads the `X-Forwarded-*` headers. On its own, that isn't safe behind ngrok: ngrok passes a visitor's `X-Forwarded-Host` through, so a visitor who sends `X-Forwarded-Host: evil.example` would set `request.host` to `evil.example`. That's enough to point a password-reset link at someone else's site.

Use `NGROK_FORWARDED_HEADERS` together with `ProxyFix`:

```python
from werkzeug.middleware.proxy_fix import ProxyFix

app.config["NGROK_FORWARDED_HEADERS"] = True
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
```

`NGROK_FORWARDED_HEADERS` adds a rule to your endpoint's Traffic Policy that removes whatever the visitor sent and sets each header from ngrok's own view of the request, so each header has exactly the one value `ProxyFix` trusts. It runs at ngrok's edge, before the rules in your own `NGROK_TRAFFIC_POLICY`.

Skip it if another proxy, such as Cloudflare or a load balancer, sits in front of ngrok. It would replace that proxy's headers. Configure `ProxyFix` for your own chain of proxies instead.

## Production servers

Gunicorn support is planned but not built yet. Don't open an endpoint at import time under Gunicorn, from your app module or with `ngrok.forward()`: every worker opens its own endpoint for the same URL at the same moment, ngrok accepts them all, and every request then fails with `ERR_NGROK_6030`, with no error in your logs. [DESIGN.md](DESIGN.md) has the details.

## Limitations

- HTTP endpoints only. TCP and TLS URLs raise an error.
- The server needs a fixed port. Port `0` and Unix sockets raise an error, because ngrok can't know where to send traffic.
- `--cert` and `ssl_context` raise an error. ngrok already serves your URL over HTTPS and connects to your app over HTTP on your machine, so the dev server doesn't need a certificate.
- No binding (internal or Kubernetes endpoints) until the Python SDK supports it.

## How it works

Flask has no "server started" hook, and it runs your app in different process setups: one process, or two with the reloader on. Opening an endpoint when your app module is imported breaks under the reloader, where the second process fails with "already online", and it can't know the port the server will use. ngrok-flask opens the endpoint from the command that starts the server instead, which knows the real port and runs once. Under the reloader, the endpoint lives in the parent process, which never restarts.

[DESIGN.md](DESIGN.md) has the full reasoning and the experiments behind it.

## License

Licensed under either of [Apache License, Version 2.0](LICENSE-APACHE) or [MIT license](LICENSE-MIT) at your option.
