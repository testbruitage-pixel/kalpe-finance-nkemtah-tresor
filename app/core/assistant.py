from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import httpx

from app import config

MAX_QUESTION = 1000
MAX_TURNS = 10
MAX_ROUNDS = 5
COOLDOWN_SECONDS = 600
_cooldown: dict[str, float] = {}


class AssistantUnavailable(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass
class Provider:
    name: str
    url: str
    key: str
    model: str
    extra: dict


def providers() -> list[Provider]:
    found = []
    if config.OPENAI_API_KEY:
        found.append(Provider("openai", "https://api.openai.com/v1/chat/completions", config.OPENAI_API_KEY,
                              config.OPENAI_MODEL, {}))
    if config.GEMINI_API_KEY:
        url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        for model in dict.fromkeys([config.GEMINI_MODEL, "gemini-2.5-flash", "gemini-3-flash-preview"]):
            effort = "none" if model.startswith("gemini-2.5") else "low"
            found.append(Provider("gemini", url, config.GEMINI_API_KEY, model, {"reasoning_effort": effort}))
    now = time.monotonic()
    return [p for p in found if _cooldown.get(p.name + p.model, 0) < now]


def build_messages(system: str, history: list[dict], question: str) -> list[dict]:
    messages = [{"role": "system", "content": system}]
    for turn in history[-MAX_TURNS:]:
        text = str(turn.get("text", ""))[:3000]
        if text:
            messages.append({"role": "assistant" if turn.get("role") == "assistant" else "user", "content": text})
    messages.append({"role": "user", "content": question})
    return messages


def stream_round(provider: Provider, messages: list[dict], tools: list[dict]) -> Iterator[tuple[str, object]]:
    body = {"model": provider.model, "messages": messages, "tools": tools, "stream": True,
            "temperature": 0.2, **provider.extra}
    calls: dict[int, dict] = {}
    with httpx.Client(timeout=httpx.Timeout(45, connect=10)) as client:
        with client.stream("POST", provider.url, json=body,
                           headers={"Authorization": f"Bearer {provider.key}"}) as r:
            if r.status_code != 200:
                raise AssistantUnavailable(f"{provider.name} {provider.model} : HTTP {r.status_code}", r.status_code)
            for line in r.iter_lines():
                if not line.startswith("data:") or line.strip() == "data: [DONE]":
                    continue
                choices = json.loads(line[5:]).get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                if delta.get("content"):
                    yield "delta", delta["content"]
                for part in delta.get("tool_calls") or []:
                    slot = calls.setdefault(part.get("index", len(calls)), {
                        "id": part.get("id") or f"appel_{len(calls)}", "type": "function",
                        "function": {"name": "", "arguments": ""}})
                    if part.get("extra_content"):
                        slot["extra_content"] = part["extra_content"]
                    fn = part.get("function") or {}
                    slot["function"]["name"] += fn.get("name") or ""
                    slot["function"]["arguments"] += fn.get("arguments") or ""
    if calls:
        yield "tool_calls", [calls[i] for i in sorted(calls)]


def converse(messages: list[dict], tools: list[dict], run_tool: Callable[[str, dict], dict],
             terminal: Callable[[list[tuple[str, dict]]], str | None] = lambda results: None
             ) -> Iterator[tuple[str, object]]:
    candidates = providers()
    if not candidates and not (config.OPENAI_API_KEY or config.GEMINI_API_KEY):
        raise AssistantUnavailable("Assistant non configuré : ajoutez OPENAI_API_KEY ou GEMINI_API_KEY dans .env.")
    errors = []
    for provider in candidates:
        produced = False
        spoke = False
        try:
            for _ in range(MAX_ROUNDS):
                tool_calls = None
                for kind, value in stream_round(provider, messages, tools):
                    produced = True
                    if kind == "delta":
                        spoke = True
                        yield "delta", value
                    else:
                        tool_calls = value
                if not tool_calls:
                    return
                messages.append({"role": "assistant", "content": None, "tool_calls": tool_calls})
                results = []
                for call in tool_calls:
                    name = call["function"]["name"]
                    try:
                        args = json.loads(call["function"]["arguments"] or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    yield "tool", name
                    result = run_tool(name, args)
                    results.append((name, result))
                    messages.append({"role": "tool", "tool_call_id": call["id"],
                                     "content": json.dumps(result, ensure_ascii=False, default=str)})
                closing = terminal(results)
                if closing is not None:
                    if not spoke:
                        yield "delta", closing
                    return
            return
        except (AssistantUnavailable, httpx.HTTPError) as exc:
            if produced:
                raise AssistantUnavailable("La réponse a été interrompue, réessayez.") from exc
            if getattr(exc, "status", None) in {401, 403, 429}:
                _cooldown[provider.name + provider.model] = time.monotonic() + COOLDOWN_SECONDS
            errors.append(str(exc))
    raise AssistantUnavailable("Assistant momentanément indisponible, réessayez dans un instant. "
                               f"({'; '.join(errors)})")
