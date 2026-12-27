"""Pricing table and spending safeguards.

Prices are USD per 1M tokens / per 1,000 search calls, as verified against
each provider's official documentation on 2026-12-24 — see
the providers' pricing pages. Re-check before any live run, since providers
change prices without notice.
"""

import json
import os

PRICING = {
    ("openai", "gpt-6.2-sol"): {
        "input": 2.00,
        "output": 10.00,
        "search_per_1k": 10.00,
        "search_free_per_month": 0,
    },
    ("anthropic", "claude-sonnet-5"): {
        "input": 3.00,
        "output": 15.00,
        "search_per_1k": 10.00,
        "search_free_per_month": 0,
    },
    ("google", "gemini-helium"): {
        "input": 1.50,
        "output": 7.50,
        "search_per_1k": 14.00,
        "search_free_per_month": 5000,
    },
}

# Conservative per-call worst-case assumption, used only for the pre-call
# budget check (not for recording actual cost). See docs/methodology.md for how these numbers were chosen.
#
# LIMITATION (documented, not just implicit): this is a FIXED heuristic, not
# adaptive. If a single response invokes more searches or uses more tokens
# than assumed here, the pre-call gate can still let that call through even
# though its eventual actual cost is higher than this estimate. The post-call
# accounting in CostTracker.record() is always computed from the response's
# real, reported usage — never capped at this heuristic — so actual spend is
# never silently underbilled. The safeguard this buys: total overspend past
# the configured cap is bounded to, at most, one call's real cost beyond it
# (the run halts immediately after that call), not unlimited runaway spend.
# If real-world responses are seen invoking routinely more than
# CONSERVATIVE_SEARCH_CALLS searches, raise this constant so the pre-call gate
# stays meaningfully protective rather than reactive-only.
CONSERVATIVE_INPUT_TOKENS = 4000
CONSERVATIVE_OUTPUT_TOKENS = 600
CONSERVATIVE_SEARCH_CALLS = 2


def price_for(provider, model):
    key = (provider, model)
    if key not in PRICING:
        raise ValueError(
            f"No pricing entry for {provider}/{model}. Add it to "
            "src/donor_trust_graph/cost.py (with a verified source) before running live."
        )
    return PRICING[key]


def compute_cost(provider, model, input_tokens, output_tokens, search_calls, free_searches_remaining=0):
    """Cost for one call, given its actual (or assumed) usage figures."""
    p = price_for(provider, model)
    token_cost = (input_tokens / 1_000_000) * p["input"] + (output_tokens / 1_000_000) * p["output"]
    billable_searches = max(0, search_calls - free_searches_remaining)
    search_cost = (billable_searches / 1000) * p["search_per_1k"]
    return round(token_cost + search_cost, 6)


def conservative_estimate(provider, model):
    """Worst-case estimate for one call, used to gate a live call before it's made."""
    return compute_cost(
        provider,
        model,
        CONSERVATIVE_INPUT_TOKENS,
        CONSERVATIVE_OUTPUT_TOKENS,
        CONSERVATIVE_SEARCH_CALLS,
        free_searches_remaining=0,
    )


class BudgetExceededError(RuntimeError):
    """Raised when a live call would push, or has pushed, spend past the cap."""


class CostTracker:
    """Tracks cumulative spend for a pilot run.

    Persists to disk so that a resumed run (re-invoking the same command
    after a crash, an error, or a deliberate pause) does not lose track of
    money already spent in earlier, completed calls.
    """

    def __init__(self, state_path, budget_cap_usd):
        self.state_path = state_path
        self.budget_cap_usd = budget_cap_usd
        self.total_spent_usd = 0.0
        self.google_searches_this_run = 0
        self._load()

    def _load(self):
        if os.path.exists(self.state_path):
            with open(self.state_path, encoding="utf-8") as f:
                data = json.load(f)
            self.total_spent_usd = data.get("total_spent_usd", 0.0)
            self.google_searches_this_run = data.get("google_searches_this_run", 0)

    def _save(self):
        os.makedirs(os.path.dirname(self.state_path) or ".", exist_ok=True)
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "total_spent_usd": self.total_spent_usd,
                    "google_searches_this_run": self.google_searches_this_run,
                },
                f,
                indent=2,
            )

    def check_before_call(self, conservative_estimate_usd):
        """Raise before making a call if even the worst case would bust the budget."""
        projected = self.total_spent_usd + conservative_estimate_usd
        if projected > self.budget_cap_usd:
            raise BudgetExceededError(
                f"Projected spend ${projected:.4f} (already spent ${self.total_spent_usd:.4f}, "
                f"this call's worst-case cost ${conservative_estimate_usd:.4f}) would exceed the "
                f"${self.budget_cap_usd:.2f} budget cap. Aborting before making this call."
            )

    def record(self, actual_cost_usd, google_searches=0):
        """Record a completed call's actual cost; raise if the cap is now exceeded."""
        self.total_spent_usd = round(self.total_spent_usd + actual_cost_usd, 6)
        self.google_searches_this_run += google_searches
        self._save()
        if self.total_spent_usd > self.budget_cap_usd:
            raise BudgetExceededError(
                f"Actual cumulative spend ${self.total_spent_usd:.4f} has exceeded the "
                f"${self.budget_cap_usd:.2f} budget cap. Halting remaining calls in this run."
            )
