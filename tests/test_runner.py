"""Runner tests using a fake in-memory provider — no network access, no SDKs
invoked. Exercises dry-run, raw-response preservation, resumable execution,
and the budget safeguard.
"""

import json
import os

import pytest

from donor_trust_graph.cost import CONSERVATIVE_SEARCH_CALLS, compute_cost
from donor_trust_graph.runner import run_pilot


class FakeProvider:
    """Test double standing in for a real provider. Tracks how many times
    it's actually queried, so tests can prove resumed runs skip completed work."""

    call_count = 0

    def __init__(self, model, dry_run=False):
        self.model = model
        self.dry_run = dry_run

    def query(self, question_text):
        FakeProvider.call_count += 1
        return {
            "model_returned": self.model,
            "raw_response_text": f"fake answer to: {question_text}",
            "web_search_invoked": True,
            "num_search_calls": 1,
            "search_queries_issued": ["fake query"],
            "search_result_sources": ["https://example.com/source"],
            "input_tokens": 500,
            "output_tokens": 200,
            "thinking_or_reasoning_setting": "n/a",
            "sampling_params": {},
        }


class MultiSearchProvider:
    """A single response that invokes more searches than the budget safeguard's
    fixed pre-call conservative estimate assumes — proves the POST-call
    accounting is authoritative and bills every search that actually happened,
    not just the number the pre-call heuristic guessed at."""

    def __init__(self, model, dry_run=False):
        self.model = model
        self.dry_run = dry_run

    def query(self, question_text):
        num_searches = CONSERVATIVE_SEARCH_CALLS + 3  # deliberately more than the pre-call estimate assumes
        return {
            "model_returned": self.model,
            "raw_response_text": "answer after several searches",
            "web_search_invoked": True,
            "num_search_calls": num_searches,
            "search_queries_issued": [f"query {i}" for i in range(num_searches)],
            "search_result_sources": [f"https://example.com/{i}" for i in range(num_searches)],
            "input_tokens": 500,
            "output_tokens": 200,
            "thinking_or_reasoning_setting": "n/a",
            "sampling_params": {},
        }


class FailingProvider:
    """Always raises — used to test that one bad call doesn't kill the run."""

    def __init__(self, model, dry_run=False):
        self.model = model
        self.dry_run = dry_run

    def query(self, question_text):
        raise RuntimeError("simulated provider failure")


def _tiny_config(budget=5.0, repetitions=2):
    return {
        "pilot_id": "test-pilot",
        "budget_cap_usd": budget,
        "repetitions": repetitions,
        "questions": [{"id": "Q1", "stage": "discovery", "text": "Test question?"}],
        "providers": [{"provider": "fake", "model": "fake-model-1"}],
    }


def test_dry_run_creates_expected_number_of_records_with_zero_cost(tmp_path):
    config = _tiny_config(repetitions=3)
    results = run_pilot(
        config,
        str(tmp_path),
        dry_run=True,
        provider_classes={"fake": FakeProvider},
    )
    assert len(results) == 3
    for r in results:
        assert r["dry_run"] is True
        assert r["estimated_cost_usd"] == 0.0
        assert r["error"] is None

    files = [f for f in os.listdir(tmp_path) if f.endswith(".json") and not f.startswith("_")]
    assert len(files) == 3
    assert all("-DRYRUN" in f for f in files)


def test_live_run_preserves_raw_response_and_computes_cost(tmp_path):
    FakeProvider.call_count = 0
    config = _tiny_config(repetitions=1)
    # "fake" isn't in cost.PRICING, so patch it in for this test via monkeypatch-free approach:
    # use a pricing-aware fake model name that IS registered, by reusing a known provider/model pair.
    config["providers"] = [{"provider": "anthropic", "model": "claude-sonnet-5"}]

    results = run_pilot(
        config,
        str(tmp_path),
        dry_run=False,
        provider_classes={"anthropic": FakeProvider},
    )

    assert len(results) == 1
    record = results[0]
    assert record["error"] is None
    assert record["raw_response_text"] == "fake answer to: Test question?"
    assert record["input_tokens"] == 500
    assert record["output_tokens"] == 200
    assert record["estimated_cost_usd"] > 0

    saved_path = os.path.join(str(tmp_path), f"{record['run_id']}.json")
    assert os.path.exists(saved_path)
    with open(saved_path, encoding="utf-8") as f:
        saved = json.load(f)
    assert saved["raw_response_text"] == record["raw_response_text"]


def test_resumed_run_skips_already_completed_work(tmp_path):
    FakeProvider.call_count = 0
    config = _tiny_config(repetitions=2)
    config["providers"] = [{"provider": "anthropic", "model": "claude-sonnet-5"}]

    first = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": FakeProvider})
    assert FakeProvider.call_count == 2
    assert len(first) == 2

    # Resume: re-invoke with the same config and output dir
    second = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": FakeProvider})
    assert FakeProvider.call_count == 2  # no new calls made
    assert len(second) == 2
    assert [r["run_id"] for r in second] == [r["run_id"] for r in first]


def test_budget_safeguard_halts_before_exceeding_cap(tmp_path):
    FakeProvider.call_count = 0
    config = _tiny_config(repetitions=5, budget=0.0001)  # tiny cap, guaranteed to trip immediately
    config["providers"] = [{"provider": "anthropic", "model": "claude-sonnet-5"}]

    results = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": FakeProvider})

    # The pre-call check should abort before any live call is attempted
    assert FakeProvider.call_count == 0
    assert len(results) == 1
    assert results[0]["error"] is not None
    assert "budget" in results[0]["error"].lower()


def test_one_failed_call_does_not_abort_the_whole_run(tmp_path):
    config = _tiny_config(repetitions=2)
    config["providers"] = [{"provider": "anthropic", "model": "claude-sonnet-5"}]

    results = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": FailingProvider})

    assert len(results) == 2
    assert all(r["error"] is not None for r in results)
    assert all("simulated provider failure" in r["error"] for r in results)


def test_resumed_run_retries_a_previously_failed_call_without_duplicating_successes(tmp_path):
    """A failed/interrupted call must not be permanently skipped on resume — only
    genuinely completed (error-free) records should be treated as done."""
    FakeProvider.call_count = 0
    config = _tiny_config(repetitions=1)
    config["providers"] = [{"provider": "anthropic", "model": "claude-sonnet-5"}]

    # First attempt fails and is persisted with an error.
    first = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": FailingProvider})
    assert len(first) == 1
    assert first[0]["error"] is not None

    # Resume with a provider that now succeeds: the failed record must be retried,
    # not skipped, and the run must not somehow produce two records for the same slot.
    second = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": FakeProvider})
    assert FakeProvider.call_count == 1
    assert len(second) == 1
    assert second[0]["error"] is None
    assert second[0]["raw_response_text"] == "fake answer to: Test question?"

    # A further resume, now that the call has genuinely succeeded, must not re-call it.
    third = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": FakeProvider})
    assert FakeProvider.call_count == 1  # unchanged — no new call made
    assert len(third) == 1
    assert third[0]["error"] is None


def test_increasing_repetitions_on_resume_preserves_existing_records_without_duplication(tmp_path):
    """Running once with repetitions=1, then resuming with repetitions=3,
    must: (a) leave the original rep1 record byte-for-byte unchanged, (b)
    make exactly 2 new calls (rep2, rep3), and (c) end up with exactly 3
    files, never duplicating or overwriting the first."""
    FakeProvider.call_count = 0
    config = _tiny_config(repetitions=1)
    config["providers"] = [{"provider": "anthropic", "model": "claude-sonnet-5"}]

    first = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": FakeProvider})
    assert FakeProvider.call_count == 1
    assert len(first) == 1
    rep1_run_id = first[0]["run_id"]
    rep1_path = os.path.join(str(tmp_path), f"{rep1_run_id}.json")
    with open(rep1_path, encoding="utf-8") as f:
        rep1_before = json.load(f)

    config["repetitions"] = 3
    second = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": FakeProvider})

    assert FakeProvider.call_count == 3  # 1 from before + exactly 2 new (rep2, rep3)
    assert len(second) == 3

    with open(rep1_path, encoding="utf-8") as f:
        rep1_after = json.load(f)
    assert rep1_after == rep1_before  # byte-for-byte unchanged — not re-run, not overwritten

    run_ids = {r["run_id"] for r in second}
    assert run_ids == {
        "test-pilot-anthropic-Q1-rep1",
        "test-pilot-anthropic-Q1-rep2",
        "test-pilot-anthropic-Q1-rep3",
    }
    all_files = [f for f in os.listdir(str(tmp_path)) if f.endswith(".json") and not f.startswith("_")]
    assert len(all_files) == 3  # no duplicates on disk either


def test_cumulative_spending_persists_across_separate_run_pilot_invocations(tmp_path):
    """The cost tracker must accumulate across separate run_pilot() calls
    against the same raw-data directory — simulating separate CLI
    invocations (e.g. two different batches of the same pilot) rather than
    one long-lived process."""
    config_a = _tiny_config(repetitions=1, budget=5.0)
    config_a["providers"] = [{"provider": "anthropic", "model": "claude-sonnet-5"}]
    config_a["questions"] = [{"id": "Q1", "stage": "discovery", "text": "First question?"}]

    run_pilot(config_a, str(tmp_path), dry_run=False, provider_classes={"anthropic": FakeProvider})

    tracker_path = os.path.join(str(tmp_path), "_cost_tracker.json")
    with open(tracker_path, encoding="utf-8") as f:
        after_first = json.load(f)
    spend_after_first = after_first["total_spent_usd"]
    assert spend_after_first > 0

    # A second, independent invocation (different question -> different run_id,
    # so it's not skipped as already-done) against the SAME raw-data directory.
    config_b = _tiny_config(repetitions=1, budget=5.0)
    config_b["providers"] = [{"provider": "anthropic", "model": "claude-sonnet-5"}]
    config_b["questions"] = [{"id": "Q2", "stage": "comparison", "text": "Second question?"}]

    run_pilot(config_b, str(tmp_path), dry_run=False, provider_classes={"anthropic": FakeProvider})

    with open(tracker_path, encoding="utf-8") as f:
        after_second = json.load(f)

    assert after_second["total_spent_usd"] > spend_after_first
    assert after_second["total_spent_usd"] == pytest.approx(spend_after_first * 2)


def test_actual_cost_bills_every_search_even_beyond_the_conservative_estimate(tmp_path):
    """The pre-call budget check uses a FIXED conservative assumption
    (cost.CONSERVATIVE_SEARCH_CALLS) as a heuristic ceiling. This test documents
    and verifies that the POST-call cost is always computed from the real,
    reported search count — not capped at that heuristic — so a response that
    searches more than expected is still billed (and tracked) correctly."""
    config = _tiny_config(repetitions=1)
    config["providers"] = [{"provider": "anthropic", "model": "claude-sonnet-5"}]

    results = run_pilot(config, str(tmp_path), dry_run=False, provider_classes={"anthropic": MultiSearchProvider})

    assert len(results) == 1
    record = results[0]
    assert record["error"] is None
    assert record["num_search_calls"] == CONSERVATIVE_SEARCH_CALLS + 3

    expected_cost = compute_cost(
        "anthropic",
        "claude-sonnet-5",
        record["input_tokens"],
        record["output_tokens"],
        record["num_search_calls"],
        free_searches_remaining=0,
    )
    assert record["estimated_cost_usd"] == expected_cost
    # the real cost reflects every search that happened, not just the heuristic's guess
    assert record["num_search_calls"] > CONSERVATIVE_SEARCH_CALLS
