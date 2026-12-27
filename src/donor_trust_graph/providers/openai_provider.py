"""OpenAI provider: Responses API with the hosted web_search tool.

`max_tool_calls` caps all tool calls, which acts as a search cap because
web_search is the only tool declared. Annotations on each output text part are
preserved in `output_text_segments`.
"""

import os

from .base import BaseProvider
from ..citations import direct_citation

MAX_TOOL_CALLS = 5


class OpenAIProvider(BaseProvider):
    name = "openai"

    def _client(self):
        from openai import OpenAI

        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set in the environment (check .env).")
        return OpenAI(api_key=api_key)

    def query(self, question_text: str) -> dict:
        if self.dry_run:
            return self._dry_run_response(question_text)

        client = self._client()
        response = client.responses.create(
            model=self.model,
            input=question_text,
            tools=[{"type": "web_search"}],
            include=["web_search_call.action.sources"],
            reasoning={"effort": "low"},
            max_tool_calls=MAX_TOOL_CALLS,
        )
        return self._parse_response(response)

    def _parse_response(self, response) -> dict:
        output_items = getattr(response, "output", None) or []
        search_calls = [item for item in output_items if getattr(item, "type", None) == "web_search_call"]

        queries, sources = [], []
        for call in search_calls:
            action = getattr(call, "action", None)
            if action is not None:
                query = getattr(action, "query", None)
                if query:
                    queries.append(query)
                call_sources = getattr(action, "sources", None)
                if call_sources:
                    for s in call_sources:
                        url = s if isinstance(s, str) else getattr(s, "url", None)
                        if url:
                            sources.append(direct_citation(url))

        # Preserve each output_text part's own annotations alongside its
        # text, in response order -- response.output_text (used previously)
        # is a flattened convenience string that silently drops every
        # annotation, which is the only place OpenAI ties a specific span of
        # text to a specific cited URL.
        output_text_segments = []
        for item in output_items:
            if getattr(item, "type", None) != "message":
                continue
            for part in getattr(item, "content", None) or []:
                if getattr(part, "type", None) != "output_text":
                    continue
                part_annotations = []
                for a in (getattr(part, "annotations", None) or []):
                    part_annotations.append({
                        "type": getattr(a, "type", None),
                        "url": getattr(a, "url", None),
                        "title": getattr(a, "title", None),
                        "start_index": getattr(a, "start_index", None),
                        "end_index": getattr(a, "end_index", None),
                    })
                output_text_segments.append({"text": part.text, "annotations": part_annotations})

        native_response_raw = None
        if hasattr(response, "model_dump"):
            native_response_raw = response.model_dump(mode="json")

        raw_response_text = (
            "\n".join(seg["text"] for seg in output_text_segments)
            if output_text_segments
            else (getattr(response, "output_text", "") or "")
        )

        usage = getattr(response, "usage", None)
        return {
            "model_returned": getattr(response, "model", self.model),
            "raw_response_text": raw_response_text,
            "web_search_invoked": len(search_calls) > 0,
            "num_search_calls": len(search_calls),
            "search_queries_issued": queries,
            "search_result_sources": sources,
            "input_tokens": getattr(usage, "input_tokens", 0) if usage else 0,
            "output_tokens": getattr(usage, "output_tokens", 0) if usage else 0,
            "thinking_or_reasoning_setting": "low",
            "sampling_params": {},
            "native_response_raw": native_response_raw,
            "text_blocks": [],
            "grounding_chunks": [],
            "grounding_supports": [],
            "output_text_segments": output_text_segments,
        }
