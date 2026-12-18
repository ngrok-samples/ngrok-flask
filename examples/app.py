"""Run with either:

    flask --app examples/app.py ngrok run --debug
    python examples/app.py
"""

from flask import Flask, request
from werkzeug.middleware.proxy_fix import ProxyFix

import ngrok_flask

app = Flask(__name__)
# Trust exactly one value per X-Forwarded-* header: the one ngrok's forwarded-headers rule sets.
app.config["NGROK_FORWARDED_HEADERS"] = True
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


@app.route("/")
def index():
    return f"Hello from Flask at {request.url_root}\n"


if __name__ == "__main__":
    ngrok_flask.run(app, port=5000, debug=True)
