import flask, os, sys
print("PROBE", "pid", os.getpid(), "argv0", os.path.basename(sys.argv[0]), "gunicorn_loaded", "gunicorn.arbiter" in sys.modules,
      "RUN_MAIN", os.environ.get("WERKZEUG_RUN_MAIN"), "SERVER_FD", os.environ.get("WERKZEUG_SERVER_FD"),
      "FLASK_RUN_PORT", os.environ.get("FLASK_RUN_PORT"), "SERVER_SOFTWARE", os.environ.get("SERVER_SOFTWARE"), flush=True)
app = flask.Flask(__name__)
if __name__ == "__main__":
    app.run(port=5081, debug=True)
