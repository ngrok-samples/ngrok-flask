import flask, ngrok, os, sys
listener = ngrok.werkzeug_develop()
print("URL", listener.url(), "pid", os.getpid(), "WERKZEUG_RUN_MAIN", os.environ.get("WERKZEUG_RUN_MAIN"), flush=True)
app = flask.Flask(__name__)
@app.route("/")
def hello():
    return f"hello from {os.getpid()}"
app.run(port=int(sys.argv[1]) if len(sys.argv) > 1 else 5000, debug="--debug" in sys.argv)
