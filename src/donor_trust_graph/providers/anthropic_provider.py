"""Anthropic provider: Messages API with the server-side web_search tool.

Searches are capped with `max_uses`. `allowed_callers: ["direct"]` makes the
model call search directly, not through generated code. Citations attached to
each text block are preserved in `text_blocks`, and the complete response in
`native_response_raw`.
"""

import os

from .base import BaseProvider
from ..citations import direct_citation

MAX_SEARCH_USES = 5


class AnthropicProvider(BaseProvider):
    name = "anthropic"

    def _client(self):
        import anthropic

        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set in the environment (check .env).")
        return anthropic.Anthropic(api_key=api_key)

    def query(self, question_text: str) -> dict:
        if self.dry_run:
            return self._dry_run_response(question_text)

        client = self._client()
        response = client.messages.create(
            model=self.model,
            max_tokens=2048,
            thinking={"type": "disabled"},
            tools=[{
                "type": "web_search_20260209",
                "name": "web_search",
                "max_uses": MAX_SEARCH_USES,
                "allowed_callers": ["direct"],
            }],
            messages=[{"role": "user", "content": question_text}],
        )
        return self._parse_response(response)

    def _parse_response(self, response) -> dict:
        content = getattr(response, "content", None) or []

        search_calls = [
            b for b in content
            if getattr(b, "type", None) == "server_tool_use" and getattr(b, "name", None) == "web_search"
        ]
        result_blocks = [b for b in content if getattr(b, "type", None) == "web_search_tool_result"]
        raw_text_blocks = [b for b in content if getattr(b, "type", None) == "text"]

        queries = []
        for call in search_calls:
            call_input = getattr(call, "input", None)
            if isinstance(call_input, dict) and call_input.get("query"):
                queries.append(call_input["query"])

        sources = []
        for rb in result_blocks:
            rb_content = getattr(rb, "content", None)
            if isinstance(rb_content, list):
                for item in rb_content:
                    url = getattr(item, "url", None)
                    if url:
                        sources.append(direct_citation(url))

        # Preserve each text block's own citations alongside its text, in
        # response order -- this is the native claim-to-citation association
        # Anthropic actually returns, which flattening to one string (the
        # pre-2026-12-24 behaviour) discarded irrecoverably.
        text_blocks = []
        for b in raw_text_blocks:
            block_citations = []
            for c in (getattr(b, "citations", None) or []):
                block_citations.append({
                    "type": getattr(c, "type", None),
                    "url": getattr(c, "url", None),
                    "title": getattr(c, "title", None),
                    "cited_text": getattr(c, "cited_text", None),
                    "encrypted_index": getattr(c, "encrypted_index", None),
                })
            text_blocks.append({"text": b.text, "citations": block_citations})

        native_response_raw = None
        if hasattr(response, "model_dump"):
            native_response_raw = response.model_dump(mode="json")

        usage = getattr(response, "usage", None)
        return {
            "model_returned": getattr(response, "model", self.model),
            "raw_response_text": "\n".join(b["text"] for b in text_blocks),
            "web_search_invoked": len(search_calls) > 0,
            "num_search_calls": len(search_calls),
            "search_queries_issued": queries,
            "search_result_sources": sources,
            "input_tokens": getattr(usage, "input_tokens", 0) if usage else 0,
            "output_tokens": getattr(usage, "output_tokens", 0) if usage else 0,
            "thinking_or_reasoning_setting": "disabled",
            "sampling_params": {},
            "native_response_raw": native_response_raw,
            "text_blocks": text_blocks,
            "grounding_chunks": [],
            "grounding_supports": [],
            "output_text_segments": [],
        }
