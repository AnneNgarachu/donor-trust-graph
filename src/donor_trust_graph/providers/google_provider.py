"""Google provider: Gemini API with Grounding with Google Search.

The search tool offers no cap on searches per response. Citation links are
redirects, resolved with citations.resolve_citation_urls() while keeping the
original. `grounding_chunks` and `grounding_supports` are preserved in their
native shape. Check the API terms before storing or publishing outputs.
"""

import os

from .base import BaseProvider
from ..citations import resolve_citation_urls


class GoogleProvider(BaseProvider):
    name = "google"

    def _client(self):
        from google import genai

        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("GOOGLE_API_KEY is not set in the environment (check .env).")
        return genai.Client(api_key=api_key)

    def query(self, question_text: str) -> dict:
        if self.dry_run:
            return self._dry_run_response(question_text)

        from google.genai import types

        client = self._client()
        response = client.models.generate_content(
            model=self.model,
            contents=question_text,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())],
            ),
        )
        return self._parse_response(response)

    def _parse_response(self, response) -> dict:
        candidates = getattr(response, "candidates", None) or []
        candidate = candidates[0] if candidates else None
        grounding = getattr(candidate, "grounding_metadata", None) if candidate else None

        queries = list(getattr(grounding, "web_search_queries", None) or []) if grounding else []

        chunks = getattr(grounding, "grounding_chunks", None) if grounding else None
        redirect_uris = []
        grounding_chunks_out = []
        if chunks:
            for chunk in chunks:
                web = getattr(chunk, "web", None)
                uri = getattr(web, "uri", None) if web else None
                grounding_chunks_out.append({
                    "url": uri,
                    "title": getattr(web, "title", None) if web else None,
                    "domain": getattr(web, "domain", None) if web else None,
                })
                if uri:
                    redirect_uris.append(uri)

        # Resolve every redirect to its real destination. resolve_citation_urls()
        # never raises and never drops an entry — a failed resolution is kept,
        # with status="failed" and an error message, not discarded.
        sources = resolve_citation_urls(redirect_uris)

        # Preserve the native segment<->chunk-index mapping as-is (not
        # translated into Anthropic's or OpenAI's shape) -- grounding_chunk_
        # indices refer to positions in grounding_chunks_out above, exactly
        # as Gemini models the relationship.
        supports = getattr(grounding, "grounding_supports", None) if grounding else None
        grounding_supports_out = []
        for s in (supports or []):
            segment = getattr(s, "segment", None)
            grounding_supports_out.append({
                "segment_text": getattr(segment, "text", None) if segment else None,
                "segment_start_index": getattr(segment, "start_index", None) if segment else None,
                "segment_end_index": getattr(segment, "end_index", None) if segment else None,
                "segment_part_index": getattr(segment, "part_index", None) if segment else None,
                "grounding_chunk_indices": list(getattr(s, "grounding_chunk_indices", None) or []),
                "confidence_scores": list(getattr(s, "confidence_scores", None) or []),
            })

        native_response_raw = None
        if hasattr(response, "model_dump"):
            native_response_raw = response.model_dump(mode="json")

        usage = getattr(response, "usage_metadata", None)
        return {
            "model_returned": self.model,
            "raw_response_text": getattr(response, "text", "") or "",
            "web_search_invoked": bool(queries) or bool(sources),
            "num_search_calls": len(queries),
            "search_queries_issued": queries,
            "search_result_sources": sources,
            "input_tokens": getattr(usage, "prompt_token_count", 0) if usage else 0,
            "output_tokens": getattr(usage, "candidates_token_count", 0) if usage else 0,
            "thinking_or_reasoning_setting": None,
            "sampling_params": {},
            "native_response_raw": native_response_raw,
            "text_blocks": [],
            "grounding_chunks": grounding_chunks_out,
            "grounding_supports": grounding_supports_out,
            "output_text_segments": [],
        }
