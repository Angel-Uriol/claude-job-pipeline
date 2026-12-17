"""Bounded public HTTP GETs, including DNS-pinned connections and redirect checks."""
from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

import certifi

MAX_BYTES = 3_000_000


def workday_query(url: str, body: str | None) -> bool:
    """The public Workday listing search is POST, but cannot mutate an account."""
    p = urlsplit(url)
    if (p.scheme != "https" or not (p.hostname or "").endswith(".myworkdayjobs.com")
            or not re.fullmatch(r"/wday/cxs/[^/]+/[^/]+/jobs", p.path)
            or not body or len(body) > 10_000):
        return False
    try:
        data = json.loads(body)
        return (isinstance(data, dict) and set(data) <= {
            "appliedFacets", "limit", "offset", "searchText"}
            and isinstance(data.get("searchText", ""), str)
            and isinstance(data.get("appliedFacets", {}), dict)
            and isinstance(data.get("limit", 20), int) and 0 < data.get("limit", 20) <= 100
            and isinstance(data.get("offset", 0), int) and 0 <= data.get("offset", 0) <= 1000)
    except ValueError:
        return False


def fetch(url: str, *, redirects: int = 4,
          timeout: float = 15, method: str = "GET", body: str | None = None
          ) -> tuple[str, bytes, dict[str, str]]:
    deadline = time.monotonic() + timeout
    for _ in range(redirects + 1):
        if time.monotonic() >= deadline:
            raise ValueError("Page reading timed out.")
        p = urlsplit(url)
        if method != "GET" and not (method == "POST" and workday_query(url, body)):
            raise ValueError("This network operation is not a read-only search.")
        if p.scheme not in {"http", "https"} or not p.hostname or p.username or p.password:
            raise ValueError("Only public HTTP(S) pages can be read.")
        port = p.port or (443 if p.scheme == "https" else 80)
        if port not in {80, 443}:
            raise ValueError("Only standard web ports can be read.")
        addresses = socket.getaddrinfo(p.hostname, port, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError("Private and local network addresses cannot be read.")
        family, kind, proto, _, address = addresses[0]
        sock = socket.socket(family, kind, proto)
        sock.settimeout(min(10, max(0.1, deadline - time.monotonic())))
        connection = http.client.HTTPConnection(p.hostname, port, timeout=10)
        try:
            sock.connect(address)  # use the validated IP, without a second DNS lookup
            if p.scheme == "https":
                sock = ssl.create_default_context(cafile=certifi.where()).wrap_socket(
                    sock, server_hostname=p.hostname)
            connection.sock = sock
            path = p.path or "/"
            if p.query:
                path += "?" + p.query
            connection.request(method, path, body=body.encode() if body else None,
                               headers={"User-Agent": "JobPipeline/1.0",
                                        "Accept-Encoding": "identity",
                                        "Content-Type": "application/json"})
            response = connection.getresponse()
            headers = {k.lower(): v for k, v in response.getheaders()}
            if response.status in {301, 302, 303, 307, 308}:
                url = urljoin(url, headers.get("location", ""))
                continue
            if response.status != 200:
                raise ValueError(f"Page returned HTTP {response.status}.")
            chunks = []
            total = 0
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ValueError("Page reading timed out.")
                sock.settimeout(min(10, remaining))
                chunk = response.read1(64_000)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_BYTES:
                    raise ValueError("Page exceeds the reading limit.")
                chunks.append(chunk)
            content = b"".join(chunks)
            return url, content, headers
        finally:
            connection.close()
            sock.close()
    raise ValueError("Too many redirects.")


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self.hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data: str) -> None:
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


def read_page(url: str) -> tuple[str, str]:
    final, body, headers = fetch(url)
    mime = headers.get("content-type", "").lower()
    if not any(t in mime for t in ("text/html", "text/plain", "application/json")):
        raise ValueError("This page has no readable text.")
    text = body.decode("utf-8", errors="replace")
    if "html" in mime:
        parser = _Text()
        parser.feed(text)
        text = "\n".join(parser.parts)
    return final, text[:60_000]


def search_sources(response: dict[str, Any]) -> list[tuple[str, str]]:
    found: dict[str, str] = {}
    for item in response.get("output", []):
        if item.get("type") == "web_search_call":
            for source in (item.get("action") or {}).get("sources", []):
                if source.get("url"):
                    found[source["url"]] = source.get("title", "")
        for content in item.get("content", []):
            for citation in content.get("annotations", []):
                if citation.get("type") == "url_citation" and citation.get("url"):
                    found[citation["url"]] = citation.get("title", "")
    return list(found.items())[:60]
