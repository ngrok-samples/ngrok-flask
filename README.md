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

## Gunicorn

Add the hook to `gunicorn.conf.py`, then start Gunicorn as usual:

```python
# gunicorn.conf.py
import ngrok_flask.gunicorn

when_ready = ngrok_flask.gunicorn.when_ready(
    url="https://myapp.ngrok.app",
    forwarded_headers=True,
)
```

```sh
gunicorn -w 4 app:app
```

The hook opens one endpoint from Gunicorn's master process, pointed at the address Gunicorn bound, and Gunicorn spreads requests across workers as usual. The URL stays up when workers restart or Gunicorn reloads on `HUP`, and closes when Gunicorn stops.

It takes the same settings as `ngrok_flask.run()`: `url`, `traffic_policy`, `forwarded_headers`, and `pooling`. They're arguments rather than `app.config`, because the master process doesn't load your app unless you use `--preload`. Note the call: `when_ready = ngrok_flask.gunicorn.when_ready` without the parentheses fails with "Value must have an arity of: 1".

If you already have a `when_ready` hook, call this one from it:

```python
open_ngrok = ngrok_flask.gunicorn.when_ready(url="https://myapp.ngrok.app")

def when_ready(server):
    open_ngrok(server)
    ...
```

Don't open the endpoint from your app module instead, either with this library or with `ngrok.forward()`. Every worker would open its own endpoint for the same URL at the same moment, ngrok accepts them all, and every request then fails with `ERR_NGROK_6030`, with no error in your logs. `ngrok_flask.run()` raises an error if it runs under Gunicorn.

Things to know:

- **Zero-downtime upgrades (`USR2`) need `pooling=True`.** The new master opens a second endpoint for the same URL while the old one is still running. Without pooling, the new master stops with "already online" (`ERR_NGROK_334`) and the old one keeps serving.
- **Don't call the ngrok SDK from your own code in a worker.** Workers are forked from the master after it starts the SDK, and a forked copy of the SDK hangs when it tries to connect.
- **All traffic passes through the master.** In testing, that cost about 0.1 CPU-seconds per 1,000 requests and about 11 ms per megabyte, a few percent of one core at several hundred requests per second.
- Bind to a TCP address. A Unix socket or `certfile` raises an error, for the same reasons as with the dev server. `-b 127.0.0.1:0` works, because the hook reads the port Gunicorn actually bound.
- uWSGI, Waitress, and other servers aren't supported yet.

## Limitations

- HTTP endpoints only. TCP and TLS URLs raise an error.
- The dev server needs a fixed port. Port `0` and Unix sockets raise an error, because ngrok can't know where to send traffic.
- `--cert` and `ssl_context` raise an error. ngrok already serves your URL over HTTPS and connects to your app over HTTP on your machine, so the dev server doesn't need a certificate.
- No binding (internal or Kubernetes endpoints) until the Python SDK supports it.

## How it works

Flask has no "server started" hook, and it runs your app in different process setups: one process, two with the reloader on, or one per Gunicorn worker. Opening an endpoint when your app module is imported breaks in the last two: under the reloader the second process fails with "already online", and under Gunicorn the URL silently stops working. It also can't know the port the server will use. ngrok-flask opens the endpoint from whatever starts the server instead, which knows the real port and runs once. Under the reloader, the endpoint lives in the parent process, and under Gunicorn, in the master. Neither restarts.

[DESIGN.md](DESIGN.md) has the full reasoning and the experiments behind it.

## License

Licensed under either of [Apache License, Version 2.0](LICENSE-APACHE) or [MIT license](LICENSE-MIT) at your option.
