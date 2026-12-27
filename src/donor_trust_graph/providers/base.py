"""Shared provider interface.

Every provider returns a plain dict with the same KEYS, so the runner and
the data-collection schema in docs/methodology.md don't need
to know which provider produced a given record. Same keys does not mean
same meaning: the four native-attribution fields below
(text_blocks / grounding_chunks / grounding_supports / output_text_segments)
are each populated by exactly one provider and left as an empty list by the
other two. They are NOT a unified cross-provider citation schema — each
provider models claim-to-citation attribution differently (Anthropic:
citations embedded per text block with their own cited_text excerpt;
Google: byte-offset segments referencing a shared, index-numbered chunk
list; OpenAI: char-offset annotations embedded per text segment) and
forcing them into one shape would misrepresent a real difference between
providers as if it were just a formatting inconsistency. See
docs/methodology.md
for the full schema and the reasoning for keeping these separate.

schema_version is set by runner.py when it assembles the full record (not
by the provider classes here) — see cost.py-equivalent versioning note
in runner.py for why.
"""

from abc import ABC, abstractmethod


class BaseProvider(ABC):
    name = "base"

    def __init__(self, model: str, dry_run: bool = False):
        self.model = model
        self.dry_run = dry_run

    @abstractmethod
    def query(self, question_text: str) -> dict:
        """Return a dict with at least: model_returned, raw_response_text,
        web_search_invoked, num_search_calls, search_queries_issued,
        search_result_sources, input_tokens, output_tokens,
        thinking_or_reasoning_setting, sampling_params, native_response_raw,
        text_blocks, grounding_chunks, grounding_supports,
        output_text_segments.

        In dry-run mode, no network call is made and token/cost fields are 0.
        """
        raise NotImplementedError

    def _dry_run_response(self, question_text: str) -> dict:
        preview = question_text[:80] + ("..." if len(question_text) > 80 else "")
        return {
            "model_returned": self.model,
            "raw_response_text": f"[DRY RUN] No API call was made. Would have asked {self.name}/{self.model}: {preview}",
            "web_search_invoked": False,
            "num_search_calls": 0,
            "search_queries_issued": [],
            "search_result_sources": [],
            "input_tokens": 0,
            "output_tokens": 0,
            "thinking_or_reasoning_setting": None,
            "sampling_params": {},
            "native_response_raw": None,
            "text_blocks": [],
            "grounding_chunks": [],
            "grounding_supports": [],
            "output_text_segments": [],
        }
