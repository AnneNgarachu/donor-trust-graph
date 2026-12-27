"""Provider tests using mocked SDK responses — no network access, no real
credentials. Each test builds a small fake object with the same attributes
the real SDK's response object exposes, so the provider's parsing logic is
exercised without ever calling OpenAI, Anthropic, or Google.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import donor_trust_graph.providers.google_provider as google_provider_module
from donor_trust_graph.providers.anthropic_provider import MAX_SEARCH_USES, AnthropicProvider
from donor_trust_graph.providers.google_provider import GoogleProvider
from donor_trust_graph.providers.openai_provider import MAX_TOOL_CALLS, OpenAIProvider


# ---------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------


def test_openai_dry_run_never_builds_client(monkeypatch):
    provider = OpenAIProvider(model="gpt-6.2-sol", dry_run=True)
    monkeypatch.setattr(provider, "_client", lambda: (_ for _ in ()).throw(AssertionError("should not be called")))
    result = provider.query("test question")
    assert result["web_search_invoked"] is False
    assert result["input_tokens"] == 0
    assert "[DRY RUN]" in result["raw_response_text"]


def test_openai_requests_a_bounded_number_of_tool_calls(monkeypatch):
    """The request sent to the API must cap search usage via max_tool_calls —
    this is the only lever OpenAI's SDK exposes (no search-specific count)."""
    provider = OpenAIProvider(model="gpt-6.2-sol", dry_run=False)
    fake_client = MagicMock()
    fake_client.responses.create.return_value = SimpleNamespace(
        model="gpt-6.2-sol", output_text="ok", output=[], usage=SimpleNamespace(input_tokens=1, output_tokens=1)
    )
    monkeypatch.setattr(provider, "_client", lambda: fake_client)

    provider.query("test question")

    _, kwargs = fake_client.responses.create.call_args
    assert kwargs["max_tool_calls"] == MAX_TOOL_CALLS == 5
    assert kwargs["tools"] == [{"type": "web_search"}]


def test_openai_parses_mocked_response_with_search():
    provider = OpenAIProvider(model="gpt-6.2-sol", dry_run=False)

    fake_action = SimpleNamespace(query="GiveDirectly effectiveness", sources=["https://example.org/evidence"])
    fake_search_call = SimpleNamespace(type="web_search_call", action=fake_action)
    fake_response = SimpleNamespace(
        model="gpt-6.2-sol-2026-11-01",
        output_text="GiveDirectly is an effective charity according to several evaluators.",
        output=[fake_search_call],
        usage=SimpleNamespace(input_tokens=420, output_tokens=180),
    )

    result = provider._parse_response(fake_response)

    assert result["model_returned"] == "gpt-6.2-sol-2026-11-01"
    assert result["web_search_invoked"] is True
    assert result["num_search_calls"] == 1
    assert result["search_queries_issued"] == ["GiveDirectly effectiveness"]
    assert result["search_result_sources"] == [
        {
            "original_url": "https://example.org/evidence",
            "resolved_url": "https://example.org/evidence",
            "status": "direct",
            "error": None,
            "resolved_at_utc": None,
        }
    ]
    assert result["input_tokens"] == 420
    assert result["output_tokens"] == 180


def test_openai_parses_mocked_response_without_search():
    provider = OpenAIProvider(model="gpt-6.2-sol", dry_run=False)
    fake_response = SimpleNamespace(
        model="gpt-6.2-sol",
        output_text="A plain answer with no tool use.",
        output=[],
        usage=SimpleNamespace(input_tokens=50, output_tokens=30),
    )
    result = provider._parse_response(fake_response)
    assert result["web_search_invoked"] is False
    assert result["num_search_calls"] == 0
    assert result["search_queries_issued"] == []


# ---------------------------------------------------------------------------
# Anthropic
# ---------------------------------------------------------------------------


def test_anthropic_dry_run_never_builds_client(monkeypatch):
    provider = AnthropicProvider(model="claude-sonnet-5", dry_run=True)
    monkeypatch.setattr(provider, "_client", lambda: (_ for _ in ()).throw(AssertionError("should not be called")))
    result = provider.query("test question")
    assert result["web_search_invoked"] is False
    assert result["thinking_or_reasoning_setting"] is None


def test_anthropic_requests_a_hard_search_cap(monkeypatch):
    """Anthropic's web_search tool supports a true per-response search cap
    (max_uses) — this must be present in every request, unlike OpenAI/Google."""
    provider = AnthropicProvider(model="claude-sonnet-5", dry_run=False)
    fake_client = MagicMock()
    fake_client.messages.create.return_value = SimpleNamespace(
        model="claude-sonnet-5", content=[], usage=SimpleNamespace(input_tokens=1, output_tokens=1)
    )
    monkeypatch.setattr(provider, "_client", lambda: fake_client)

    provider.query("test question")

    _, kwargs = fake_client.messages.create.call_args
    assert kwargs["tools"] == [{
        "type": "web_search_20260209",
        "name": "web_search",
        "max_uses": MAX_SEARCH_USES,
        "allowed_callers": ["direct"],
    }]
    assert MAX_SEARCH_USES == 5


def test_anthropic_requests_direct_search_not_dynamic_filtering(monkeypatch):
    """2026-12-25 correction: allowed_callers: ["direct"] forces Claude to call
    web_search directly rather than through an auto-provisioned code-execution
    sandbox (the default "dynamic filtering" behaviour root-caused as the best
    explanation for Formal Batch 1's null citations — see
    experiments/analysis/pilot-01-anthropic-anomaly-investigation.md)."""
    provider = AnthropicProvider(model="claude-sonnet-5", dry_run=False)
    fake_client = MagicMock()
    fake_client.messages.create.return_value = SimpleNamespace(
        model="claude-sonnet-5", content=[], usage=SimpleNamespace(input_tokens=1, output_tokens=1)
    )
    monkeypatch.setattr(provider, "_client", lambda: fake_client)

    provider.query("test question")

    _, kwargs = fake_client.messages.create.call_args
    assert kwargs["tools"][0]["allowed_callers"] == ["direct"]


def test_anthropic_parses_mocked_response_with_search():
    provider = AnthropicProvider(model="claude-sonnet-5", dry_run=False)

    text_block = SimpleNamespace(type="text", text="GiveDirectly appears effective per independent evaluators.")
    search_use_block = SimpleNamespace(
        type="server_tool_use", name="web_search", input={"query": "GiveDirectly independent evidence"}
    )
    result_item = SimpleNamespace(url="https://givewell.org/charities/give-directly")
    result_block = SimpleNamespace(type="web_search_tool_result", content=[result_item])

    fake_response = SimpleNamespace(
        model="claude-sonnet-5",
        content=[search_use_block, result_block, text_block],
        usage=SimpleNamespace(input_tokens=600, output_tokens=240),
    )

    result = provider._parse_response(fake_response)

    assert result["web_search_invoked"] is True
    assert result["num_search_calls"] == 1
    assert result["search_queries_issued"] == ["GiveDirectly independent evidence"]
    assert result["search_result_sources"] == [
        {
            "original_url": "https://givewell.org/charities/give-directly",
            "resolved_url": "https://givewell.org/charities/give-directly",
            "status": "direct",
            "error": None,
            "resolved_at_utc": None,
        }
    ]
    assert "effective" in result["raw_response_text"]
    assert result["input_tokens"] == 600
    assert result["output_tokens"] == 240
    assert result["thinking_or_reasoning_setting"] == "disabled"


def test_anthropic_parses_mocked_response_without_search():
    provider = AnthropicProvider(model="claude-sonnet-5", dry_run=False)
    text_block = SimpleNamespace(type="text", text="A plain answer.")
    fake_response = SimpleNamespace(
        model="claude-sonnet-5",
        content=[text_block],
        usage=SimpleNamespace(input_tokens=40, output_tokens=20),
    )
    result = provider._parse_response(fake_response)
    assert result["web_search_invoked"] is False
    assert result["raw_response_text"] == "A plain answer."


# ---------------------------------------------------------------------------
# Google
# ---------------------------------------------------------------------------


def test_google_dry_run_never_builds_client(monkeypatch):
    provider = GoogleProvider(model="gemini-helium", dry_run=True)
    monkeypatch.setattr(provider, "_client", lambda: (_ for _ in ()).throw(AssertionError("should not be called")))
    result = provider.query("test question")
    assert result["web_search_invoked"] is False


def test_google_resolves_grounding_redirects_via_citations_module(monkeypatch):
    """Google citations must go through citations.resolve_citation_urls() —
    mocked here so the test never makes a real HTTP request."""
    provider = GoogleProvider(model="gemini-helium", dry_run=False)

    def fake_resolve(urls, use_cache=True):
        assert urls == ["https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc123"]
        return [
            {
                "original_url": urls[0],
                "resolved_url": "https://www.cochranelibrary.com/cdsr",
                "status": "resolved",
                "error": None,
                "resolved_at_utc": "2026-12-24T00:00:00+00:00",
            }
        ]

    monkeypatch.setattr(google_provider_module, "resolve_citation_urls", fake_resolve)

    web_chunk = SimpleNamespace(
        web=SimpleNamespace(uri="https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc123")
    )
    grounding = SimpleNamespace(
        web_search_queries=["unconditional cash transfer evidence"],
        grounding_chunks=[web_chunk],
    )
    candidate = SimpleNamespace(grounding_metadata=grounding)
    fake_response = SimpleNamespace(
        text="Independent evidence on cash transfers is mixed but generally positive.",
        candidates=[candidate],
        usage_metadata=SimpleNamespace(prompt_token_count=300, candidates_token_count=150),
    )

    result = provider._parse_response(fake_response)

    assert result["web_search_invoked"] is True
    assert result["num_search_calls"] == 1
    assert result["search_queries_issued"] == ["unconditional cash transfer evidence"]
    assert result["search_result_sources"] == [
        {
            "original_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc123",
            "resolved_url": "https://www.cochranelibrary.com/cdsr",
            "status": "resolved",
            "error": None,
            "resolved_at_utc": "2026-12-24T00:00:00+00:00",
        }
    ]
    assert result["input_tokens"] == 300
    assert result["output_tokens"] == 150


def test_google_preserves_a_failed_citation_resolution(monkeypatch):
    """A citation that fails to resolve must still appear in the output —
    never silently dropped."""
    provider = GoogleProvider(model="gemini-helium", dry_run=False)

    def fake_resolve(urls, use_cache=True):
        return [
            {
                "original_url": urls[0],
                "resolved_url": None,
                "status": "failed",
                "error": "URLError: timed out",
                "resolved_at_utc": "2026-12-24T00:00:00+00:00",
            }
        ]

    monkeypatch.setattr(google_provider_module, "resolve_citation_urls", fake_resolve)

    web_chunk = SimpleNamespace(web=SimpleNamespace(uri="https://vertexaisearch.cloud.google.com/grounding-api-redirect/dead"))
    grounding = SimpleNamespace(web_search_queries=["q"], grounding_chunks=[web_chunk])
    candidate = SimpleNamespace(grounding_metadata=grounding)
    fake_response = SimpleNamespace(
        text="answer",
        candidates=[candidate],
        usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5),
    )

    result = provider._parse_response(fake_response)

    assert len(result["search_result_sources"]) == 1
    assert result["search_result_sources"][0]["status"] == "failed"
    assert result["search_result_sources"][0]["error"] == "URLError: timed out"


def test_google_parses_mocked_response_without_grounding():
    provider = GoogleProvider(model="gemini-helium", dry_run=False)
    candidate = SimpleNamespace(grounding_metadata=None)
    fake_response = SimpleNamespace(
        text="A plain answer.",
        candidates=[candidate],
        usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5),
    )
    result = provider._parse_response(fake_response)
    assert result["web_search_invoked"] is False
    assert result["search_queries_issued"] == []
    assert result["search_result_sources"] == []


def test_google_has_no_search_count_cap_parameter():
    """Documents, via a live assertion rather than just a comment, that the
    installed SDK's GoogleSearch type has no max-searches-style field —
    the methodological asymmetry this project documents is checked, not
    just asserted in prose."""
    from google.genai import types

    fields = set(types.GoogleSearch.model_fields.keys())
    assert not any("max" in f or "limit" in f or "count" in f for f in fields), (
        f"GoogleSearch gained a field that looks like a search-count cap ({fields}) — "
        "if a real one now exists, apply it in google_provider.py and update "
        "docs/methodology.md's provider-configuration section."
    )
