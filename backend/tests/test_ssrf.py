"""SSRF protection: URL normalisation, host/IP blocking, and per-hop redirect validation."""

from __future__ import annotations

import httpx
import pytest

from app.crawler import safe_http
from app.crawler.safe_http import SafeHttpClient, UnsafeURLError, check_hostname_syntax, ip_is_public, normalize_url


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.com/", "gopher://example.com/", "javascript:alert(1)",
    "http://user:pass@example.com/", "http://example.com:22/", "http://example.com:6379/", "",
])
def test_rejects_bad_scheme_port_credentials(url):
    with pytest.raises(UnsafeURLError):
        normalize_url(url)


@pytest.mark.parametrize("host", [
    "localhost", "LOCALHOST.", "foo.localhost", "printer.local", "metadata.google.internal", "169.254.169.254",
    "127.0.0.1", "10.0.0.5", "172.16.3.4", "192.168.1.1", "100.64.0.1", "0.0.0.0", "::1", "[::1]",
    "::ffff:127.0.0.1", "fd00::1", "fe80::1", "2130706433", "0x7f000001", "intranet", "host.docker.internal",
])
def test_blocks_private_and_special_hosts(host):
    with pytest.raises(UnsafeURLError):
        check_hostname_syntax(host)


def test_public_ip_classification():
    assert ip_is_public("93.184.216.34")
    assert ip_is_public("2606:4700:4700::1111")
    for ip in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "::1", "::ffff:10.0.0.1", "198.18.0.1"):
        assert not ip_is_public(ip), ip


def test_normalises_and_defaults_https():
    assert normalize_url("Example.COM") == "https://example.com/"
    assert normalize_url("http://example.com/a?b=1#frag") == "http://example.com/a?b=1"


async def test_dns_resolving_to_loopback_is_rejected(monkeypatch):
    async def fake_getaddrinfo(host, port, **kw):
        return [(2, 1, 6, "", ("127.0.0.1", port))]

    import asyncio
    loop = asyncio.get_running_loop()
    monkeypatch.setattr(loop, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UnsafeURLError, match="non-public"):
        await safe_http.validate_url("https://rebind.example.com/")


def _client_with(handler, monkeypatch) -> SafeHttpClient:
    """A SafeHttpClient whose DNS says public.example.com is public and whose network is a mock."""

    async def fake_resolve(host: str, port: int):
        check_hostname_syntax(host)
        if host == "public.example.com":
            return ["93.184.216.34"]
        if host == "evil-rebind.example.com":
            raise UnsafeURLError(f"{host} resolves to a non-public address")
        return ["93.184.216.35"]

    monkeypatch.setattr(safe_http, "resolve_public", fake_resolve)
    cl = SafeHttpClient()
    cl._client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    return cl


@pytest.mark.parametrize("target", [
    "http://127.0.0.1/admin", "http://169.254.169.254/latest/meta-data/", "http://localhost:8080/",
    "http://evil-rebind.example.com/", "file:///etc/passwd", "http://[::1]/",
])
async def test_redirect_to_private_target_is_blocked(monkeypatch, target):
    seen = []

    def handler(req: httpx.Request):
        seen.append(str(req.url))
        return httpx.Response(302, headers={"location": target})

    cl = _client_with(handler, monkeypatch)
    with pytest.raises(UnsafeURLError):
        await cl.fetch("https://public.example.com/")
    assert len(seen) == 1, "the private hop must never be requested"
    await cl.aclose()


async def test_requests_are_pinned_to_validated_ip(monkeypatch):
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.url.host, req.headers["host"]))
        return httpx.Response(200, text="ok")

    cl = _client_with(handler, monkeypatch)
    r = await cl.fetch("https://public.example.com/page")
    assert r.status_code == 200
    assert seen == [("93.184.216.34", "public.example.com")]
    await cl.aclose()


async def test_redirect_loop_is_capped(monkeypatch):
    def handler(req: httpx.Request):
        return httpx.Response(301, headers={"location": "https://public.example.com/again"})

    cl = _client_with(handler, monkeypatch)
    with pytest.raises(safe_http.FetchError, match="Too many redirects"):
        await cl.fetch("https://public.example.com/", max_redirects=3)
    await cl.aclose()


async def test_response_size_is_capped(monkeypatch):
    def handler(req: httpx.Request):
        return httpx.Response(200, content=b"x" * 50_000)

    cl = _client_with(handler, monkeypatch)
    cl.max_bytes = 10_000
    r = await cl.fetch("https://public.example.com/")
    assert r.truncated and len(r.content) <= 50_000
    await cl.aclose()
