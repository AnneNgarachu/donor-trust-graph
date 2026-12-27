"""Command-line entry point.

Loads .env for credentials (never prints or logs their values), then either
runs the pilot (dry-run or live) or generates the human-review CSV from
existing raw data.
"""

import argparse
import json
import os
import sys

from dotenv import load_dotenv

from .review import generate_review_sheet
from .runner import run_pilot

PROVIDER_ENV_VARS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "google": "GOOGLE_API_KEY",
}


def build_parser():
    parser = argparse.ArgumentParser(description="The Donor Trust Graph — pilot experiment runner")
    parser.add_argument("--config", default="experiments/protocols/pilot-01-config.json")
    parser.add_argument("--raw-data-dir", default="experiments/raw-data/pilot-01")
    parser.add_argument("--dry-run", action="store_true", help="Build all requests but make no external API calls")
    parser.add_argument("--budget", type=float, default=None, help="Override the config's budget cap, in USD")
    parser.add_argument(
        "--providers",
        default=None,
        help="Comma-separated provider names to run, e.g. 'anthropic,google' (default: all providers in --config). "
        "Only the env var(s) for the selected provider(s) are required — unselected providers are never touched.",
    )
    parser.add_argument(
        "--questions",
        default=None,
        help="Comma-separated question IDs to run, e.g. 'Q1' (default: all questions in --config)",
    )
    parser.add_argument(
        "--repetitions",
        type=int,
        default=None,
        help="Override the config's repetition count for this invocation",
    )
    parser.add_argument(
        "--generate-review-sheet",
        action="store_true",
        help="Generate the human-coding CSV from existing raw responses, then exit (no API calls either way)",
    )
    parser.add_argument("--review-output", default="experiments/analysis/pilot-01-review.csv")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip the interactive confirmation prompt before a live run (still requires --dry-run to be absent)",
    )
    return parser


def _apply_filters(config, args):
    """Narrow the loaded config to the providers/questions/repetitions requested on the
    command line. Returns a new dict — the caller's config object is not mutated."""
    config = dict(config)

    if args.providers:
        wanted = {p.strip() for p in args.providers.split(",") if p.strip()}
        config["providers"] = [p for p in config["providers"] if p["provider"] in wanted]
        unknown = wanted - {p["provider"] for p in config["providers"]}
        if unknown:
            raise ValueError(f"--providers named provider(s) not in {args.config}: {sorted(unknown)}")

    if args.questions:
        wanted_q = {q.strip() for q in args.questions.split(",") if q.strip()}
        config["questions"] = [q for q in config["questions"] if q["id"] in wanted_q]
        unknown_q = wanted_q - {q["id"] for q in config["questions"]}
        if unknown_q:
            raise ValueError(f"--questions named question id(s) not in {args.config}: {sorted(unknown_q)}")

    if args.repetitions is not None:
        config["repetitions"] = args.repetitions

    if not config["providers"]:
        raise ValueError("No providers selected — check --providers against the config file.")
    if not config["questions"]:
        raise ValueError("No questions selected — check --questions against the config file.")

    return config


def main(argv=None):
    load_dotenv()  # loads .env into process env; values are never printed or logged by this tool

    args = build_parser().parse_args(argv)

    if args.generate_review_sheet:
        path, count = generate_review_sheet(args.raw_data_dir, args.review_output)
        print(f"Wrote review sheet for {count} response(s) to {path}")
        return 0

    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)

    try:
        config = _apply_filters(config, args)
    except ValueError as exc:
        print(f"Invalid selection: {exc}", file=sys.stderr)
        return 1

    selected_providers = [p["provider"] for p in config["providers"]]

    if not args.dry_run:
        required_vars = [PROVIDER_ENV_VARS[p] for p in selected_providers]
        missing = [name for name in required_vars if not os.getenv(name)]
        if missing:
            print(
                f"Refusing to run live: missing environment variable(s) {missing}. "
                "Set them in .env, or pass --dry-run.",
                file=sys.stderr,
            )
            return 1

        budget = args.budget if args.budget is not None else config["budget_cap_usd"]
        print(f"This will make LIVE, PAID API calls to: {', '.join(selected_providers)}.")
        print(f"Budget cap for this run: ${budget:.2f}")
        if not args.yes:
            confirm = input("Type 'yes' to proceed: ")
            if confirm.strip().lower() != "yes":
                print("Aborted — no API calls made.")
                return 1

    results = run_pilot(
        config,
        args.raw_data_dir,
        dry_run=args.dry_run,
        budget_cap_usd=args.budget,
    )

    total_cost = sum(r.get("estimated_cost_usd", 0.0) or 0.0 for r in results)
    errors = [r for r in results if r.get("error")]
    mode = "DRY RUN — no cost incurred" if args.dry_run else f"estimated total cost ${total_cost:.4f}"
    print(f"Completed {len(results)} record(s) ({len(errors)} with errors). {mode}.")
    if errors:
        for e in errors:
            print(f"  - {e['run_id']}: {e['error']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
