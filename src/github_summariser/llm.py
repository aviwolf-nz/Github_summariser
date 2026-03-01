from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Protocol

import httpx

logger = logging.getLogger("github_summariser.llm")


@dataclass
class LLMRepoSummary:
    summary: str
    technologies: list[str]
    structure: str


class LLMClient(Protocol):
    async def summarize_repo(self, repo_context: str) -> LLMRepoSummary:
        """Generate a structured repository summary."""


class OpenAICompatibleLLMClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        timeout: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    async def summarize_repo(self, repo_context: str) -> LLMRepoSummary:
        system_prompt = (
            "You are a senior software engineer. Analyze repository evidence and return JSON only."
        )
        user_prompt = (
            "Given the repository evidence below, output strict JSON with keys: "
            "summary (string), technologies (array of strings), structure (string). "
            "summary: 2-4 sentences, plain English. "
            "technologies: main languages/frameworks/tools only. "
            "structure: one concise paragraph about layout and modules.\n\n"
            f"Repository evidence:\n{repo_context}"
        )

        payload = {
            "model": self._model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post(
                f"{self._base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
            completion = response.json()
            usage = completion.get("usage") or {}
            if usage:
                logger.info(
                    "LLM usage model=%s prompt_tokens=%s completion_tokens=%s total_tokens=%s",
                    self._model,
                    usage.get("prompt_tokens"),
                    usage.get("completion_tokens"),
                    usage.get("total_tokens"),
                )

        content = completion["choices"][0]["message"]["content"]
        parsed = _parse_json_payload(content)

        summary = str(parsed.get("summary") or "").strip()
        technologies = parsed.get("technologies") or []
        structure = str(parsed.get("structure") or "").strip()

        if not summary:
            raise ValueError("LLM returned empty summary")
        if not isinstance(technologies, list):
            technologies = []
        technologies = [str(item).strip() for item in technologies if str(item).strip()]
        if not structure:
            raise ValueError("LLM returned empty structure")

        return LLMRepoSummary(
            summary=summary,
            technologies=technologies,
            structure=structure,
        )


def build_llm_client_from_env() -> OpenAICompatibleLLMClient:
    provider = os.getenv("LLM_PROVIDER", "openai").lower()

    api_key = (
        os.getenv("LLM_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or os.getenv("NEBIUS_API_KEY")
    )
    if not api_key:
        raise ValueError("Missing LLM API key. Set LLM_API_KEY, OPENAI_API_KEY, or NEBIUS_API_KEY.")

    if provider == "nebius":
        base_url = os.getenv("LLM_BASE_URL", "https://api.studio.nebius.com/v1")
        model = os.getenv("LLM_MODEL", "meta-llama/Meta-Llama-3.1-70B-Instruct")
    else:
        base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
        model = os.getenv("LLM_MODEL", "gpt-4o-mini")

    return OpenAICompatibleLLMClient(api_key=api_key, model=model, base_url=base_url)


def _parse_json_payload(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and start < end:
            return json.loads(text[start : end + 1])
        raise ValueError("LLM response is not valid JSON")
