# ngrok + Flask Integration — Design Sketch (v0)

> **Reading this doc:** it focuses on what makes Flask different from the six framework
> libraries that already shipped, and what can go wrong. Everything marked **confirmed live**
> was run against real ngrok endpoints on macOS with Python 3.13, Flask 3.1.3, Werkzeug 3.1.9,
> Gunicorn 27.0.1, and ngrok-python 1.8.0 (the latest on PyPI). The scripts are in
> [`experiments/`](experiments/). Tracking: [CENG-117](https://linear.app/ngrok/issue/CENG-117).

Seventh in the "ngrok SDK + popular framework" series, after `ngrok-nextjs`, `ngrok-axum`,
`ngrok-fastapi`, `ngrok-gin`, `@ngrok/express`, and `ngrok-spring`. It uses the same Python SDK as
`ngrok-fastapi`, against Flask instead of FastAPI.

**Why Flask:** it ranks in search for ngrok, but sends developers to the raw Python SDK page. The
SDK has a one-file Flask example, and the docs have a short "Using ngrok with Flask" guide that
points at the CLI or the SDK. Neither is a finished path.

## The short version

Every other library hooks into one place where the framework says "the server is starting": a
lifespan, a listen callback, an embedded-server event. **Flask has no such place.** Flask apps run
under at least three different process models, and the obvious hook (do it when the app is
imported) fails differently in each:

| How the app runs | Processes that import the app | What import-time `ngrok.forward()` does |
| --- | --- | --- |
| `python app.py` / `flask run`, no reloader | 1 | Works. |
| `app.run(debug=True)` / `flask run --debug` | 2: reloader parent + server child | The parent opens the endpoint. The child fails with `ERR_NGROK_334` (already online), which crashes it on import unless caught. |
| `gunicorn -w N` | N workers | **Every worker "succeeds", and the URL is down**: every request returns `ERR_NGROK_6030`. No process logs an error. |

On top of that, the port the server will bind isn't knowable at import time in any of these
modes. So the design moves the hook out of import time into the commands that start the server:
a `flask ngrok run` command, a `run()` wrapper for `python app.py`, and Gunicorn server hooks.

## How Flask differs from the other integrations

| | FastAPI | Express | Spring Boot | **Flask** |
| --- | --- | --- | --- | --- |
| Server-start hook | ASGI lifespan | `app.listen()` callback | `WebServerInitializedEvent` | **None.** WSGI has no lifecycle. |
| Processes per server | 1 | 1 | 1 | **2 with the reloader, N under Gunicorn** |
| Port known where the hook runs | Yes (config) | Yes (same call) | Yes (from the event) | **No.** `flask run --port` doesn't export it. |
| Dev and prod servers | uvicorn for both | Node for both | Embedded Tomcat for both | **Werkzeug in dev, Gunicorn/uWSGI/Waitress in prod** |
| Debug mode risk | none | none | none | **Werkzeug's interactive debugger** |
| Forwarded-header fix | n/a | `trust proxy` | n/a | **`ProxyFix` middleware** |
| SDK binding support | No (AGENT-1579) | Yes | No | **No (AGENT-1579, still in Triage)** |

## Confirmed live

### 1. The SDK's own Flask helper breaks the reloader and localhost

`ngrok-python` ships `ngrok.werkzeug_develop()`, used by its `examples/flask-ngrok.py`. It opens
a listener, sets `WERKZEUG_SERVER_FD` to the listener's socket, and sets `WERKZEUG_RUN_MAIN=true`
so Werkzeug serves on that socket.

- **It works publicly** with a plain `app.run()`.
- **The app no longer answers on `localhost`.** The port passed to `app.run()` is ignored, because
  Werkzeug serves only on ngrok's socket.
- **With `debug=True`, the first file save kills the app.** `WERKZEUG_RUN_MAIN=true` is the flag
  Werkzeug uses to mean "I'm the reloader's child". The process runs the file watcher, and on a
  change it exits with code 3 for a parent to restart it. There is no parent, so the app is gone.

So the library shouldn't wrap `werkzeug_develop()`, and the docs guide shouldn't point at it for
debug mode.

### 2. The reloader runs the app twice, and the parent is the right place for the endpoint

With `app.run(debug=True)` or `flask run --debug`, Werkzeug starts a parent process that imports
the app, then spawns a child that imports it again and serves. In Flask 3.1, the `flask run`
parent imports the app too. `WERKZEUG_RUN_MAIN` is unset in the parent and `"true"` in the child.

Forwarding at import:

- The parent opens the endpoint. The child, seconds later, fails with
  `ValueError: ... The endpoint '<url>' is already online` (`ERR_NGROK_334`). Uncaught, that kills
  the child at import, so the app never serves.
- Caught, it works, and **better than expected**: the parent's endpoint forwards to the port the
  child serves on, and survives every code reload, because the parent never restarts. The URL
  never drops while editing.

**Rule:** open the endpoint only where `WERKZEUG_RUN_MAIN != "true"`. That gives one endpoint per
dev server, stable across reloads. If the child crashes (a syntax error), the endpoint stays up
and returns `ERR_NGROK_8012` until the next save, which is the honest state.

### 3. Gunicorn workers race, and ngrok accepts every one of them

`gunicorn -w 2` with `ngrok.forward()` at import, three runs in a row: **both workers printed the
public URL with no error, and every request returned `ERR_NGROK_6030`** ("The url has multiple
endpoints, but they do not all have pooling enabled"). Same with 4 workers.

This differs from finding 2. When two sessions claim a URL seconds apart, the second gets
`ERR_NGROK_334`. When they claim it at the same moment, ngrok accepts both and then refuses to
route. From the app's side, startup succeeded and the URL is dead.

The library's collision guard (inherited from the other libraries) can't catch this: it compares
configs within one process, and each worker has one config.

**Platform question for the gateway team:** is accepting both registrations in the race window
intended? Returning `ERR_NGROK_334` to the loser, as in the sequential case, would turn a silent
outage into a startup error. Same team as the `ReplaceHttpForwardHeaders` thread.

### 4. `ngrok.forward()` silently ignores options it doesn't know

`ngrok.forward(port, pooling_enabled=True)` and `ngrok.forward(port, definitely_not_an_option=1)`
both succeed. The first one doesn't enable pooling, which is why per-worker pooling through
`forward()` still returned `ERR_NGROK_6030`. The library must use the session builder
(`session.http_endpoint().pooling_enabled(True)...`), as `ngrok-fastapi` does. Worth filing on
ngrok-python: unknown options should raise.

### 5. Three Gunicorn setups that work

| Setup | Result |
| --- | --- |
| Pooling in every worker, through the builder | Works. ngrok load-balances across N endpoints, each forwarding to the same bind port. Costs N agent sessions. |
| `--preload`, endpoint opened in the master at import | Works. One endpoint, requests spread across workers. Survives `HUP`. |
| `when_ready` hook in `gunicorn.conf.py`, opened in the master | Works. One endpoint, survives `HUP` (the hook doesn't re-run). Doesn't need `--preload`, and reads the real bind address from the server. |

The SDK's `ngrok-asgi` runner also works in front of a plain WSGI Gunicorn, despite the name. But
it has no Traffic Policy or pooling flags (found in the FastAPI design), so it isn't a substitute.

**Recommended:** the `when_ready` hook. It's the only option that is one endpoint, one session,
and the right port by construction, without changing how the app is loaded.

### 6. Nothing at import time knows the port

At import, under every entry point: `FLASK_RUN_PORT` is unset even with `flask run --port 5082`,
and `WERKZEUG_SERVER_FD` exists only in the reloader child. Gunicorn is detectable
(`SERVER_SOFTWARE=gunicorn/27.0.1`, `gunicorn.arbiter` in `sys.modules`), but a worker and a
`--preload` master look the same.

An import-time extension (`NgrokFlask(app, port=...)`, the Flask-idiomatic shape) would have to
take the port as config. A wrong port makes the URL return `ERR_NGROK_8012` while the app looks
fine locally. FastAPI has the same weakness, but there the hook and the server config sit side by
side. In Flask, the port is usually in a different file or a CLI flag.

### 7. Debug mode serves tracebacks publicly

With `debug=True` and Werkzeug 3.1.9, a request through ngrok that raises an exception returns
Werkzeug's debugger page: full source lines and absolute file paths. Werkzeug blocks the dangerous
parts, because the request's `Host` is the ngrok domain rather than a trusted local host. The
console is off (`EVALEX = false`), `/console` returns 400, and PIN auth returns 400. The same
request on `localhost` gets the console.

That protection is recent. **Werkzeug 3.0.3** (May 2024) added the rule that debugger requests
must come from `localhost`, `.localhost`, or `127.0.0.1`. Before that, the PIN-protected console
was reachable through any public URL. It also depends on `Host` staying the ngrok domain: a
Traffic Policy that rewrites `Host` to `localhost` would turn the console back on.

### 8. Forwarded headers: same problem as Express, Flask's own fix

Behind ngrok, Flask sees `request.scheme == "http"`, so `url_for(..., _external=True)` builds
`http://` URLs (wrong OAuth redirect URIs). The standard fix is Werkzeug's
`ProxyFix(x_proto=1, x_host=1, x_for=1)`. With it, a request carrying
`X-Forwarded-Host: evil.example` sets `request.host` to `evil.example`, because ngrok passes the
visitor's value through. This is the same issue `@ngrok/express` solved with `forwardedHeaders`,
a Traffic Policy rule that replaces every `X-Forwarded-*` header with ngrok's own values.

### Also confirmed

- **`listen_and_forward()` returns promptly** and keeps forwarding after `asyncio.run()` closes
  its loop, so the FastAPI deadlock (`listener.forward()` never returns) doesn't apply if the
  library uses `listen_and_forward`.
- **Ctrl+C shuts down cleanly** with the SDK helper and under Gunicorn, the two setups where
  shutdown was timed, and the URL goes to `ERR_NGROK_3200` (offline).
- **Builder pooling and the dev domain** behave the same as in the other libraries. Traffic
  Policy wasn't exercised here.

## Proposed shape

Hook into the commands that start the server, not the app import.

1. **`flask ngrok run`** for development. A Flask CLI command registered through the
   `flask.commands` entry point, so it appears once the package is installed. It takes the same
   flags as `flask run`, opens the endpoint in the CLI process (which becomes the reloader parent),
   then hands off to Flask's own `run`. The port is right by construction and the URL survives
   reloads. Mirrors `npx @ngrok/nextjs dev`.
2. **`ngrok_flask.run(app, **run_kwargs)`** for `python app.py` users. A drop-in for
   `app.run()`. It opens the endpoint only when `WERKZEUG_RUN_MAIN != "true"`, then calls
   `app.run()` with the same arguments.
3. **`ngrok_flask.gunicorn`** for Gunicorn. A `when_ready` hook to set in `gunicorn.conf.py`.
   It opens one endpoint from the master to the address Gunicorn actually bound. (An `on_exit`
   hook turned out to be unnecessary; see Phasing.)

All three share one config and one builder path (`SessionBuilder` → `http_endpoint()` →
`listen_and_forward()`), with `client_info("ngrok-flask", version)`.

**Not offered:** an import-time `init_app()` extension (findings 2, 3, 6), and a
`werkzeug_develop()` wrapper (finding 1). If the library finds itself running inside a Gunicorn
worker, it should raise with a pointer to the Gunicorn hooks rather than open an endpoint.

**Config:** same fields as `ngrok-fastapi` (`url`, `pooling`, `traffic_policy`, `binding`), plus
`forwarded_headers` from Express. `binding` raises `NotImplementedError` until AGENT-1579 ships,
as in `ngrok-fastapi`. No `port`: each entry point knows it.

## Risks

Ranked by how bad the failure is and how likely a user hits it.

1. **Silent outage under multi-process servers (high).** Finding 3. Anyone who opens an endpoint
   per worker without pooling gets a URL that never works and no error. Mitigated by steering
   Gunicorn users to the `when_ready` hook and raising inside workers. Not mitigated for servers
   the library doesn't know about (uWSGI, Waitress, mod_wsgi).
2. **Debugger and tracebacks on a public URL (high for older Werkzeug, medium now).** Finding 7.
   Proposed: require `werkzeug>=3.0.3`, print a warning when debug mode is on, and document never
   rewriting `Host` to `localhost`.
3. **Spoofable forwarded headers (medium).** Finding 8. Flask's standard fix makes the app trust
   a visitor-controlled `Host`. Proposed: `forwarded_headers=True` (the Express approach) plus
   docs on the matching `ProxyFix` settings.
4. **Three entry points to document and test (medium).** More surface than any sibling, and the
   most likely cause of support questions ("which one do I use?"). The docs page should lead with
   `flask ngrok run`.
5. **Forking after the SDK starts (medium, partly verified).** The Gunicorn hook and `--preload`
   start the SDK's native runtime threads in the master, then fork workers. Workers worked
   through requests and a `HUP` reload. But a worker that calls the ngrok SDK itself after the
   fork could hang, because forked children don't inherit the runtime's threads. Not tested.
6. **Port 5000 on macOS (low).** Flask's default port collides with AirPlay Receiver. Flask's own
   bind fails first with "Address already in use", so it's loud, not silent. Not reproduced here
   (AirPlay Receiver is off on this machine). The existing docs guide already warns about it.
7. **Windows (unknown).** Gunicorn doesn't run on Windows, and Waitress (the usual Windows choice)
   has no server hook. The reloader path should behave the same, but nothing here was tested on
   Windows.
8. **No binding (known).** AGENT-1579 is still in Triage. Same gap as `ngrok-fastapi` and
   `ngrok-spring`.

## Open questions

- **Where config lives.** Flask idiom is `app.config` (`NGROK_URL`, `NGROK_TRAFFIC_POLICY`, ...).
  That works for `flask ngrok run` and `run()`, which have the app. The Gunicorn hook would have to
  load the app in the master to read it, which is what `--preload` does and what some apps avoid.
  Options: env vars everywhere, or `app.config` for dev plus hook arguments for Gunicorn.
- **Is a `flask ngrok run` command acceptable, or does it need to be `flask run` itself?**
  Overriding `flask run` is possible through the same entry point but would surprise users.
- **uWSGI and Waitress:** document "use the CLI" or add hooks? uWSGI has a master and a
  `--lazy-apps` mode with the same two shapes as Gunicorn.
- **Gateway team:** the race in finding 3. Fixing it platform-side helps every SDK user, not just
  this library.
- **SDK team:** `ngrok.forward()` ignoring unknown options (finding 4), and whether
  `werkzeug_develop()` should be fixed or deprecated (finding 1).

## Phasing (tentative)

1. **Built.** `flask ngrok run` and `run()`, with the reloader rule, config, `forwarded_headers`,
   and the debug-mode warning. This covers the dev loop, which is what the search traffic wants.
   Config is `app.config` (`NGROK_*` keys, unknown ones raise), `run()` keyword arguments, and
   `flask ngrok run --url`. `--cert` and `ssl_context` raise: like the sibling libraries, ngrok
   talks plain HTTP to the app on this machine, so local HTTPS would only add a self-signed
   certificate to trust. Verified live: reloads keep the URL, basic-auth policy, `--url`, a
   spoofed `X-Forwarded-Host` ignored with `ProxyFix`, `--cert` and a missing authtoken both
   fail before the server starts, and Ctrl+C takes the URL offline (`ERR_NGROK_3200`).
2. **Built.** `ngrok_flask.gunicorn.when_ready(**settings)` returns a `when_ready` hook. Settings
   are arguments, checked when Gunicorn reads its config. No `on_exit` hook: the endpoint
   closes with the master. `run()` raises when `gunicorn.arbiter` is loaded. Verified live:
   - 4 workers share the requests, with `-b 127.0.0.1:0` (the hook reads the bound port).
   - The URL survives `HUP`, a `kill -9` of a worker, and `--max-requests 3` recycling 20
     workers. Forked workers exiting don't close the master's endpoint.
   - `TERM` and Ctrl+C take it offline (`ERR_NGROK_3200`).
   - A missing authtoken, a Unix-socket-only bind, and bad settings stop Gunicorn with a
     message, exit 1.
   - `USR2` without pooling: the new master stops with `ERR_NGROK_334`, and the old keeps
     serving. With `pooling=True`, the upgrade works.
   - Risk 5 confirmed: a worker that uses the ngrok SDK itself hangs at `connect` after the
     master started the SDK (it works without the hook). Documented. If it matters, the hook
     could hold the endpoint in a separately spawned helper process instead of the master.
   - Load: 1,000 requests at concurrency 20 ran at 374 requests/s, all 200s. The master used
     0.09 CPU-seconds for them, and 0.22 for 20 MB of responses. The master isn't the
     bottleneck.
3. Publish to PyPI through trusted publishing, then the surfaces in CENG-118 to CENG-122.

## Reproducing

Set `NGROK_AUTHTOKEN`, install `flask gunicorn ngrok` in a venv, and run from `experiments/`.
`run.sh` restores the default SIGINT handler, because background jobs in a non-interactive shell
start with SIGINT ignored, which makes Ctrl+C look broken when it isn't.

| Finding | Command |
| --- | --- |
| 1 | `python sdk_example.py 5051 --debug`, then edit the file |
| 2 | `python naive.py`, or `flask --app naive run --debug --port 5061` |
| 3 | `gunicorn -w 2 -b 127.0.0.1:5071 gnaive:app` |
| 5 | `gunicorn -w 3 -b 127.0.0.1:5071 gbuilder:app`; `gunicorn -w 2 --preload ... gnaive:app`; `gunicorn -c gconf.py -w 2 ... plain:app` |
| 6 | `probe_env.py` under each entry point |
| 7, 8 | `python dbg.py` / `python dbg.py --proxyfix`, then request `/boom` and send `X-Forwarded-Host` |
