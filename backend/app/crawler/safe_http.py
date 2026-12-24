"""SSRF-hardened HTTP fetching.

Every request:
  * only http/https on default-ish ports
  * resolves DNS itself and rejects any private / loopback / link-local / reserved / metadata address
  * connects to the *validated IP* (pinned) with the original Host header and SNI, defeating DNS rebinding
  * never follows redirects automatically; each hop is re-validated
  * caps response size and applies connect/read timeouts
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from app.core.config import settings

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {None, 80, 443, 8080, 8443}
BLOCKED_HOSTNAMES = {
    "localhost", "localhost.localdomain", "metadata.google.internal", "metadata", "instance-data",
    "169.254.169.254", "host.docker.internal", "gateway.docker.internal",
}
BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".intranet", ".lan", ".home.arpa", ".corp")
# RFC 6052 well-known NAT64 prefix. DNS64 resolvers (IPv6-only and many mobile networks) answer with
# 64:ff9b::<IPv4> for ordinary sites; the address reaches exactly the IPv4 host in its last 32 bits.
NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")


class UnsafeURLError(ValueError):
    """Raised when a URL targets a disallowed scheme, port, hostname or network."""


class FetchError(Exception):
    pass


def ip_is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        elif addr in NAT64_WELL_KNOWN:
            # Judge a NAT64 address by the IPv4 host it reaches: public sites behind DNS64 pass, while
            # 64:ff9b::127.0.0.1-style wrappers of private targets are refused like the bare IPv4 would be.
            # (The local-use prefix 64:ff9b:1::/48 is not translated and stays blocked as reserved.)
            addr = ipaddress.IPv4Address(int(addr) & 0xFFFF_FFFF)
    if (
        addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast
        or addr.is_reserved or addr.is_unspecified
    ):
        return False
    if isinstance(addr, ipaddress.IPv4Address):
        # carrier-grade NAT, benchmarking, 6to4 relay
        for net in ("100.64.0.0/10", "198.18.0.0/15", "192.88.99.0/24", "0.0.0.0/8"):
            if addr in ipaddress.ip_network(net):
                return False
    elif addr in ipaddress.ip_network("fc00::/7"):
        return False
    return addr.is_global


def normalize_url(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        raise UnsafeURLError("URL is empty")
    if "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise UnsafeURLError(f"Scheme '{scheme}' is not allowed")
    if parts.username or parts.password:
        raise UnsafeURLError("Credentials in URLs are not allowed")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise UnsafeURLError("URL has no host")
    try:
        port = parts.port
    except ValueError as e:
        raise UnsafeURLError("Invalid port") from e
    if port not in ALLOWED_PORTS:
        raise UnsafeURLError(f"Port {port} is not allowed")
    try:
        host_idna = host.encode("idna").decode()
    except UnicodeError as e:
        raise UnsafeURLError("Invalid hostname") from e
    if ":" in host_idna:  # IPv6 literal: keep it bracketed so the URL stays parseable
        host_idna = f"[{host_idna}]"
    netloc = host_idna if port is None else f"{host_idna}:{port}"
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def check_hostname_syntax(host: str) -> None:
    h = host.lower().rstrip(".")
    if h in BLOCKED_HOSTNAMES or h.endswith(BLOCKED_SUFFIXES):
        raise UnsafeURLError(f"Host '{host}' is not allowed")
    try:
        ipaddress.ip_address(h.strip("[]"))
        is_ip = True
    except ValueError:
        is_ip = False
    if is_ip:
        if not settings.allow_private_targets_for_tests and not ip_is_public(h.strip("[]")):
            raise UnsafeURLError("Target IP address is not publicly routable")
    elif "." not in h:
        raise UnsafeURLError("Single-label hostnames are not allowed")
    # Decimal / hex / octal integer hosts ("2130706433", "0x7f000001") are a classic bypass
    if h.replace(".", "").isdigit() and not is_ip:
        raise UnsafeURLError("Numeric hostnames are not allowed")
    if h.startswith("0x"):
        raise UnsafeURLError("Hex hostnames are not allowed")


async def resolve_public(host: str, port: int) -> list[str]:
    """Resolve and return only addresses; raise if ANY resolved address is non-public."""
    check_hostname_syntax(host)
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(loop.getaddrinfo(host, port, type=socket.SOCK_STREAM), timeout=6)
    except (socket.gaierror, asyncio.TimeoutError) as e:
        raise UnsafeURLError(f"DNS resolution failed for {host}") from e
    ips = sorted({info[4][0] for info in infos})
    if not ips:
        raise UnsafeURLError(f"No addresses for {host}")
    if not settings.allow_private_targets_for_tests:
        bad = [ip for ip in ips if not ip_is_public(ip)]
        if bad:
            raise UnsafeURLError(f"{host} resolves to a non-public address")
    return ips


async def validate_url(raw: str) -> str:
    url = normalize_url(raw)
    parts = urlsplit(url)
    await resolve_public(parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80))
    return url


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    headers: dict[str, str]
    content: bytes
    elapsed_ms: int
    redirect_chain: list[dict] = field(default_factory=list)
    truncated: bool = False

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "")

    @property
    def text(self) -> str:
        ct = self.content_type
        enc = "utf-8"
        if "charset=" in ct:
            enc = ct.split("charset=")[-1].split(";")[0].strip() or "utf-8"
        try:
            return self.content.decode(enc, errors="replace")
        except LookupError:
            return self.content.decode("utf-8", errors="replace")


class SafeHttpClient:
    """A shared, pinned-IP, redirect-validating client."""

    def __init__(self, max_bytes: int | None = None, user_agent: str | None = None):
        self.max_bytes = max_bytes or settings.crawl_max_bytes
        self.user_agent = user_agent or settings.crawl_user_agent
        self._client = httpx.AsyncClient(
            follow_redirects=False,
            timeout=httpx.Timeout(settings.crawl_read_timeout, connect=settings.crawl_connect_timeout),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            http2=False,
            trust_env=False,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> SafeHttpClient:
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def _single(self, method: str, url: str, headers: dict | None) -> tuple[httpx.Response, bytes, bool, int]:
        parts = urlsplit(url)
        host = parts.hostname or ""
        port = parts.port or (443 if parts.scheme == "https" else 80)
        ips = await resolve_public(host, port)
        ip = ips[0]
        ip_host = f"[{ip}]" if ":" in ip else ip
        netloc = ip_host if parts.port is None else f"{ip_host}:{parts.port}"
        pinned = urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, ""))
        req_headers = {
            "Host": parts.netloc,
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en;q=0.9",
            **(headers or {}),
        }
        extensions = {"sni_hostname": host} if parts.scheme == "https" else {}
        started = time.perf_counter()
        req = self._client.build_request(method, pinned, headers=req_headers, extensions=extensions)
        resp = await self._client.send(req, stream=True)
        chunks: list[bytes] = []
        size = 0
        truncated = False
        try:
            if method != "HEAD":
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > self.max_bytes:
                        truncated = True
                        break
                    chunks.append(chunk)
        finally:
            await resp.aclose()
        elapsed = int((time.perf_counter() - started) * 1000)
        return resp, b"".join(chunks), truncated, elapsed

    async def fetch(self, raw_url: str, method: str = "GET", headers: dict | None = None,
                    max_redirects: int | None = None) -> FetchResult:
        url = normalize_url(raw_url)
        chain: list[dict] = []
        hops = settings.crawl_max_redirects if max_redirects is None else max_redirects
        total_ms = 0
        for _ in range(hops + 1):
            try:
                resp, body, truncated, elapsed = await self._single(method, url, headers)
            except UnsafeURLError:
                raise
            except httpx.HTTPError as e:
                raise FetchError(f"{type(e).__name__}: {e}") from e
            total_ms += elapsed
            if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                nxt = urljoin(url, resp.headers["location"])
                chain.append({"url": url, "status": resp.status_code, "location": nxt})
                url = normalize_url(nxt)  # re-validated (DNS + IP) on next loop iteration
                if method == "POST" and resp.status_code == 303:
                    method = "GET"
                continue
            return FetchResult(
                url=raw_url, final_url=url, status_code=resp.status_code,
                headers={k.lower(): v for k, v in resp.headers.items()}, content=body,
                elapsed_ms=total_ms, redirect_chain=chain, truncated=truncated,
            )
        raise FetchError(f"Too many redirects (>{hops})")
