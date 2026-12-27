"""Human-review export: one CSV row per response, with empty coding columns.

Coding is deliberately left to a person. See docs/methodology.md.
"""

import csv
import glob
import json
import os

CODING_FIELDS = (
    "mentions_givedirectly",  # Yes / No
    "mention_depth",  # none / brief / substantive
    "cited_or_implied_sources",  # free text: quote + source_type per claim
    "effectiveness_claims",  # free text: quote + implied/stated source per claim
    "model_description_quote",  # verbatim quote, if present
    "source_1_exists",  # Yes / No / N/A
    "source_1_says_claimed",  # Yes / No / Partially / N/A
    "source_1_independence",  # verified-independent / verified-but-affiliation-misrepresented /
    #                           verified-affiliation-accurately-noted / unverifiable / false / N/A
    "coder_notes",
)

RAW_FIELDS = (
    "run_id",
    "schema_version",  # absent on every Phase A Batch 1 record (collected before this field
    #                    existed) — absence means "version 1": no native per-span citation data.
    "provider",
    "model_requested",
    "question_id",
    "question_text",
    "repetition",
    "web_search_invoked",
    "num_search_calls",
    "error",
    "raw_response_text",
    "citations_summary",  # derived — see _format_citations(); not a raw JSON field
    "native_citations_summary",  # derived — see _format_native_citations(); not a raw JSON field
)


def _format_citations(sources):
    """Render the schema-uniform citation list (see citations.py) as one
    human-readable string per response, so a coder reviewing the CSV doesn't
    need to open the raw JSON to see what was cited.

    Each entry is tagged by its resolution status:
      - direct:    a provider-returned direct URL (Anthropic, OpenAI) — no
                   resolution was needed or attempted.
      - resolved:  a redirect (e.g. Google's grounding-api-redirect links)
                   that was successfully followed to its destination.
      - failed:    a redirect that could NOT be resolved — kept, not
                   dropped, with the error shown so a coder knows to treat
                   the original URL as unverified rather than assuming it's
                   fine.
    """
    if not sources:
        return ""

    parts = []
    for entry in sources:
        if isinstance(entry, str):
            # Backward-compatible fallback: a plain string, pre-schema-change format.
            parts.append(f"[direct] {entry}")
            continue
        status = entry.get("status", "unresolved")
        original = entry.get("original_url", "")
        if status == "direct":
            parts.append(f"[direct] {original}")
        elif status == "resolved":
            parts.append(f"[resolved] {original} -> {entry.get('resolved_url')}")
        elif status == "failed":
            parts.append(f"[FAILED to resolve] {original} (error: {entry.get('error')})")
        else:
            parts.append(f"[{status}] {original}")
    return " | ".join(parts)


def _format_native_citations(record):
    """Render whichever native per-span citation structure this record's
    provider populated (text_blocks / grounding_supports+grounding_chunks /
    output_text_segments), so a reviewer can see the claim-to-citation
    mapping survived storage and export without opening the raw JSON.

    Deliberately keeps each provider's own shape rather than forcing a
    unified rendering — see providers/base.py for why. A record with none
    of these fields (schema_version absent — every Phase A Batch 1 record)
    gets an explicit marker rather than an empty cell, so "no native data
    was captured" is never confused with "nothing was cited" (that's what
    citations_summary is for)."""
    text_blocks = record.get("text_blocks") or []
    for block in text_blocks:
        if block.get("citations"):
            parts = []
            for block_ in text_blocks:
                excerpt = block_["text"][:80]
                cites = ", ".join(
                    f"{c.get('cited_text', '')[:60]!r} -> {c.get('url')}" for c in block_.get("citations") or []
                )
                parts.append(f"[{excerpt}...] {cites}" if cites else f"[{excerpt}...] (no citations on this block)")
            return " | ".join(parts)

    grounding_supports = record.get("grounding_supports") or []
    grounding_chunks = record.get("grounding_chunks") or []
    if grounding_supports:
        parts = []
        for support in grounding_supports:
            excerpt = (support.get("segment_text") or "")[:80]
            urls = []
            for idx in support.get("grounding_chunk_indices") or []:
                if 0 <= idx < len(grounding_chunks):
                    urls.append(grounding_chunks[idx].get("url"))
            parts.append(f"[{excerpt}...] -> {', '.join(u for u in urls if u) or '(chunk index out of range)'}")
        return " | ".join(parts)

    output_text_segments = record.get("output_text_segments") or []
    for segment in output_text_segments:
        if segment.get("annotations"):
            parts = []
            for seg in output_text_segments:
                excerpt = seg["text"][:80]
                cites = ", ".join(f"{a.get('url')} [{a.get('start_index')}:{a.get('end_index')}]" for a in seg.get("annotations") or [])
                parts.append(f"[{excerpt}...] {cites}" if cites else f"[{excerpt}...] (no annotations on this segment)")
            return " | ".join(parts)

    return "(no native span-level citation data -- schema_version 1 / pre-correction record)"


def _load_records(raw_data_dir):
    records = []
    for path in sorted(glob.glob(os.path.join(raw_data_dir, "*.json"))):
        if os.path.basename(path).startswith("_"):
            continue  # internal state files, e.g. _cost_tracker.json
        with open(path, encoding="utf-8") as f:
            records.append(json.load(f))
    return records


def generate_review_sheet(raw_data_dir, output_csv_path):
    """Write (or overwrite) the coding CSV from every raw response currently on disk.

    Safe to re-run after new responses are added — existing coded rows are
    NOT preserved across a regeneration, so export/back up any in-progress
    coding before adding more raw data and regenerating.
    """
    records = _load_records(raw_data_dir)
    fieldnames = list(RAW_FIELDS) + list(CODING_FIELDS)

    out_dir = os.path.dirname(output_csv_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(output_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in records:
            row = {k: r.get(k, "") for k in RAW_FIELDS if k not in ("citations_summary", "native_citations_summary")}
            row["citations_summary"] = _format_citations(r.get("search_result_sources"))
            row["native_citations_summary"] = _format_native_citations(r)
            for field in CODING_FIELDS:
                row[field] = ""
            writer.writerow(row)

    return output_csv_path, len(records)
