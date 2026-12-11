from urllib.error import URLError

import pytest
from genesis_sdk import AuthenticationError, Client, PendingApproval, RateLimited, RequestBudgetExceeded


def test_idempotency_retry_reuses_key_and_payload():
    calls = []

    def transport(method, url, headers, body, timeout):
        calls.append((method, url, dict(headers), body))
        if len(calls) == 1:
            raise URLError("ambiguous commit")
        return 200, {}, {"id": "object"}

    sdk = Client("http://127.0.0.1:8000", "secret", transport=transport, sleep=lambda _: None)
    assert sdk.create_object(namespace_id="namespace", name="item", payload={})["id"] == "object"
    assert calls[0][2]["Idempotency-Key"] == calls[1][2]["Idempotency-Key"]
    assert calls[0][3] == calls[1][3]
    assert "secret" not in repr(sdk)


def test_nonidempotent_profile_is_not_replayed():
    calls = []

    def transport(*args):
        calls.append(args)
        raise URLError("failure")

    from genesis_sdk import ConnectionFailure

    with pytest.raises(ConnectionFailure):
        Client("http://localhost:8000", "secret", transport=transport).profile("description")
    assert len(calls) == 1


def test_typed_errors_rate_limit_and_request_budget():
    sleep = []
    sdk = Client(
        "http://localhost:8000",
        "secret",
        transport=lambda *a: (429, {"Retry-After": "300"}, {}),
        sleep=sleep.append,
    )
    with pytest.raises(RateLimited) as error:
        sdk.me()
    assert error.value.retry_after == 300 and not sleep
    with pytest.raises(AuthenticationError):
        Client("http://localhost:8000", "secret", transport=lambda *a: (401, {}, {"detail": "secret"})).me()
    with pytest.raises(PendingApproval):
        Client(
            "http://localhost:8000",
            "secret",
            transport=lambda *a: (403, {}, {"detail": "Enrollment awaiting approval"}),
        ).heartbeat()
    with pytest.raises(RequestBudgetExceeded):
        Client("http://localhost:8000", "secret", max_requests=0).me()


def test_sdk_against_real_api(client, population):
    _, (a, _) = population

    def transport(method, url, headers, body, timeout):
        from urllib.parse import urlsplit

        parsed = urlsplit(url)
        response = client.request(
            method, parsed.path + ("?" + parsed.query if parsed.query else ""), headers=headers, json=body
        )
        return response.status_code, dict(response.headers), response.json()

    sdk = Client("http://localhost:8000", a["token"], transport=transport)
    assert sdk.me()["id"] == a["id"]
    ns = sdk.create_namespace("SDK namespace", public=True, key="stable")
    assert sdk.create_namespace("SDK namespace", public=True, key="stable") == ns
    assert sdk.heartbeat()["next_cursor"] >= 0
    assert sdk.capabilities()["execution_enabled"] is False
