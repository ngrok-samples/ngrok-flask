import socket
import sys
from types import SimpleNamespace

import pytest
from flask import Flask

import ngrok_flask
import ngrok_flask.gunicorn


def fake_server(listeners=(), address=(), is_ssl=False):
    logged = []
    return SimpleNamespace(
        LISTENERS=[SimpleNamespace(sock=SimpleNamespace(getsockname=lambda a=a: a)) for a in listeners],
        cfg=SimpleNamespace(address=list(address), is_ssl=is_ssl),
        log=SimpleNamespace(info=lambda msg, *args: logged.append(msg % args)),
        logged=logged,
    )


@pytest.fixture
def opened_by_hook(monkeypatch):
    calls = []

    def fake_open(options, upstream):
        calls.append((options, upstream))
        return "https://example.ngrok.app"

    monkeypatch.setattr("ngrok_flask.gunicorn.open_endpoint", fake_open)
    return calls


def test_opens_one_endpoint_to_the_bound_socket(opened_by_hook):
    server = fake_server(listeners=["/tmp/gunicorn.sock", ("0.0.0.0", 54321)])
    ngrok_flask.gunicorn.when_ready(url="https://a.ngrok.app", pooling=True)(server)

    assert opened_by_hook == [(ngrok_flask.Options(url="https://a.ngrok.app", pooling=True), "http://127.0.0.1:54321")]
    assert server.logged == ["ngrok URL: https://example.ngrok.app"]


def test_ipv6_bind(opened_by_hook):
    ngrok_flask.gunicorn.when_ready()(fake_server(listeners=[("::", 8000, 0, 0)]))

    assert opened_by_hook[0][1] == "http://[::1]:8000"


def test_falls_back_to_the_configured_address_with_reuse_port(opened_by_hook):
    ngrok_flask.gunicorn.when_ready()(fake_server(address=[("127.0.0.1", 8000)]))

    assert opened_by_hook[0][1] == "http://127.0.0.1:8000"


@pytest.mark.parametrize(
    "server, message",
    [
        (fake_server(listeners=["/tmp/gunicorn.sock"], address=["/tmp/gunicorn.sock"]), "TCP address"),
        (fake_server(listeners=[("127.0.0.1", 8000)], is_ssl=True), "already serves your app over HTTPS"),
    ],
)
def test_addresses_ngrok_shouldnt_forward_to_stop_gunicorn_with_one_line(opened_by_hook, server, message):
    # Gunicorn prints a RuntimeError from startup without a traceback and exits 1.
    with pytest.raises(RuntimeError, match=message):
        ngrok_flask.gunicorn.when_ready()(server)

    assert opened_by_hook == []


def test_invalid_settings_fail_when_gunicorn_reads_its_config():
    with pytest.raises(ValueError):
        ngrok_flask.gunicorn.when_ready(url="tcp://1.tcp.ngrok.io:1234")


# Red if run() outside a __main__ guard opens an endpoint in every Gunicorn worker.
def test_run_refuses_inside_gunicorn(monkeypatch, opened):
    monkeypatch.setitem(sys.modules, "gunicorn.arbiter", object())
    app = Flask(__name__)

    with pytest.raises(RuntimeError, match="when_ready"):
        ngrok_flask.run(app)

    assert opened == []


def test_real_socket_address(opened_by_hook):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        ngrok_flask.gunicorn.when_ready()(SimpleNamespace(
            LISTENERS=[SimpleNamespace(sock=sock)],
            cfg=SimpleNamespace(address=[], is_ssl=False),
            log=SimpleNamespace(info=lambda *a: None),
        ))

    assert opened_by_hook[0][1] == f"http://127.0.0.1:{port}"
