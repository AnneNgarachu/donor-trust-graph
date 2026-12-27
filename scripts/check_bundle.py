"""Fail the build if restricted material appears in the web app.

Scans web/src, web/public and web/dist for:
  * markers of excluded or internal material (provider names, raw-data paths,
    key-like strings, local paths, run identifiers);
  * any 60-character passage copied from a held AI response.

The passage check reads only the held (not excluded) raw responses. Excluded
provider material is deliberately not opened; markers cover it instead.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
SCANNED = ("src", "public", "dist")
TEXT_SUFFIXES = {".astro", ".tsx", ".ts", ".jsx", ".js", ".mjs", ".json", ".css", ".html", ".svg", ".txt", ".md", ".map"}
HELD_RAW_GLOB = "experiments/raw-data/*/pilot-01-anthropic-*.json"
WINDOW = 60

# Case-insensitive. These never belong in a published page.
BANNED_TEXT = {
    "excluded provider": r"gemini|vertexaisearch|grounding-api-redirect|grounding_(chunks|supports)",
    "raw experiment data": r"experiments/(raw-data|analysis)|native_response_raw|encrypted_index",
    "run identifier": r"pilot-01-(anthropic|google|openai)",
    "local path": r"[a-z]:\\+users\\|/c/users/",
    "development fixture": r"development[ -]fixture|example cash fund",
    "private preview data": r"private preview",
}
# Case-sensitive key shapes, to avoid matching ordinary words.
BANNED_KEYS = r"sk-ant-[A-Za-z0-9_-]{8,}|AIza[A-Za-z0-9_-]{20,}|sk-(proj-)?[A-Za-z0-9]{24,}"


def normalise(text):
    return re.sub(r"\s+", " ", re.sub(r"[*#_|>`]", "", text)).strip().lower()


def held_windows(root=ROOT):
    """Every WINDOW-length passage of the held responses, sampled every 20 characters."""
    windows = set()
    for path in root.glob(HELD_RAW_GLOB):
        text = normalise(json.loads(path.read_text(encoding="utf-8")).get("raw_response_text", ""))
        windows.update(text[i:i + WINDOW] for i in range(0, max(len(text) - WINDOW, 0), 20))
    return windows


def scan_text(text, windows=frozenset(), allowed=""):
    """Return a list of problems found in one file's text.

    `allowed` is curated, cleared text: a passage also found there (for example
    a paper quotation that a response repeated) is not a leak.
    """
    problems = [name for name, pattern in BANNED_TEXT.items() if re.search(pattern, text, re.I)]
    if re.search(BANNED_KEYS, text):
        problems.append("key-like string")
    if windows:
        flat = normalise(text)
        for i in range(max(len(flat) - WINDOW + 1, 0)):
            passage = flat[i:i + WINDOW]
            if passage in windows and passage not in allowed:
                problems.append(f"copied response passage: {passage!r}")
                break
    return problems


def held_texts(root=ROOT):
    """Unapproved assessment sentences, which must not appear in the web app."""
    source = root / "data" / "publication"
    registry = json.loads((source / "datasets.json").read_text(encoding="utf-8"))
    cleared = {d["id"] for d in registry["datasets"] if d["status"] == "cleared"}
    lab = json.loads((source / "lab.json").read_text(encoding="utf-8"))
    findings = json.loads((source / "findings.json").read_text(encoding="utf-8"))
    held = lambda e: not (e.get("release") == "approved" and e.get("dataset") in cleared)
    texts = [i["observed"] for i in lab["items"] if held(i)]
    texts += [f["ai_observation"]["text"] for f in findings["findings"]
              if "ai_observation" in f and held(f["ai_observation"])]
    return [normalise(t)[:WINDOW] for t in texts]


def main():
    held = held_texts()
    windows = held_windows()
    allowed = normalise(" ".join(
        p.read_text(encoding="utf-8") for p in (ROOT / "data" / "publication").glob("*.json")
    ).replace('"', " "))
    failures, count = [], 0
    for folder in SCANNED:
        for path in (WEB / folder).rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() not in TEXT_SUFFIXES:
                if path.suffix.lower() not in {".woff", ".woff2", ".png", ".jpg", ".ico", ".webp"}:
                    failures.append(f"{path.relative_to(ROOT)}: unexpected file type")
                continue
            count += 1
            text = path.read_text(encoding="utf-8", errors="ignore")
            problems = scan_text(text, windows, allowed)
            if any(passage in normalise(text) for passage in held):
                problems.append("unapproved assessment")
            for problem in problems:
                failures.append(f"{path.relative_to(ROOT)}: {problem}")
    if failures:
        sys.exit("Publication boundary check FAILED:\n  " + "\n  ".join(failures))
    print(f"Publication boundary check passed: {count} files, {len(windows)} held passages compared.")


if __name__ == "__main__":
    main()
