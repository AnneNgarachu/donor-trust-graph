"""Tests for the citation URL resolver — no real network access. Every HTTP
call is mocked; DNS resolution is mocked via socket.getaddrinfo.
"""

import email.message
import socket

import donor_trust_graph.citations as citations


class _FakeHTTPResponse:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _http_error(code, location=None):
    headers = email.message.Message()
    if location is not None:
        headers["Location"] = location
    return citations.urllib.error.HTTPError("https://example.com/", code, "test", headers, None)


class _FakeOpener:
    """Returns a scripted sequence of outcomes, one per call to .open().
    Each outcome is either an Exception instance (raised) or the string
    "success" (a 2xx response is simulated)."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def open(self, req, timeout=None):
        self.calls.append({"url": req.full_url, "method": req.get_method(), "timeout": timeout})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return _FakeHTTPResponse()


def setup_function(_):
    citations.clear_cache()


def _patch_dns(monkeypatch, ip="93.184.216.34"):
    monkeypatch.setattr(citations.socket, "getaddrinfo", lambda host, port: [(socket.AF_INET, None, None, "", (ip, 0))])


def _patch_opener(monkeypatch, opener):
    monkeypatch.setattr(citations, "_build_pinned_opener", lambda pinned_ip, scheme: opener)


# ---------------------------------------------------------------------------
# Core resolution behaviour
# ---------------------------------------------------------------------------


def test_resolve_citation_url_success(monkeypatch):
    _patch_dns(monkeypatch)
    opener = _FakeOpener(["success"])
    _patch_opener(monkeypatch, opener)

    result = citations.resolve_citation_url(
        "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc123"
    )

    assert result["status"] == "resolved"
    assert result["resolved_url"] == "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc123"
    assert result["error"] is None
    assert result["resolved_at_utc"] is not None
    assert opener.calls[0]["method"] == "HEAD"
    assert opener.calls[0]["timeout"] == citations.TIMEOUT_SECONDS


def test_resolve_citation_url_follows_a_redirect_chain(monkeypatch):
    _patch_dns(monkeypatch)
    opener = _FakeOpener([_http_error(302, "https://example.com/final"), "success"])
    _patch_opener(monkeypatch, opener)

    result = citations.resolve_citation_url("https://redirect.example.com/go")

    assert result["status"] == "resolved"
    assert result["resolved_url"] == "https://example.com/final"
    assert len(opener.calls) == 2


def test_resolve_citation_url_redirect_missing_location_is_a_failure(monkeypatch):
    _patch_dns(monkeypatch)
    _patch_opener(monkeypatch, _FakeOpener([_http_error(302, location=None)]))

    result = citations.resolve_citation_url("https://example.com/broken-redirect")
    assert result["status"] == "failed"
    assert "Location" in result["error"]


def test_resolve_citation_url_too_many_redirects_is_a_failure(monkeypatch):
    _patch_dns(monkeypatch)
    outcomes = [_http_error(302, f"https://example.com/hop{i}") for i in range(10)]
    _patch_opener(monkeypatch, _FakeOpener(outcomes))

    result = citations.resolve_citation_url("https://example.com/start")
    assert result["status"] == "failed"
    assert "redirect" in result["error"].lower()


def test_resolve_citation_url_real_http_error_is_a_failure_not_a_redirect(monkeypatch):
    _patch_dns(monkeypatch)
    _patch_opener(monkeypatch, _FakeOpener([_http_error(404)]))

    result = citations.resolve_citation_url("https://example.com/missing")
    assert result["status"] == "failed"
    assert "404" in result["error"]


def test_resolve_citation_url_network_error_is_not_raised_and_not_dropped(monkeypatch):
    _patch_dns(monkeypatch)
    _patch_opener(monkeypatch, _FakeOpener([citations.urllib.error.URLError("timed out")]))

    result = citations.resolve_citation_url("https://example.com/some-redirect")

    assert result["status"] == "failed"
    assert "timed out" in result["error"]
    assert result["original_url"] == "https://example.com/some-redirect"
    assert result["resolved_url"] is None


def test_resolve_citation_url_rejects_disallowed_scheme(monkeypatch):
    result = citations.resolve_citation_url("ftp://example.com/file")
    assert result["status"] == "failed"
    assert "scheme" in result["error"].lower()


def test_resolve_citation_url_caches_within_a_process(monkeypatch):
    _patch_dns(monkeypatch)
    opener = _FakeOpener(["success"])
    _patch_opener(monkeypatch, opener)

    first = citations.resolve_citation_url("https://example.com/redirect")
    second = citations.resolve_citation_url("https://example.com/redirect")

    assert first == second
    assert len(opener.calls) == 1  # second call was served from cache, no new HTTP call


def test_resolve_citation_url_bypasses_cache_when_disabled(monkeypatch):
    _patch_dns(monkeypatch)

    def fresh_opener(pinned_ip, scheme):
        return _FakeOpener(["success"])

    monkeypatch.setattr(citations, "_build_pinned_opener", fresh_opener)

    r1 = citations.resolve_citation_url("https://example.com/redirect", use_cache=False)
    r2 = citations.resolve_citation_url("https://example.com/redirect", use_cache=False)
    assert r1["status"] == "resolved" and r2["status"] == "resolved"


def test_resolve_citation_urls_preserves_order_and_never_drops_a_failure(monkeypatch):
    def fake_build_opener(pinned_ip, scheme):
        return None  # unused; open() below branches by URL instead

    calls = {"count": 0}

    def fake_build(pinned_ip, scheme):
        class _Opener:
            def open(self_inner, req, timeout=None):
                calls["count"] += 1
                if "bad" in req.full_url:
                    raise citations.urllib.error.URLError("dns failure")
                return _FakeHTTPResponse()

        return _Opener()

    monkeypatch.setattr(citations.socket, "getaddrinfo", lambda host, port: [(socket.AF_INET, None, None, "", ("93.184.216.34", 0))])
    monkeypatch.setattr(citations, "_build_pinned_opener", fake_build)

    results = citations.resolve_citation_urls(
        ["https://example.com/1", "https://example.com/bad", "https://example.com/3"]
    )

    assert len(results) == 3  # nothing dropped
    assert results[0]["status"] == "resolved"
    assert results[1]["status"] == "failed"
    assert results[2]["status"] == "resolved"
    assert [r["original_url"] for r in results] == [
        "https://example.com/1",
        "https://example.com/bad",
        "https://example.com/3",
    ]


def test_direct_citation_wraps_a_url_without_any_network_call(monkeypatch):
    monkeypatch.setattr(
        citations, "_build_pinned_opener", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not touch the network"))
    )
    result = citations.direct_citation("https://givewell.org/charities/give-directly")
    assert result == {
        "original_url": "https://givewell.org/charities/give-directly",
        "resolved_url": "https://givewell.org/charities/give-directly",
        "status": "direct",
        "error": None,
        "resolved_at_utc": None,
    }


def test_build_pinned_opener_excludes_the_default_redirect_handler():
    """Regression test for a real bug: urllib.request.build_opener() always
    re-adds its own default HTTPRedirectHandler unless a (sub)class of it is
    already supplied — which would silently auto-follow a 3xx response
    using the FIRST hop's pinned IP while connecting with the new hop's
    hostname as the TLS server_hostname, guaranteeing a certificate
    mismatch. _build_pinned_opener() must build its OpenerDirector directly
    rather than through build_opener(), so no redirect handler is present
    and every 3xx surfaces as an HTTPError for resolve_citation_url() to
    handle itself."""
    opener = citations._build_pinned_opener("93.184.216.34", "https")
    handler_types = [type(h) for h in opener.handlers]
    assert not any(issubclass(t, citations.urllib.request.HTTPRedirectHandler) for t in handler_types)


# ---------------------------------------------------------------------------
# SSRF / DNS-rebinding protection — the security-review focus
# ---------------------------------------------------------------------------


def test_resolve_and_validate_ip_rejects_loopback_directly():
    import pytest

    with pytest.raises(ValueError, match="non-public"):
        citations._resolve_and_validate_ip("localhost")


def test_rejects_loopback_host(monkeypatch):
    result = citations.resolve_citation_url("http://127.0.0.1/admin")
    assert result["status"] == "failed"
    assert "non-public" in result["error"]


def test_rejects_private_network_host(monkeypatch):
    monkeypatch.setattr(citations.socket, "getaddrinfo", lambda host, port: [(socket.AF_INET, None, None, "", ("10.0.0.5", 0))])
    result = citations.resolve_citation_url("http://internal.example/secret")
    assert result["status"] == "failed"
    assert "non-public" in result["error"]


def test_rejects_host_if_any_resolved_address_is_private(monkeypatch):
    """Defense in depth: if a hostname resolves to MULTIPLE addresses and
    even one of them is private, refuse the whole hostname — not just
    whichever address happened to be picked first."""
    monkeypatch.setattr(
        citations.socket,
        "getaddrinfo",
        lambda host, port: [
            (socket.AF_INET, None, None, "", ("93.184.216.34", 0)),  # public
            (socket.AF_INET, None, None, "", ("10.0.0.1", 0)),  # private — should trigger rejection
        ],
    )
    result = citations.resolve_citation_url("http://multi-homed.example/x")
    assert result["status"] == "failed"
    assert "non-public" in result["error"]


def test_redirect_to_a_new_host_triggers_a_fresh_dns_check(monkeypatch):
    """The DNS-rebinding fix only works if EVERY hop re-resolves and
    re-validates — not just the first request. A redirect to a host that
    resolves privately must fail, even if the first hop was a clean, public
    address."""
    hosts_seen = []

    def fake_getaddrinfo(host, port):
        hosts_seen.append(host)
        if host == "evil-internal.example":
            return [(socket.AF_INET, None, None, "", ("127.0.0.1", 0))]
        return [(socket.AF_INET, None, None, "", ("93.184.216.34", 0))]

    monkeypatch.setattr(citations.socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(
        citations,
        "_build_pinned_opener",
        lambda pinned_ip, scheme: _FakeOpener([_http_error(302, "http://evil-internal.example/steal")]),
    )

    result = citations.resolve_citation_url("http://public-looking.example/start")

    assert result["status"] == "failed"
    assert "non-public" in result["error"]
    assert "evil-internal.example" in hosts_seen  # proves the second hop WAS re-checked


def test_connection_pins_to_the_validated_ip_and_never_re_resolves(monkeypatch):
    """Directly exercises the core anti-rebinding mechanism: the pinned
    connection must call socket.create_connection with the exact IP that
    was validated — not the hostname, which would trigger a second,
    independent DNS lookup."""
    calls = []

    def fake_create_connection(address, timeout=None, source_address=None):
        calls.append(address)
        return object()  # stand-in socket; we don't actually send/receive

    monkeypatch.setattr(citations.socket, "create_connection", fake_create_connection)

    conn = citations._PinnedHTTPConnection("totally-irrelevant-hostname.example", timeout=5)
    conn.pinned_ip = "203.0.113.7"
    conn.connect()

    assert calls == [("203.0.113.7", conn.port)]


def test_https_connection_pins_ip_but_validates_cert_against_hostname(monkeypatch):
    """HTTPS must connect to the pinned IP (anti-rebinding) while still
    performing TLS hostname validation against the real domain (so a
    successful resolve doesn't also silently disable certificate checks)."""
    created_sockets = []

    def fake_create_connection(address, timeout=None, source_address=None):
        created_sockets.append(address)
        return object()

    wrap_calls = []

    class _FakeContext:
        def wrap_socket(self, sock, server_hostname=None):
            wrap_calls.append(server_hostname)
            return sock

    monkeypatch.setattr(citations.socket, "create_connection", fake_create_connection)

    conn = citations._PinnedHTTPSConnection("real-hostname.example", timeout=5, context=_FakeContext())
    conn.pinned_ip = "203.0.113.8"
    conn.connect()

    assert created_sockets == [("203.0.113.8", conn.port)]
    assert wrap_calls == ["real-hostname.example"]  # cert checked against the hostname, not the IP
