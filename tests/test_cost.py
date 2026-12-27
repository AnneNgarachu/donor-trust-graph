import json

import pytest

from donor_trust_graph.cost import (
    BudgetExceededError,
    CostTracker,
    compute_cost,
    conservative_estimate,
    price_for,
)


def test_price_for_known_model():
    p = price_for("anthropic", "claude-sonnet-5")
    assert p["input"] == 3.00
    assert p["output"] == 15.00


def test_price_for_unknown_model_raises():
    with pytest.raises(ValueError):
        price_for("openai", "not-a-real-model")


def test_compute_cost_no_search():
    # 1,000,000 input tokens + 1,000,000 output tokens, no search calls
    cost = compute_cost("openai", "gpt-6.2-sol", 1_000_000, 1_000_000, 0)
    assert cost == pytest.approx(2.00 + 10.00)


def test_compute_cost_with_billable_search():
    # 1,000 search calls, no free allowance -> full $10/1k search cost
    cost = compute_cost("anthropic", "claude-sonnet-5", 0, 0, 1000, free_searches_remaining=0)
    assert cost == pytest.approx(10.00)


def test_compute_cost_google_free_tier_absorbs_small_usage():
    # Pilot-scale usage (a handful of searches) stays within Google's free allowance
    cost = compute_cost("google", "gemini-helium", 0, 0, 12, free_searches_remaining=5000)
    assert cost == 0.0


def test_compute_cost_google_partial_billing_past_free_tier():
    # 5,000 free + 100 billable searches
    cost = compute_cost("google", "gemini-helium", 0, 0, 100, free_searches_remaining=50)
    # only 50 of the 100 are billable
    assert cost == pytest.approx((50 / 1000) * 14.00)


def test_conservative_estimate_is_positive_and_provider_specific():
    openai_est = conservative_estimate("openai", "gpt-6.2-sol")
    anthropic_est = conservative_estimate("anthropic", "claude-sonnet-5")
    assert openai_est > 0
    assert anthropic_est > 0
    assert openai_est != anthropic_est  # different pricing tiers


def test_tracker_check_before_call_raises_when_projected_exceeds_cap(tmp_path):
    state_path = tmp_path / "cost_tracker.json"
    tracker = CostTracker(str(state_path), budget_cap_usd=0.05)
    with pytest.raises(BudgetExceededError):
        tracker.check_before_call(0.10)


def test_tracker_check_before_call_allows_when_within_cap(tmp_path):
    state_path = tmp_path / "cost_tracker.json"
    tracker = CostTracker(str(state_path), budget_cap_usd=5.00)
    tracker.check_before_call(0.01)  # should not raise


def test_tracker_record_persists_and_accumulates(tmp_path):
    state_path = tmp_path / "cost_tracker.json"
    tracker = CostTracker(str(state_path), budget_cap_usd=5.00)
    tracker.record(1.00)
    tracker.record(0.50, google_searches=3)

    assert tracker.total_spent_usd == pytest.approx(1.50)
    assert tracker.google_searches_this_run == 3
    assert state_path.exists()

    with open(state_path, encoding="utf-8") as f:
        data = json.load(f)
    assert data["total_spent_usd"] == pytest.approx(1.50)
    assert data["google_searches_this_run"] == 3


def test_tracker_resumes_prior_spend_from_disk(tmp_path):
    state_path = tmp_path / "cost_tracker.json"
    first = CostTracker(str(state_path), budget_cap_usd=5.00)
    first.record(2.00)

    # Simulate a fresh process picking up the same state file (a resumed run)
    second = CostTracker(str(state_path), budget_cap_usd=5.00)
    assert second.total_spent_usd == pytest.approx(2.00)


def test_tracker_record_raises_when_actual_spend_exceeds_cap(tmp_path):
    state_path = tmp_path / "cost_tracker.json"
    tracker = CostTracker(str(state_path), budget_cap_usd=1.00)
    tracker.record(0.60)  # fine, under cap
    with pytest.raises(BudgetExceededError):
        tracker.record(0.60)  # cumulative 1.20 > 1.00 cap
    # the overage is still persisted so the caller can inspect/halt correctly
    assert tracker.total_spent_usd == pytest.approx(1.20)
