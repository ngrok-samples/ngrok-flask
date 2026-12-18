import flask, ngrok, os
listener = ngrok.forward(5071, authtoken_from_env=True)
print("URL", listener.url(), "pid", os.getpid(), flush=True)
app = flask.Flask(__name__)
@app.route("/")
def hello():
    return f"hello from {os.getpid()}"
