"""Resolves citation URLs to their actual destination, while always preserving
the original URL and never silently discarding a citation that fails to
resolve.

Built for Google's "grounding-api-redirect" citation links
(vertexaisearch.cloud.google.com/grounding-api-redirect/...), which are
opaque redirects rather than direct source URLs — but works for any URL.
Anthropic and OpenAI already return direct URLs and don't need resolution;
see providers/*.py for how each provider's citations flow through this.

Safety properties, all deliberate:
  - Bounded redirects (MAX_REDIRECTS) — refuses chains longer than that.
  - Per-request timeout (TIMEOUT_SECONDS).
  - Scheme allowlist (http/https only) — refuses file://, ftp://, etc.
  - SSRF guard — refuses to connect to a loopback, private, link-local,
    reserved, or multicast address, at every redirect hop.
  - DNS-rebinding protection — this is the part that needs explaining,
    because the naive version of an SSRF guard (resolve the hostname,
    check the IP, then let the HTTP client re-resolve and connect) has a
    gap: a malicious or compromised DNS server can return a public IP for
    the validation lookup and a *different*, private IP moments later when
    the HTTP client makes its own, separate lookup to actually connect.
    That gap is closed here by resolving the hostname exactly ONCE per
    hop, validating that single IP, and then connecting directly to that
    validated IP (via a pinned http.client.HTTPConnection/HTTPSConnection
    subclass) — never re-resolving. For HTTPS, the TLS handshake still
    validates the certificate against the real hostname (server_hostname=),
    so certificate checking is unaffected by connecting to a raw IP.
    Redirects are followed manually (not via urllib's built-in redirect
    handler) specifically so this resolve-validate-pin sequence repeats at
    every hop, not just the first request.
  - In-process cache, keyed by the original URL, so the same citation across
    repetitions/responses in one run is only resolved once. The cache does
    NOT persist across separate CLI invocations — documented as a known
    limitation, not a bug: a persistent (disk-backed) cache was judged
    unnecessary complexity for a 36-response pilot.
"""

import http.client
import ipaddress
import socket
import ssl
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

MAX_REDIRECTS = 5
TIMEOUT_SECONDS = 5
ALLOWED_SCHEMES = {"http", "https"}
USER_AGENT = "donor-trust-graph-citation-resolver/1.0"

_cache = {}


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _resolve_and_validate_ip(hostname):
    """Resolve a hostname to exactly one IP, reject it (and any sibling
    record) if any resolved address is non-public, and return the chosen IP
    as a string for pinning. This is the ONLY DNS lookup performed for this
    hop — the caller must connect to the returned IP directly, never
    re-resolve, or the DNS-rebinding protection is void.
    """
    if not hostname:
        raise ValueError("URL has no hostname")
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve hostname {hostname!r}: {exc}") from exc

    addresses = [info[4][0] for info in infos]
    for addr in addresses:
        ip = ipaddress.ip_address(addr.split("%")[0])  # strip IPv6 zone id if present
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(
                f"Refusing to resolve {hostname!r}: resolves to a non-public address ({ip}) — "
                "possible DNS rebinding or internal-network targeting"
            )
    return addresses[0]


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """Connects to a pre-validated IP instead of re-resolving the host."""

    pinned_ip = None

    def connect(self):
        self.sock = socket.create_connection(
            (self.pinned_ip, self.port), self.timeout, self.source_address
        )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connects to a pre-validated IP, but still validates the TLS
    certificate against the real hostname via server_hostname=."""

    pinned_ip = None

    def connect(self):
        sock = socket.create_connection(
            (self.pinned_ip, self.port), self.timeout, self.source_address
        )
        if getattr(self, "_tunnel_host", None):
            self.sock = sock
            self._tunnel()
        context = self._context if self._context is not None else ssl.create_default_context()
        self.sock = context.wrap_socket(sock, server_hostname=self.host)


def _build_pinned_opener(pinned_ip, scheme):
    """A urllib opener whose single connection (for this hop only) is
    pinned to `pinned_ip`. No redirect handler is installed — redirects are
    followed manually by resolve_citation_url() so each hop gets its own
    fresh resolve-validate-pin cycle.

    Deliberately NOT built via urllib.request.build_opener(): that function
    always re-adds its own default handlers — including HTTPRedirectHandler
    — unless a (sub)class of each default is already among the handlers
    passed in. With build_opener(), the default redirect handler would
    silently auto-follow a 3xx response using THIS opener's pinned_ip
    (fixed for the first hop) while connecting with the new hop's hostname
    as the TLS server_hostname — guaranteeing a certificate mismatch and
    defeating the whole point of re-pinning per hop. Building the
    OpenerDirector directly, with only the handlers listed below, ensures a
    3xx response is never auto-followed and always surfaces as an
    HTTPError that resolve_citation_url() can read the Location header
    from and handle itself."""

    if scheme == "https":
        class _Handler(urllib.request.HTTPSHandler):
            def https_open(self_inner, req):
                def build(host, **kwargs):
                    conn = _PinnedHTTPSConnection(host, **kwargs)
                    conn.pinned_ip = pinned_ip
                    return conn

                return self_inner.do_open(build, req, context=self_inner._context)
    else:
        class _Handler(urllib.request.HTTPHandler):
            def http_open(self_inner, req):
                def build(host, **kwargs):
                    conn = _PinnedHTTPConnection(host, **kwargs)
                    conn.pinned_ip = pinned_ip
                    return conn

                return self_inner.do_open(build, req)

    opener = urllib.request.OpenerDirector()
    opener.add_handler(_Handler())
    opener.add_handler(urllib.request.HTTPErrorProcessor())
    opener.add_handler(urllib.request.HTTPDefaultErrorHandler())
    return opener


def resolve_citation_url(url, use_cache=True):
    """Resolve one citation URL to its final destination.

    Always returns a dict — never raises. A failed resolution is returned
    with status="failed" and a populated "error" field; it is never dropped.
    """
    if use_cache and url in _cache:
        return dict(_cache[url])

    result = {
        "original_url": url,
        "resolved_url": None,
        "status": "unresolved",
        "error": None,
        "resolved_at_utc": None,
    }

    current_url = url
    try:
        for hop in range(MAX_REDIRECTS + 1):
            parsed = urlparse(current_url)
            if parsed.scheme not in ALLOWED_SCHEMES:
                raise ValueError(f"Unsupported scheme: {parsed.scheme or '(none)'}")

            pinned_ip = _resolve_and_validate_ip(parsed.hostname)
            opener = _build_pinned_opener(pinned_ip, parsed.scheme)
            req = urllib.request.Request(current_url, method="HEAD", headers={"User-Agent": USER_AGENT})

            try:
                with opener.open(req, timeout=TIMEOUT_SECONDS):
                    result["resolved_url"] = current_url
                    result["status"] = "resolved"
                    break
            except urllib.error.HTTPError as http_err:
                if 300 <= http_err.code < 400:
                    location = http_err.headers.get("Location")
                    if not location:
                        raise ValueError(f"Redirect ({http_err.code}) with no Location header") from http_err
                    current_url = urljoin(current_url, location)
                    if hop + 1 >= MAX_REDIRECTS:
                        raise ValueError(f"Exceeded {MAX_REDIRECTS} redirects") from http_err
                    continue
                raise  # a real HTTP error (404, 500, ...) — not a redirect
        else:
            raise ValueError(f"Exceeded {MAX_REDIRECTS} redirects")
    except Exception as exc:  # noqa: BLE001 - a single bad citation must never crash the pipeline
        result["status"] = "failed"
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["resolved_url"] = None

    result["resolved_at_utc"] = _now_iso()
    if use_cache:
        _cache[url] = dict(result)
    return result


def resolve_citation_urls(urls, use_cache=True):
    """Resolve a list of citation URLs; order is preserved."""
    return [resolve_citation_url(u, use_cache=use_cache) for u in urls]


def direct_citation(url):
    """Wrap a URL that's already a direct source link (no redirect to
    resolve) in the same schema shape as a resolved one, so downstream code
    (review.py, the data schema) doesn't need to special-case providers that
    return direct URLs (Anthropic, OpenAI) vs. ones that return redirects
    (Google)."""
    return {
        "original_url": url,
        "resolved_url": url,
        "status": "direct",
        "error": None,
        "resolved_at_utc": None,
    }


def clear_cache():
    """Mainly for tests — resets the in-process resolution cache."""
    _cache.clear()
