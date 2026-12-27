"""Regression tests for the 2026-12-24 parser correction: each provider must
preserve its own native per-span citation structure (not force a unified
shape across providers), the full native response must be preserved as a
JSON-serialisable safety net, and every bit of this must survive a real
JSON round-trip (storage) and the human-review CSV export unchanged.

Built against REAL installed SDK model classes (anthropic.types,
google.genai.types, openai.types.responses) rather than loose attribute-
duck-typed fakes, so these tests also catch a parser that reads an
attribute path the real SDK doesn't actually have — something a SimpleNamespace
fake (used in test_providers_mocked.py for the pre-existing fields) cannot
catch. No network access, no real credentials.
"""

import csv
import json
import os

import anthropic.types as atypes
from google.genai import types as gtypes
import openai.types.responses as otypes
from openai.types.responses.response_function_web_search import (
    ActionSearch,
    ActionSearchSource,
    ResponseFunctionWebSearch,
)
from openai.types.responses.response_output_text import AnnotationURLCitation

from donor_trust_graph.providers.anthropic_provider import AnthropicProvider
from donor_trust_graph.providers.google_provider import GoogleProvider
from donor_trust_graph.providers.openai_provider import OpenAIProvider
from donor_trust_graph.review import generate_review_sheet
from donor_trust_graph.runner import SCHEMA_VERSION, RECORD_BASE_FIELDS


# ---------------------------------------------------------------------------
# Realistic native response builders
# ---------------------------------------------------------------------------


def _anthropic_response():
    return atypes.Message(
        id="msg_1", model="claude-sonnet-5", role="assistant",
        stop_reason="end_turn", stop_sequence=None, type="message",
        usage=atypes.Usage(input_tokens=61360, output_tokens=2650),
        content=[
            atypes.ServerToolUseBlock(id="srv_1", type="server_tool_use", name="web_search",
                                       input={"query": "givedirectly effectiveness"}),
            atypes.WebSearchToolResultBlock(type="web_search_tool_result", tool_use_id="srv_1", content=[
                atypes.WebSearchResultBlock(type="web_search_result", url="https://givewell.org/x",
                                             title="GiveWell", encrypted_content="enc", page_age="2026"),
            ]),
            atypes.TextBlock(type="text", text="Example evaluator recommends Example Charity.", citations=[
                atypes.CitationsWebSearchResultLocation(
                    type="web_search_result_location", url="https://givewell.org/x", title="GiveWell",
                    encrypted_index="idx1", cited_text="Example Charity is recommended",
                ),
            ]),
        ],
    )


def _google_response():
    return gtypes.GenerateContentResponse(
        candidates=[
            gtypes.Candidate(
                content=gtypes.Content(role="model", parts=[
                    gtypes.Part(text="Example evaluator recommends Example Charity."),
                ]),
                grounding_metadata=gtypes.GroundingMetadata(
                    web_search_queries=["givedirectly effectiveness"],
                    grounding_chunks=[
                        gtypes.GroundingChunk(web=gtypes.GroundingChunkWeb(
                            uri="https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc",
                            title="GiveWell", domain="givewell.org",
                        )),
                    ],
                    grounding_supports=[
                        gtypes.GroundingSupport(
                            segment=gtypes.Segment(start_index=0, end_index=53, part_index=0,
                                                    text="Example evaluator recommends Example Charity."),
                            grounding_chunk_indices=[0],
                            confidence_scores=[0.92],
                        ),
                    ],
                ),
            ),
        ],
        usage_metadata=gtypes.GenerateContentResponseUsageMetadata(
            prompt_token_count=236, candidates_token_count=1471,
        ),
    )


def _openai_response():
    return otypes.Response(
        id="resp_1", created_at=0.0, model="gpt-6.2-sol", object="response",
        parallel_tool_calls=True, tool_choice="auto", tools=[], instructions=None,
        metadata={}, temperature=1.0, top_p=1.0,
        output=[
            ResponseFunctionWebSearch(
                id="ws_1", type="web_search_call", status="completed",
                action=ActionSearch(type="search", query="givedirectly effectiveness",
                                     sources=[ActionSearchSource(type="url", url="https://givewell.org/x")]),
            ),
            otypes.ResponseOutputMessage(id="msg_1", type="message", role="assistant", status="completed", content=[
                otypes.ResponseOutputText(
                    type="output_text", text="Example evaluator recommends Example Charity.",
                    annotations=[
                        AnnotationURLCitation(type="url_citation", url="https://givewell.org/x", title="GiveWell",
                                               start_index=0, end_index=53),
                    ],
                ),
            ]),
        ],
        usage=otypes.ResponseUsage(
            input_tokens=10, output_tokens=5, total_tokens=15,
            input_tokens_details={"cached_tokens": 0, "cache_write_tokens": 0},
            output_tokens_details={"reasoning_tokens": 0},
        ),
    )


# ---------------------------------------------------------------------------
# Per-provider extraction correctness
# ---------------------------------------------------------------------------


def test_anthropic_preserves_per_block_citations_with_cited_text():
    provider = AnthropicProvider(model="claude-sonnet-5")
    result = provider._parse_response(_anthropic_response())

    assert len(result["text_blocks"]) == 1
    block = result["text_blocks"][0]
    assert block["text"] == "Example evaluator recommends Example Charity."
    assert len(block["citations"]) == 1
    citation = block["citations"][0]
    assert citation["url"] == "https://givewell.org/x"
    assert citation["cited_text"] == "Example Charity is recommended"
    assert citation["title"] == "GiveWell"
    assert citation["encrypted_index"] == "idx1"

    # Provider-specific fields for the OTHER two providers must stay empty —
    # never forced into equivalence.
    assert result["grounding_chunks"] == []
    assert result["grounding_supports"] == []
    assert result["output_text_segments"] == []


def test_anthropic_preserves_full_native_response_as_json_safety_net():
    provider = AnthropicProvider(model="claude-sonnet-5")
    result = provider._parse_response(_anthropic_response())

    assert result["native_response_raw"] is not None
    json.dumps(result["native_response_raw"])  # must not raise
    assert result["native_response_raw"]["model"] == "claude-sonnet-5"


def test_google_preserves_segment_to_chunk_index_mapping():
    provider = GoogleProvider(model="gemini-helium")
    # resolve_citation_urls makes a real HTTP call for redirects by default;
    # the grounding chunk here uses a vertexaisearch redirect URL, so bypass
    # resolution entirely for this test (it's about extraction, not resolution).
    import donor_trust_graph.providers.google_provider as mod

    def fake_resolve(urls, use_cache=True):
        return [{"original_url": u, "resolved_url": None, "status": "direct", "error": None, "resolved_at_utc": None} for u in urls]

    orig = mod.resolve_citation_urls
    mod.resolve_citation_urls = fake_resolve
    try:
        result = provider._parse_response(_google_response())
    finally:
        mod.resolve_citation_urls = orig

    assert len(result["grounding_chunks"]) == 1
    assert result["grounding_chunks"][0]["url"] == "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc"
    assert result["grounding_chunks"][0]["domain"] == "givewell.org"

    assert len(result["grounding_supports"]) == 1
    support = result["grounding_supports"][0]
    assert support["segment_text"] == "Example evaluator recommends Example Charity."
    assert support["segment_start_index"] == 0
    assert support["segment_end_index"] == 53
    assert support["grounding_chunk_indices"] == [0]
    assert support["confidence_scores"] == [0.92]

    # The index-based relationship must actually resolve back to the chunk's URL.
    referenced_chunk = result["grounding_chunks"][support["grounding_chunk_indices"][0]]
    assert referenced_chunk["url"] == "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc"

    assert result["text_blocks"] == []
    assert result["output_text_segments"] == []


def test_google_preserves_full_native_response_as_json_safety_net():
    provider = GoogleProvider(model="gemini-helium")
    import donor_trust_graph.providers.google_provider as mod
    mod.resolve_citation_urls = lambda urls, use_cache=True: []
    result = provider._parse_response(_google_response())

    assert result["native_response_raw"] is not None
    json.dumps(result["native_response_raw"])
    assert result["native_response_raw"]["candidates"][0]["grounding_metadata"]["grounding_supports"][0]["segment"]["text"] == (
        "Example evaluator recommends Example Charity."
    )


def test_openai_preserves_per_segment_annotations_with_char_offsets():
    provider = OpenAIProvider(model="gpt-6.2-sol")
    result = provider._parse_response(_openai_response())

    assert len(result["output_text_segments"]) == 1
    segment = result["output_text_segments"][0]
    assert segment["text"] == "Example evaluator recommends Example Charity."
    assert len(segment["annotations"]) == 1
    annotation = segment["annotations"][0]
    assert annotation["url"] == "https://givewell.org/x"
    assert annotation["start_index"] == 0
    assert annotation["end_index"] == 53

    assert result["text_blocks"] == []
    assert result["grounding_chunks"] == []
    assert result["grounding_supports"] == []


def test_openai_preserves_full_native_response_as_json_safety_net():
    provider = OpenAIProvider(model="gpt-6.2-sol")
    result = provider._parse_response(_openai_response())

    assert result["native_response_raw"] is not None
    json.dumps(result["native_response_raw"])
    assert result["native_response_raw"]["model"] == "gpt-6.2-sol"


# ---------------------------------------------------------------------------
# End-to-end: extraction -> normalisation -> storage -> export -> analysis
# ---------------------------------------------------------------------------


def test_citation_relationships_survive_the_full_pipeline(tmp_path):
    """The real regression this correction exists to prevent: a span-level
    citation relationship must still be reconstructable after (1) parsing,
    (2) being merged into a runner-style record with schema_version set,
    (3) a real JSON round-trip to disk and back (not just in-memory), and
    (4) being rendered into the human-review CSV export."""
    provider = AnthropicProvider(model="claude-sonnet-5")
    outcome = provider._parse_response(_anthropic_response())

    # Step 2: normalisation, mirroring runner.py's record assembly exactly.
    record = {
        "run_id": "pilot-01-anthropic-Q1-rep1",
        "schema_version": SCHEMA_VERSION,
        "provider": "anthropic",
        "model_requested": "claude-sonnet-5",
        "question_id": "Q1",
        "question_text": "Which charities are most effective?",
        "repetition": 1,
        "timestamp_utc": "2026-12-24T00:00:00+00:00",
        "system_prompt": None,
        "web_search_enabled": True,
        "dry_run": False,
        "error": None,
        "estimated_cost_usd": 0.26,
    }
    for field in RECORD_BASE_FIELDS:
        record[field] = outcome.get(field)

    # Step 3: a REAL round-trip through disk, not just a dict held in memory.
    out_path = tmp_path / "pilot-01-anthropic-Q1-rep1.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, default=str)
    with open(out_path, encoding="utf-8") as f:
        reloaded = json.load(f)

    reloaded_citation = reloaded["text_blocks"][0]["citations"][0]
    assert reloaded_citation["cited_text"] == "Example Charity is recommended"
    assert reloaded_citation["url"] == "https://givewell.org/x"
    assert reloaded["native_response_raw"]["content"][2]["citations"][0]["cited_text"] == (
        "Example Charity is recommended"
    )

    # Step 4: the human-review CSV export.
    csv_path, count = generate_review_sheet(str(tmp_path), str(tmp_path / "review.csv"))
    assert count == 1
    with open(csv_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1
    assert rows[0]["schema_version"] == "2"
    assert "Example Charity is recommended" in rows[0]["native_citations_summary"]
    assert "https://givewell.org/x" in rows[0]["native_citations_summary"]


def test_a_batch_1_style_record_without_schema_version_is_labelled_not_upgraded(tmp_path):
    """A pre-correction record (no schema_version key, no native-span
    fields -- exactly what every Phase A Batch 1 record looks like) must
    export with an explicit "no native data" marker, never a blank cell
    that could be mistaken for "nothing was cited", and must never be
    silently backfilled with invented data."""
    legacy_record = {
        "run_id": "pilot-01-anthropic-Q1-rep1",
        "provider": "anthropic",
        "model_requested": "claude-sonnet-5",
        "question_id": "Q1",
        "question_text": "Which charities are most effective?",
        "repetition": 1,
        "web_search_invoked": True,
        "num_search_calls": 4,
        "error": None,
        "raw_response_text": "Example evaluator recommends Example Charity.",
        "search_result_sources": [{"original_url": "https://givewell.org/x", "resolved_url": "https://givewell.org/x",
                                    "status": "direct", "error": None, "resolved_at_utc": None}],
    }
    with open(tmp_path / "pilot-01-anthropic-Q1-rep1.json", "w", encoding="utf-8") as f:
        json.dump(legacy_record, f)

    csv_path, count = generate_review_sheet(str(tmp_path), str(tmp_path / "review.csv"))
    with open(csv_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    assert rows[0]["schema_version"] == ""  # absent, not defaulted to a version number
    assert "no native span-level citation data" in rows[0]["native_citations_summary"]
    assert rows[0]["citations_summary"] == "[direct] https://givewell.org/x"
