import flask, ngrok, os
PORT = 5061
try:
    listener = ngrok.forward(PORT, authtoken_from_env=True)
    print("URL", listener.url(), "pid", os.getpid(), "RUN_MAIN", os.environ.get("WERKZEUG_RUN_MAIN"), flush=True)
except Exception as e:
    print("FORWARD FAILED pid", os.getpid(), "RUN_MAIN", os.environ.get("WERKZEUG_RUN_MAIN"), repr(e)[:200], flush=True)
app = flask.Flask(__name__)
@app.route("/")
def hello():
    return f"hello from {os.getpid()}"
if __name__ == "__main__":
    app.run(port=PORT, debug=True)
