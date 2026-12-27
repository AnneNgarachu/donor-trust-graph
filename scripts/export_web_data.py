"""Export publication-cleared content to the web app.

The only inputs are the curated files in data/publication/. This script never
reads experiments/, so experimental material cannot reach the bundle unless
someone deliberately copies it into a curated file, attaches it to a cleared
dataset and gets it past scripts/check_bundle.py.

Run from anywhere:  python scripts/export_web_data.py
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "data" / "publication"
OUTPUT_DIR = ROOT / "web" / "src" / "data"

EVIDENCE_LABELS = {"primary source", "AI response", "retrieved source", "grounded citation", "our judgement"}


class PublicationError(ValueError):
    pass


def require_cleared(item_name, dataset_ids, statuses):
    if not dataset_ids:
        raise PublicationError(f"{item_name}: no dataset declared")
    for dataset_id in dataset_ids:
        if statuses.get(dataset_id) != "cleared":
            raise PublicationError(
                f"{item_name}: dataset '{dataset_id}' is {statuses.get(dataset_id, 'unknown')}, not cleared"
            )


PAGE_FILES = ("lab.json", "findings.json", "method.json")
# Stamped on private preview data. scripts/check_bundle.py refuses it in a release.
PREVIEW_MARKER = "PRIVATE PREVIEW"


def released(entry, statuses):
    """Held material needs both a cleared dataset and an explicit item approval."""
    return entry.get("release") == "approved" and statuses.get(entry.get("dataset")) == "cleared"


def withhold(pages, statuses, preview):
    """Drop unapproved assessments, unless building the private preview."""
    pages = json.loads(json.dumps(pages))
    if "lab.json" in pages:
        lab = pages["lab.json"]
        lab["items"] = [i for i in lab["items"] if preview or released(i, statuses)]
        lab["preview"] = PREVIEW_MARKER if preview else None
    for finding in pages.get("findings.json", {}).get("findings", []):
        observed = finding.pop("ai_observation", None)
        if observed and (preview or released(observed, statuses)):
            finding["ai_observation"] = observed["text"]
    return pages


def check_pages(pages, journeys, statuses):
    """Check the curated files behind the Lab, Findings and Methodology pages."""
    for filename, page in pages.items():
        require_cleared(filename, page.get("datasets"), statuses)

    source_ids = {s["id"] for s in journeys["sources"]}
    source_ids |= {s["id"] for s in pages.get("findings.json", {}).get("sources", [])}
    by_id = {j["id"]: j for j in journeys["journeys"]}
    for finding in pages.get("findings.json", {}).get("findings", []):
        name = f"finding '{finding['id']}'"
        if "journey" in finding:
            journey = by_id.get(finding["journey"])
            if journey is None or finding.get("step") not in {s["number"] for s in journey["steps"]}:
                raise PublicationError(f"{name}: links to a journey step that does not exist")
        if not finding["sources"] or not set(finding["sources"]) <= source_ids:
            raise PublicationError(f"{name}: needs sources that exist")


def build(registry, journeys, project, pages=None, preview=False):
    """Validate curated content and return {filename: data} for the web app."""
    statuses = {d["id"]: d["status"] for d in registry["datasets"]}
    require_cleared("project", project.get("datasets"), statuses)

    source_ids = {s["id"] for s in journeys["sources"]}
    for journey in journeys["journeys"]:
        name = f"journey '{journey['id']}'"
        require_cleared(name, journey.get("datasets"), statuses)
        node_steps = {n["id"]: n["step"] for n in journey["nodes"]}
        for node in journey["nodes"]:
            if node["label"] not in EVIDENCE_LABELS:
                raise PublicationError(f"{name}: unknown evidence label '{node['label']}'")
            if node["source"] not in source_ids:
                raise PublicationError(f"{name}: node '{node['id']}' has no source")
        for edge in journey["edges"]:
            ends = (edge["from"], edge["to"])
            if any(end not in node_steps for end in ends):
                raise PublicationError(f"{name}: edge '{edge['id']}' points at a missing node")
            if edge["step"] < max(node_steps[end] for end in ends):
                raise PublicationError(f"{name}: edge '{edge['id']}' appears before its nodes")
        for step in journey.get("steps", []):
            for node_id in [*step.get("focus", []), step.get("evidence")]:
                if node_id is not None and node_steps.get(node_id, float("inf")) > step["number"]:
                    raise PublicationError(f"{name}: step {step['number']} refers to '{node_id}' too early or not at all")

    pages = pages or {}
    check_pages(pages, journeys, statuses)
    pages = withhold(pages, statuses, preview)

    # Only neutral wording about held material leaves the registry.
    pending = [
        {"label": d["label"], "note": d["public_note"]}
        for d in registry["datasets"]
        if d["status"] != "cleared"
    ]
    return {
        "journeys.json": journeys,
        "project.json": project,
        "clearance.json": {"pending": pending},
        **pages,
    }


def load(name):
    with open(SOURCE_DIR / name, encoding="utf-8") as f:
        return json.load(f)


def main():
    try:
        pages = {name: load(name) for name in PAGE_FILES}
        files = build(load("datasets.json"), load("journeys.json"), load("project.json"), pages,
                      preview=os.environ.get("PREVIEW_HELD") == "1")
    except PublicationError as error:
        sys.exit(f"Export refused: {error}")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (OUTPUT_DIR / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {', '.join(files)} to {OUTPUT_DIR.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
