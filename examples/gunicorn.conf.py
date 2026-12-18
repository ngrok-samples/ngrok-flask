"""Run with:

    gunicorn -c examples/gunicorn.conf.py -w 4 --chdir examples app:app
"""

import ngrok_flask.gunicorn

# One endpoint, opened from Gunicorn's master. Workers must not open their own.
when_ready = ngrok_flask.gunicorn.when_ready(forwarded_headers=True)
