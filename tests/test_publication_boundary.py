"""The web export and bundle check must keep restricted material out."""

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_bundle  # noqa: E402
import export_web_data  # noqa: E402

REGISTRY = export_web_data.load("datasets.json")
JOURNEYS = export_web_data.load("journeys.json")
PROJECT = export_web_data.load("project.json")


def test_curated_content_exports():
    files = export_web_data.build(REGISTRY, JOURNEYS, PROJECT)
    assert set(files) == {"journeys.json", "project.json", "clearance.json"}


@pytest.mark.parametrize("dataset", ["experiment-anthropic", "experiment-google", "experiment-openai", "unknown"])
def test_uncleared_dataset_is_refused(dataset):
    journeys = copy.deepcopy(JOURNEYS)
    journeys["journeys"][0]["datasets"].append(dataset)
    with pytest.raises(export_web_data.PublicationError):
        export_web_data.build(REGISTRY, journeys, PROJECT)


def test_missing_dataset_declaration_is_refused():
    project = copy.deepcopy(PROJECT)
    del project["datasets"]
    with pytest.raises(export_web_data.PublicationError):
        export_web_data.build(REGISTRY, JOURNEYS, project)


def test_registry_reasons_are_not_exported():
    exported = str(export_web_data.build(REGISTRY, JOURNEYS, PROJECT)["clearance.json"])
    assert check_bundle.scan_text(exported) == []
    assert "terms" not in exported


@pytest.mark.parametrize("text", [
    "Gemini said so",
    "https://vertexaisearch.cloud.google.com/x",
    "experiments/raw-data/pilot-01",
    "pilot-01-anthropic-Q4-rep1",
    r"C:\Users\someone\file",
    "sk-ant-api03-abcdefghijkl",
])
def test_banned_markers_are_caught(text):
    assert check_bundle.scan_text(text)


def test_copied_response_passage_is_caught_and_cleared_quotes_are_not():
    response = "This sentence stands in for a held model response and is long enough to sample."
    normalised = check_bundle.normalise(response)
    windows = {normalised[:check_bundle.WINDOW]}
    assert check_bundle.scan_text(f"<p>{response}</p>", windows)
    assert check_bundle.scan_text(f"<p>{response}</p>", windows, allowed=normalised) == []


def test_export_script_never_reads_experiments():
    source = Path(export_web_data.__file__).read_text(encoding="utf-8")
    assert '"experiments"' not in source


PAGES = {name: export_web_data.load(name) for name in export_web_data.PAGE_FILES}


def test_section_pages_export():
    files = export_web_data.build(REGISTRY, JOURNEYS, PROJECT, PAGES)
    assert set(export_web_data.PAGE_FILES) <= set(files)


@pytest.mark.parametrize("filename", export_web_data.PAGE_FILES)
def test_section_page_with_held_dataset_is_refused(filename):
    pages = copy.deepcopy(PAGES)
    pages[filename]["datasets"].append("experiment-anthropic")
    with pytest.raises(export_web_data.PublicationError):
        export_web_data.build(REGISTRY, JOURNEYS, PROJECT, pages)


def export(registry=REGISTRY, pages=PAGES, preview=False):
    return export_web_data.build(registry, JOURNEYS, PROJECT, pages, preview=preview)


def cleared_registry():
    registry = copy.deepcopy(REGISTRY)
    next(d for d in registry["datasets"] if d["id"] == "assessment-notes")["status"] = "cleared"
    return registry


def held_registry():
    registry = copy.deepcopy(REGISTRY)
    next(d for d in registry["datasets"] if d["id"] == "assessment-notes")["status"] = "held"
    return registry


def item(name, release):
    return {"id": name, "dataset": "assessment-notes", "release": release, "observed": "A held example."}


def pages_with_items(*items):
    pages = copy.deepcopy(PAGES)
    pages["lab.json"]["items"] = list(items)
    return pages


def test_release_withholds_unapproved_assessments():
    pages = pages_with_items(item("a", "held"))
    for finding in pages["findings.json"]["findings"]:
        if "ai_observation" in finding:
            finding["ai_observation"]["release"] = "held"
    files = export(cleared_registry(), pages)
    assert files["lab.json"]["items"] == []
    assert not any("ai_observation" in f for f in files["findings.json"]["findings"])


def test_release_needs_both_approval_and_a_cleared_dataset():
    pages = pages_with_items(item("a", "approved"), item("b", "held"))
    assert export(held_registry(), pages)["lab.json"]["items"] == []
    items = export(cleared_registry(), pages)["lab.json"]["items"]
    assert [i["id"] for i in items] == ["a"]


def test_current_decision_releases_the_status_assessment_only():
    files = export()
    assert [i["issue"] for i in files["lab.json"]["items"]] == ["Is GiveDirectly currently a GiveWell Top Charity?"]
    observed = [f["id"] for f in files["findings.json"]["findings"] if "ai_observation" in f]
    assert observed == ["positioning"]


def test_preview_is_marked_and_refused_by_the_bundle_check():
    files = export(pages=pages_with_items(item("a", "held")), preview=True)
    assert len(files["lab.json"]["items"]) == 1
    assert check_bundle.scan_text(str(files["lab.json"]))


def test_no_development_fixtures_remain():
    assert check_bundle.scan_text(str(PAGES)) == []


@pytest.mark.parametrize("field,value", [("step", 9), ("sources", []), ("sources", ["nope"])])
def test_finding_without_traceable_evidence_is_refused(field, value):
    pages = copy.deepcopy(PAGES)
    finding = next(f for f in pages["findings.json"]["findings"] if "journey" in f)
    finding[field] = value
    with pytest.raises(export_web_data.PublicationError):
        export_web_data.build(REGISTRY, JOURNEYS, PROJECT, pages)
