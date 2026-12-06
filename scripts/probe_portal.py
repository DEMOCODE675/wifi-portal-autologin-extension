"""Inspect a live Sophos/Cyberoam captive portal page without sending credentials."""

from __future__ import annotations

import argparse
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

import requests


class FormInspector(HTMLParser):
    """Extract HTML forms, input names, and script references from a portal page."""

    def __init__(self) -> None:
        super().__init__()
        self.forms: list[dict[str, object]] = []
        self.script_srcs: list[str] = []
        self.inline_scripts: list[str] = []
        self._current_form: dict[str, object] | None = None
        self._in_script = False
        self._script_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        tag_l = tag.lower()
        if tag_l == "form":
            self._current_form = {
                "action": attr_map.get("action", ""),
                "method": attr_map.get("method", "GET").upper(),
                "inputs": [],
            }
            self.forms.append(self._current_form)
        elif tag_l == "input" and self._current_form is not None:
            inputs = self._current_form["inputs"]
            assert isinstance(inputs, list)
            inputs.append(
                {
                    "name": attr_map.get("name", ""),
                    "id": attr_map.get("id", ""),
                    "type": attr_map.get("type", "text"),
                }
            )
        elif tag_l == "script":
            src = attr_map.get("src", "")
            if src:
                self.script_srcs.append(src)
            else:
                self._in_script = True
                self._script_chunks = []

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "form":
            self._current_form = None
        elif tag_l == "script" and self._in_script:
            self._in_script = False
            self.inline_scripts.append("".join(self._script_chunks))

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._script_chunks.append(data)


def inspect_portal(url: str, verify_tls: bool = True, timeout: float = 4.0) -> int:
    """Fetch and print structural details about the portal login endpoint."""
    session = requests.Session()
    try:
        initial = session.get(url, allow_redirects=False, timeout=timeout, verify=verify_tls)
    except requests.RequestException as exc:
        print(f"[ERROR] Could not reach {url}: {exc}")
        return 1

    print(f"Initial GET {url} -> HTTP {initial.status_code}")
    if "Location" in initial.headers:
        print(f"Redirect Location: {initial.headers['Location']}")

    try:
        resp = session.get(url, allow_redirects=True, timeout=timeout, verify=verify_tls)
    except requests.RequestException as exc:
        print(f"[ERROR] Redirect follow failed for {url}: {exc}")
        return 1

    print(f"Final URL: {resp.url} (HTTP {resp.status_code})")
    parser = FormInspector()
    parser.feed(resp.text)

    print(f"\nForms found: {len(parser.forms)}")
    for idx, form in enumerate(parser.forms, start=1):
        print(f"  Form #{idx}: method={form['method']} action={form['action']!r}")
        for inp in form["inputs"]:  # type: ignore[index]
            print(f"    - input name={inp['name']!r} id={inp['id']!r} type={inp['type']!r}")

    endpoint_hints: set[str] = set()
    pattern = re.compile(
        r"""["']([^"'\s]*(?:login\.xml|logout\.xml|live|httpclient)[^"'\s]*)["']""",
        re.IGNORECASE,
    )
    for match in pattern.findall(resp.text):
        endpoint_hints.add(match)

    for src in parser.script_srcs:
        script_url = urljoin(resp.url, src)
        print(f"External script: {script_url}")
        try:
            js_resp = session.get(script_url, timeout=timeout, verify=verify_tls)
            for match in pattern.findall(js_resp.text):
                endpoint_hints.add(match)
        except requests.RequestException as exc:
            print(f"  [WARN] Failed to fetch {script_url}: {exc}")

    print("\nDetected Sophos/Cyberoam endpoint hints:")
    if endpoint_hints:
        for hint in sorted(endpoint_hints):
            print(f"  * {hint}")
    else:
        print("  (none detected in HTML/JS; check manually if portal uses a custom template)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe captive portal endpoints safely.")
    parser.add_argument(
        "--url",
        default="http://192.168.176.1:8090/httpclient.html",
        help="Captive portal URL to inspect",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Skip TLS certificate verification if portal redirects to self-signed HTTPS",
    )
    args = parser.parse_args()
    return inspect_portal(args.url, verify_tls=not args.insecure)


if __name__ == "__main__":
    raise SystemExit(main())
