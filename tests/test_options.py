import json

import pytest

from ngrok_flask._endpoint import (
    FORWARDED_HEADERS_RULE,
    Options,
    parse_url,
    resolve_options,
    upstream_url,
    with_forwarded_headers,
)


def test_reads_app_config():
    options = resolve_options({"NGROK_URL": "https://a.ngrok.app", "NGROK_POOLING": True, "DEBUG": False})
    assert options == Options(url="https://a.ngrok.app", pooling=True)


def test_overrides_win_over_app_config_and_none_does_not():
    options = resolve_options({"NGROK_URL": "https://a.ngrok.app"}, url="https://b.ngrok.app", pooling=None)
    assert options == Options(url="https://b.ngrok.app")


# Red if a misspelled setting is silently ignored, as ngrok.forward() does with unknown options.
def test_unknown_ngrok_key_raises():
    with pytest.raises(ValueError, match="NGROK_POLICY"):
        resolve_options({"NGROK_POLICY": "on_http_request: []"})


def test_authtoken_in_app_config_points_at_the_environment_variable():
    with pytest.raises(ValueError, match="environment"):
        resolve_options({"NGROK_AUTHTOKEN": "x"})


def test_wrong_type_raises():
    with pytest.raises(TypeError, match="pooling"):
        resolve_options({"NGROK_POOLING": "yes"})


def test_binding_raises_until_the_sdk_supports_it():
    with pytest.raises(NotImplementedError, match="AGENT-1579"):
        resolve_options({}, binding="internal")


@pytest.mark.parametrize(
    "url, expected",
    [
        (None, None),
        ("https://a.ngrok.app", ("a.ngrok.app", "HTTPS")),
        ("http://a.ngrok.app/", ("a.ngrok.app", "HTTP")),
        ("a.ngrok.app", ("a.ngrok.app", "HTTPS")),
    ],
)
def test_parse_url(url, expected):
    assert parse_url(url) == expected


@pytest.mark.parametrize("url", ["tcp://1.tcp.ngrok.io:12345", "https://a.ngrok.app/path", "https://a.ngrok.app:8443"])
def test_parse_url_rejects(url):
    with pytest.raises(ValueError):
        parse_url(url)


def test_forwarded_headers_rule_runs_before_the_users_rules():
    policy = "on_http_request:\n  - actions:\n      - type: deny\non_http_response: []\n"
    doc = json.loads(with_forwarded_headers(policy))
    assert doc["on_http_request"][0] == FORWARDED_HEADERS_RULE
    assert doc["on_http_request"][1] == {"actions": [{"type": "deny"}]}
    assert doc["on_http_response"] == []


def test_forwarded_headers_without_a_policy():
    assert json.loads(with_forwarded_headers(None)) == {"on_http_request": [FORWARDED_HEADERS_RULE]}


def test_forwarded_headers_rejects_a_policy_that_isnt_a_document():
    with pytest.raises(ValueError):
        resolve_options({}, forwarded_headers=True, traffic_policy="- just a list")


@pytest.mark.parametrize(
    "host, expected",
    [
        ("127.0.0.1", "http://127.0.0.1:5000"),
        ("0.0.0.0", "http://127.0.0.1:5000"),
        ("::", "http://[::1]:5000"),
        ("localhost", "http://localhost:5000"),
    ],
)
def test_upstream_url(host, expected):
    assert upstream_url(host, 5000, False) == expected


@pytest.mark.parametrize(
    "host, port, https",
    [("unix:///tmp/app.sock", 5000, False), ("127.0.0.1", 0, False), ("127.0.0.1", 5000, True)],
)
def test_upstream_url_rejects_addresses_ngrok_shouldnt_forward_to(host, port, https):
    with pytest.raises(ValueError):
        upstream_url(host, port, https)
