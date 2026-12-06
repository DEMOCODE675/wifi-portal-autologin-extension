"""Sophos XG / Cyberoam HTTP client captive portal protocol implementation."""

from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from enum import StrEnum

import requests

from agent.config import normalize_portal_base_url


class LoginOutcome(StrEnum):
    """Classified outcomes for portal authentication attempts."""

    SUCCESS = "success"
    ALREADY_LOGGED_IN = "already_logged_in"
    FATAL_AUTH_ERROR = "fatal_auth_error"
    TRANSIENT_ERROR = "transient_error"


@dataclass
class PortalResult:
    """Normalized result of a login or logout request."""

    outcome: LoginOutcome
    message: str
    status_text: str = ""
    raw_body: str = ""


_FATAL_PATTERNS = (
    "invalid user",
    "invalid username",
    "invalid password",
    "wrong password",
    "incorrect",
    "authentication failed",
    "login failed",
    "maximum login limit",
    "max login limit",
    "data transfer",
    "quota exceeded",
    "account expired",
    "account disabled",
    "access denied",
    "not allowed",
)

_ALREADY_PATTERNS = (
    "already logged",
    "already signed in",
)

_SUCCESS_PATTERNS = (
    "signed in",
    "logged in",
    "login successful",
)


def _extract_xml_fields(body: str) -> tuple[str, str, str]:
    """Extract (status, ack, message) from Sophos XML with regex fallback."""
    stripped = body.strip()
    if stripped:
        try:
            root = ET.fromstring(stripped)
            status = (root.findtext("status") or "").strip()
            ack = (root.findtext("ack") or "").strip()
            message = (root.findtext("message") or "").strip()
            return status, ack, message
        except ET.ParseError:
            pass

    def _find_tag(tag: str) -> str:
        match = re.search(
            rf"<{tag}>(?:\s*<!\[CDATA\[(.*?)\]\]>\s*|([^<]*))</{tag}>",
            body,
            re.IGNORECASE | re.DOTALL,
        )
        if not match:
            return ""
        return (match.group(1) or match.group(2) or "").strip()

    return _find_tag("status"), _find_tag("ack"), _find_tag("message")


def classify_login_response(body: str, http_status: int = 200) -> PortalResult:
    """Classify a Sophos login.xml or portal HTML response safely."""
    status_text, _, message = _extract_xml_fields(body)
    combined = f"{status_text} {message} {body}".lower()

    if any(pattern in combined for pattern in _FATAL_PATTERNS):
        detail = message or "Authentication rejected by captive portal."
        return PortalResult(
            outcome=LoginOutcome.FATAL_AUTH_ERROR,
            message=detail,
            status_text=status_text,
            raw_body=body,
        )

    if any(pattern in combined for pattern in _ALREADY_PATTERNS):
        return PortalResult(
            outcome=LoginOutcome.ALREADY_LOGGED_IN,
            message=message or "Session is already active.",
            status_text=status_text,
            raw_body=body,
        )

    if status_text.upper() == "LIVE" or any(pattern in combined for pattern in _SUCCESS_PATTERNS):
        return PortalResult(
            outcome=LoginOutcome.SUCCESS,
            message=message or "Signed in successfully.",
            status_text=status_text,
            raw_body=body,
        )

    detail = message or f"Unexpected portal response (HTTP {http_status})."
    return PortalResult(
        outcome=LoginOutcome.TRANSIENT_ERROR,
        message=detail,
        status_text=status_text,
        raw_body=body,
    )


class SophosPortalClient:
    """HTTP client for Sophos/Cyberoam port 8090 captive portal."""

    def __init__(
        self,
        base_url: str,
        *,
        product_type: str = "0",
        verify_tls: bool = True,
        timeout: float = 5.0,
        session: requests.Session | None = None,
    ) -> None:
        self.base_url = normalize_portal_base_url(base_url)
        self.product_type = product_type
        self.verify_tls = verify_tls
        self.timeout = timeout
        self.session = session or requests.Session()

    @staticmethod
    def _timestamp_ms() -> str:
        return str(int(time.time() * 1000))

    def login(self, username: str, password: str) -> PortalResult:
        """Authenticate with /login.xml using mode=191."""
        endpoint = f"{self.base_url}/login.xml"
        payload = {
            "mode": "191",
            "username": username,
            "password": password,
            "a": self._timestamp_ms(),
            "producttype": self.product_type,
        }
        try:
            resp = self.session.post(
                endpoint,
                data=payload,
                timeout=self.timeout,
                verify=self.verify_tls,
            )
        except requests.RequestException as exc:
            return PortalResult(
                outcome=LoginOutcome.TRANSIENT_ERROR,
                message=f"Portal connection error: {exc}",
            )

        if resp.status_code >= 500:
            return PortalResult(
                outcome=LoginOutcome.TRANSIENT_ERROR,
                message=f"Portal returned HTTP {resp.status_code}",
                raw_body=resp.text,
            )
        return classify_login_response(resp.text, http_status=resp.status_code)

    def check_live(self, username: str) -> bool:
        """Send Sophos keep-alive / session check (GET /live?mode=192)."""
        endpoint = f"{self.base_url}/live"
        params = {
            "mode": "192",
            "username": username,
            "a": self._timestamp_ms(),
            "producttype": self.product_type,
        }
        try:
            resp = self.session.get(
                endpoint,
                params=params,
                timeout=self.timeout,
                verify=self.verify_tls,
            )
        except requests.RequestException:
            return False

        if resp.status_code != 200:
            return False
        status_text, ack, _ = _extract_xml_fields(resp.text)
        return ack.lower() == "ack" or status_text.upper() == "LIVE"

    def logout(self, username: str) -> bool:
        """Sign out of the active Sophos session (POST /logout.xml)."""
        endpoint = f"{self.base_url}/logout.xml"
        payload = {
            "mode": "193",
            "username": username,
            "a": self._timestamp_ms(),
            "producttype": self.product_type,
        }
        try:
            resp = self.session.post(
                endpoint,
                data=payload,
                timeout=self.timeout,
                verify=self.verify_tls,
            )
        except requests.RequestException:
            return False

        if resp.status_code != 200:
            return False
        status_text, _, message = _extract_xml_fields(resp.text)
        msg_l = message.lower()
        return status_text.upper() == "LOGIN" or "signed out" in msg_l or "logged out" in msg_l
