"""Unit tests for Sophos/Cyberoam portal protocol client and response parsing."""

from __future__ import annotations

from dataclasses import dataclass

import requests

from agent.portal_client import LoginOutcome, SophosPortalClient, classify_login_response


@dataclass
class _DummyResponse:
    status_code: int
    text: str


class _DummySession:
    def __init__(
        self,
        responses: list[_DummyResponse] | None = None,
        exc: Exception | None = None,
    ) -> None:
        self.responses = responses or []
        self.exc = exc
        self.calls: list[tuple[str, str, dict]] = []

    def post(self, url: str, data: dict, timeout: float, verify: bool) -> _DummyResponse:
        self.calls.append(("POST", url, data))
        if self.exc:
            raise self.exc
        return self.responses.pop(0)

    def get(self, url: str, params: dict, timeout: float, verify: bool) -> _DummyResponse:
        self.calls.append(("GET", url, params))
        if self.exc:
            raise self.exc
        return self.responses.pop(0)


def test_classify_login_success_xml() -> None:
    xml = (
        "<requestresponse><status>LIVE</status>"
        "<message><![CDATA[You are signed in as student1]]></message></requestresponse>"
    )
    res = classify_login_response(xml)
    assert res.outcome == LoginOutcome.SUCCESS
    assert "student1" in res.message


def test_classify_invalid_credentials_is_fatal() -> None:
    xml = (
        "<requestresponse><status>LOGIN</status>"
        "<message><![CDATA[Invalid user name/Password.]]></message></requestresponse>"
    )
    res = classify_login_response(xml)
    assert res.outcome == LoginOutcome.FATAL_AUTH_ERROR
    assert "Invalid user name" in res.message


def test_classify_quota_exceeded_is_fatal() -> None:
    xml = (
        "<requestresponse><status>LOGIN</status>"
        "<message><![CDATA[Your data transfer has been exceeded.]]></message></requestresponse>"
    )
    res = classify_login_response(xml)
    assert res.outcome == LoginOutcome.FATAL_AUTH_ERROR


def test_classify_already_logged_in() -> None:
    xml = (
        "<requestresponse><status>LOGIN</status>"
        "<message>You are already logged in.</message></requestresponse>"
    )
    res = classify_login_response(xml)
    assert res.outcome == LoginOutcome.ALREADY_LOGGED_IN


def test_client_login_live_logout() -> None:
    session = _DummySession(
        responses=[
            _DummyResponse(
                200,
                "<requestresponse><status>LIVE</status>"
                "<message>Signed in as alice</message></requestresponse>",
            ),
            _DummyResponse(200, "<requestresponse><ack>ack</ack></requestresponse>"),
            _DummyResponse(
                200,
                "<requestresponse><status>LOGIN</status>"
                "<message>You have signed out</message></requestresponse>",
            ),
        ]
    )
    client = SophosPortalClient(
        "http://192.168.176.1:8090/httpclient.html",
        session=session,  # type: ignore[arg-type]
    )

    login_res = client.login("alice", "secret")
    assert login_res.outcome == LoginOutcome.SUCCESS
    assert session.calls[0][1] == "http://192.168.176.1:8090/login.xml"
    assert session.calls[0][2]["mode"] == "191"

    assert client.check_live("alice") is True
    assert session.calls[1][1] == "http://192.168.176.1:8090/live"
    assert session.calls[1][2]["mode"] == "192"

    assert client.logout("alice") is True
    assert session.calls[2][1] == "http://192.168.176.1:8090/logout.xml"
    assert session.calls[2][2]["mode"] == "193"


def test_client_network_timeout_returns_transient() -> None:
    session = _DummySession(exc=requests.Timeout("timed out"))
    client = SophosPortalClient("http://192.168.176.1:8090", session=session)  # type: ignore[arg-type]
    res = client.login("alice", "secret")
    assert res.outcome == LoginOutcome.TRANSIENT_ERROR
