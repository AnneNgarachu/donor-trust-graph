"""Orchestrates the pilot: question x provider x repetition, with resumable
execution, per-call and cumulative budget safeguards, and raw-response
preservation. See docs/methodology.md for the full protocol
this implements.
"""

import json
import os
from datetime import datetime, timezone

from .cost import BudgetExceededError, CostTracker, compute_cost, conservative_estimate, price_for
from .providers.anthropic_provider import AnthropicProvider
from .providers.google_provider import GoogleProvider
from .providers.openai_provider import OpenAIProvider

PROVIDER_CLASSES = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "google": GoogleProvider,
}

# Bump this whenever the RECORD shape changes in a way that affects what a
# downstream reader can assume is present. Records never carry an implicit
# version — absence of the "schema_version" key (true of every Phase A,
# Batch 1 record collected 2026-12-24, before this field existed) means
# "version 1": raw_response_text + search_result_sources only, no native
# per-span citation data, no native_response_raw. Treat that absence as the
# version marker, not as missing data to be filled in — Batch 1's records
# are frozen and are never retroactively upgraded. See
# docs/methodology.md.
SCHEMA_VERSION = 2

RECORD_BASE_FIELDS = (
    "model_returned",
    "raw_response_text",
    "web_search_invoked",
    "num_search_calls",
    "search_queries_issued",
    "search_result_sources",
    "input_tokens",
    "output_tokens",
    "thinking_or_reasoning_setting",
    "sampling_params",
    "native_response_raw",
    "text_blocks",
    "grounding_chunks",
    "grounding_supports",
    "output_text_segments",
)


def run_id_for(pilot_id, provider, question_id, repetition, dry_run):
    suffix = "-DRYRUN" if dry_run else ""
    return f"{pilot_id}-{provider}-{question_id}-rep{repetition}{suffix}"


def run_pilot(config, raw_data_dir, dry_run=False, budget_cap_usd=None, provider_classes=None):
    """Run every (provider, question, repetition) combination in `config`.

    Resumable: if a record's output file already exists, it's loaded and
    returned as-is rather than re-queried. Stops immediately (returning
    everything completed so far) if a budget safeguard trips.
    """
    providers_map = provider_classes if provider_classes is not None else PROVIDER_CLASSES

    pilot_id = config["pilot_id"]
    budget = budget_cap_usd if budget_cap_usd is not None else config["budget_cap_usd"]
    os.makedirs(raw_data_dir, exist_ok=True)

    state_path = os.path.join(raw_data_dir, "_cost_tracker.json")
    tracker = CostTracker(state_path, budget)

    results = []

    for provider_spec in config["providers"]:
        provider_name = provider_spec["provider"]
        model = provider_spec["model"]
        provider_cls = providers_map[provider_name]
        provider = provider_cls(model=model, dry_run=dry_run)

        for question in config["questions"]:
            for repetition in range(1, config["repetitions"] + 1):
                run_id = run_id_for(pilot_id, provider_name, question["id"], repetition, dry_run)
                out_path = os.path.join(raw_data_dir, f"{run_id}.json")

                if os.path.exists(out_path):
                    with open(out_path, encoding="utf-8") as f:
                        existing = json.load(f)
                    if existing.get("error") is None:
                        # A genuinely completed call — resuming must never repeat it.
                        results.append(existing)
                        continue
                    # A previously failed or interrupted call (including one halted by the
                    # budget safeguard) is NOT treated as done. Fall through and retry it —
                    # otherwise a transient failure becomes permanent on every future resume.

                record = {
                    "run_id": run_id,
                    "schema_version": SCHEMA_VERSION,
                    "provider": provider_name,
                    "model_requested": model,
                    "question_id": question["id"],
                    "question_text": question["text"],
                    "repetition": repetition,
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "system_prompt": None,
                    "web_search_enabled": True,
                    "dry_run": dry_run,
                    "error": None,
                    "estimated_cost_usd": 0.0,
                }

                if not dry_run:
                    try:
                        tracker.check_before_call(conservative_estimate(provider_name, model))
                    except BudgetExceededError as exc:
                        record["error"] = str(exc)
                        _write(out_path, record)
                        results.append(record)
                        print(f"BUDGET SAFEGUARD (pre-call): {exc}")
                        return results

                try:
                    outcome = provider.query(question["text"])
                    for field in RECORD_BASE_FIELDS:
                        record[field] = outcome.get(field)
                except Exception as exc:  # noqa: BLE001 - one bad call must not kill the whole run
                    record["error"] = f"{type(exc).__name__}: {exc}"
                    for field in RECORD_BASE_FIELDS:
                        record.setdefault(field, [] if field.endswith("s") else (0 if "tokens" in field else None))
                    record["raw_response_text"] = record.get("raw_response_text") or ""
                    record["web_search_invoked"] = bool(record.get("web_search_invoked"))

                if not dry_run and record["error"] is None:
                    free_remaining = 0
                    if provider_name == "google":
                        free_total = price_for(provider_name, model).get("search_free_per_month", 0)
                        free_remaining = max(0, free_total - tracker.google_searches_this_run)

                    cost = compute_cost(
                        provider_name,
                        model,
                        record.get("input_tokens", 0) or 0,
                        record.get("output_tokens", 0) or 0,
                        record.get("num_search_calls", 0) or 0,
                        free_searches_remaining=free_remaining,
                    )
                    record["estimated_cost_usd"] = cost

                    searches_for_tracker = record.get("num_search_calls", 0) or 0 if provider_name == "google" else 0
                    try:
                        tracker.record(cost, google_searches=searches_for_tracker)
                    except BudgetExceededError as exc:
                        _write(out_path, record)
                        results.append(record)
                        print(f"BUDGET SAFEGUARD (post-call): {exc}")
                        return results

                _write(out_path, record)
                results.append(record)

    return results


def _write(path, record):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, default=str)
