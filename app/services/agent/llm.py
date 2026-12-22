"""LLM client for free tiers: Groq or Gemini, both through their OpenAI-compatible
Chat Completions endpoints, so the model can be swapped by one setting.

  Groq:   https://api.groq.com/openai/v1               (GROQ_API_KEY, e.g. openai/gpt-oss-120b)
  Gemini: https://generativelanguage.googleapis.com/v1beta/openai   (GEMINI_API_KEY, e.g. gemini-3.5-flash-lite)

LLM_PROVIDER=none (or no key) disables the LLM; the agent then uses the regex
parser and template replies, so the demo never depends on a rate limit.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx

from app.config import settings

log = logging.getLogger("campusloop.llm")

PROVIDERS = {
    "groq": ("https://api.groq.com/openai/v1", lambda: settings.groq_api_key, lambda: settings.groq_model),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", lambda: settings.gemini_api_key,
               lambda: settings.gemini_model),
}


class LLMUnavailable(Exception):
    pass


class LLM:
    def __init__(self, provider: str | None = None):
        self.provider = provider or settings.llm_provider
        cfg = PROVIDERS.get(self.provider)
        self.base, self.key, self.model = (cfg[0], cfg[1](), cfg[2]()) if cfg else ("", "", "")

    @property
    def available(self) -> bool:
        return bool(self.base and self.key)

    async def chat(self, messages: list[dict], tools: list[dict] | None = None, json_mode: bool = False,
                   temperature: float = 0.0, max_tokens: int = 2000) -> dict:
        """Returns the assistant message dict ({role, content, tool_calls?})."""
        if not self.available:
            raise LLMUnavailable("no LLM configured")
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": temperature,
                                "max_tokens": max_tokens}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.key}"}
        last = None
        for attempt in range(3):  # free tiers rate-limit per minute: back off on 429
            try:
                async with httpx.AsyncClient(timeout=settings.llm_timeout_s) as c:
                    r = await c.post(f"{self.base}/chat/completions", json=body, headers=headers)
                if r.status_code == 429:
                    wait = float(r.headers.get("retry-after", 2 ** attempt))
                    await asyncio.sleep(min(wait + 0.5, 10))  # Groq free tier asks for up to ~9s
                    last = r.text
                    continue
                r.raise_for_status()
                return r.json()["choices"][0]["message"]
            except httpx.HTTPError as e:
                last = str(e)
        raise LLMUnavailable(f"LLM call failed: {last}")

    async def json(self, system: str, user: str) -> dict:
        msg = await self.chat([{"role": "system", "content": system}, {"role": "user", "content": user}], json_mode=True)
        txt = msg.get("content") or "{}"
        txt = txt.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
        return json.loads(txt)


def tool_schema(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": required or []}}}
