import asyncio, flask, ngrok, os, sys
from werkzeug.middleware.proxy_fix import ProxyFix
if os.environ.get("WERKZEUG_RUN_MAIN") != "true":
    async def open_endpoint():
        s = await ngrok.SessionBuilder().authtoken_from_env().connect()
        return s, await s.http_endpoint().listen_and_forward("http://localhost:5091")
    session, listener = asyncio.run(open_endpoint())
    print("URL", listener.url(), flush=True)
app = flask.Flask(__name__)
if "--proxyfix" in sys.argv:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1, x_for=1)
@app.route("/")
def hello():
    return f"scheme={flask.request.scheme} host={flask.request.host} url_root={flask.request.url_root} remote={'set' if flask.request.remote_addr else None} xfh={flask.request.headers.get('X-Forwarded-Host')}"
@app.route("/boom")
def boom():
    raise RuntimeError("boom")
if __name__ == "__main__":
    app.run(port=5091, debug=True)
