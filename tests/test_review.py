"""Tests for the human-review CSV export — in particular, that the new
schema-uniform citation shape (direct / resolved / failed) renders readably
and that a failed resolution is shown, not hidden."""

import csv
import json
import os

from donor_trust_graph.review import _format_citations, generate_review_sheet


def test_format_citations_handles_all_statuses():
    sources = [
        {"original_url": "https://givewell.org/x", "resolved_url": "https://givewell.org/x", "status": "direct", "error": None},
        {
            "original_url": "https://vertexaisearch.cloud.google.com/redirect/1",
            "resolved_url": "https://cochranelibrary.com/y",
            "status": "resolved",
            "error": None,
        },
        {
            "original_url": "https://vertexaisearch.cloud.google.com/redirect/2",
            "resolved_url": None,
            "status": "failed",
            "error": "URLError: timed out",
        },
    ]
    text = _format_citations(sources)
    assert "[direct] https://givewell.org/x" in text
    assert "[resolved] https://vertexaisearch.cloud.google.com/redirect/1 -> https://cochranelibrary.com/y" in text
    assert "[FAILED to resolve] https://vertexaisearch.cloud.google.com/redirect/2" in text
    assert "timed out" in text


def test_format_citations_empty_list():
    assert _format_citations([]) == ""
    assert _format_citations(None) == ""


def test_format_citations_backward_compatible_with_plain_strings():
    # Pre-schema-change records (if any ever existed) used plain URL strings.
    assert _format_citations(["https://example.com/a"]) == "[direct] https://example.com/a"


def test_generate_review_sheet_includes_citations_summary_column(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    record = {
        "run_id": "pilot-01-google-Q1-rep1",
        "provider": "google",
        "model_requested": "gemini-helium",
        "question_id": "Q1",
        "question_text": "Test question?",
        "repetition": 1,
        "web_search_invoked": True,
        "num_search_calls": 1,
        "error": None,
        "raw_response_text": "An answer.",
        "search_result_sources": [
            {
                "original_url": "https://vertexaisearch.cloud.google.com/redirect/1",
                "resolved_url": "https://givewell.org/x",
                "status": "resolved",
                "error": None,
            }
        ],
    }
    with open(raw_dir / "pilot-01-google-Q1-rep1.json", "w", encoding="utf-8") as f:
        json.dump(record, f)

    out_csv = tmp_path / "review.csv"
    path, count = generate_review_sheet(str(raw_dir), str(out_csv))

    assert count == 1
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1
    assert "givewell.org" in rows[0]["citations_summary"]
    assert rows[0]["mentions_givedirectly"] == ""  # coding columns start empty


def test_generate_review_sheet_skips_internal_state_files(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    with open(raw_dir / "_cost_tracker.json", "w", encoding="utf-8") as f:
        json.dump({"total_spent_usd": 1.0}, f)

    _, count = generate_review_sheet(str(raw_dir), str(tmp_path / "review.csv"))
    assert count == 0
