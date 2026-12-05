"""A deterministic stand-in for the LLM: it "decides" to call tools from a fixed script.

This lets tests act as a manipulated or misbehaving model (for example one that obeys injected
text and calls ``create_order``) and prove the guardrails hold, with no API key or network.
"""

from __future__ import annotations

from typing import Any

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types


class ScriptedLlm(BaseLlm):
    model: str = "scripted"
    # each item: a tool name, or (tool name, args dict)
    script: list[Any] = []
    final_text: str = "done"
    offered_tools: list[list[str]] = []  # tool names offered on each model call

    async def generate_content_async(self, llm_request, stream: bool = False):
        offered = [
            d.name
            for t in (llm_request.config.tools or [])
            for d in (getattr(t, "function_declarations", None) or [])
        ]
        self.offered_tools.append(offered)

        # How many tool calls has the model made since the last real user message?
        made = 0
        for content in reversed(llm_request.contents):
            parts = content.parts or []
            if content.role == "user" and any(p.text for p in parts):
                break
            if content.role == "model":
                made += sum(1 for p in parts if p.function_call)

        if made < len(self.script):
            item = self.script[made]
            name, args = (item, {}) if isinstance(item, str) else item
            part = types.Part(function_call=types.FunctionCall(name=name, args=args))
        else:
            part = types.Part(text=self.final_text)
        yield LlmResponse(content=types.Content(role="model", parts=[part]))
