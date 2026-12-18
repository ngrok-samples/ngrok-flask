import asyncio, flask, ngrok, os
async def open_endpoint():
    session = await ngrok.SessionBuilder().authtoken_from_env().connect()
    return session, await session.http_endpoint().pooling_enabled(True).listen_and_forward("http://localhost:5071")
session, listener = asyncio.run(open_endpoint())
print("URL", listener.url(), "pid", os.getpid(), flush=True)
app = flask.Flask(__name__)
@app.route("/")
def hello():
    return f"hello from {os.getpid()}"
