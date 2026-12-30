"""One-shot local chat completions for a lead, workers and a separate reviewer."""

from __future__ import annotations

import re
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException

from . import brief, crew

_LIMIT = 1 << 20
_TIMEOUT = 60
_ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}")
_REFUSALS = {"content_filter", "refusal", "refused", "content_policy_violation"}


class EndpointError(RuntimeError):
    """The local service did not supply one complete text response."""


def _alias(model: str) -> str:
    if type(model) is not str or not _ALIAS.fullmatch(model):
        raise ValueError("Expected a short local model alias")
    return model


def _valid_text(value: object) -> bool:
    return (
        type(value) is str
        and len(value) <= _LIMIT
        and bool(value.strip())
        and "\x00" not in value
        and re.search(r"[\ud800-\udfff]", value) is None
    )


def _completion(status: int, raw: bytes) -> str:
    try:
        data = brief.parse(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise EndpointError("Invalid local response encoding or JSON") from None
    if not isinstance(data, dict):
        raise EndpointError("Invalid local response")
    error = data.get("error")
    if isinstance(error, dict) and any(
        isinstance(error.get(key), str) and error[key] in _REFUSALS
        for key in ("code", "type")
    ):
        raise crew.Refused()
    if status != 200 or error is not None:
        raise EndpointError("Local request was unsuccessful")
    choices = data.get("choices")
    if (
        not isinstance(choices, list)
        or len(choices) != 1
        or not isinstance(choices[0], dict)
    ):
        raise EndpointError("Expected one local completion")
    choice = choices[0]
    finish = choice.get("finish_reason")
    if isinstance(finish, str) and finish in _REFUSALS:
        raise crew.Refused()
    message = choice.get("message")
    if not isinstance(message, dict):
        raise EndpointError("Missing assistant message")
    content = message.get("content")
    if message.get("refusal") or (
        isinstance(content, list)
        and any(
            isinstance(part, dict) and part.get("type") == "refusal" for part in content
        )
    ):
        raise crew.Refused()
    if (
        finish != "stop"
        or message.get("role") != "assistant"
        or message.get("tool_calls")
        or message.get("function_call")
        or not _valid_text(content)
    ):
        raise EndpointError("Expected a complete assistant text response")
    return content


@dataclass(frozen=True)
class Endpoint:
    """Send each request once to an unauthenticated IPv4 loopback service."""

    port: int = 8080

    def __post_init__(self) -> None:
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("Expected a port from 1 to 65535")

    def ask(self, model: str, prompt: str) -> str:
        if not _valid_text(prompt):
            raise ValueError("Expected a nonempty, bounded prompt")
        body = brief.wire(
            {
                "model": _alias(model),
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                "n": 1,
            }
        ).encode("utf-8")
        if len(body) > _LIMIT:
            raise ValueError("Local request exceeds 1 MiB")

        # A fresh connection per call keeps simultaneous workers independent.
        connection = HTTPConnection("127.0.0.1", self.port, timeout=_TIMEOUT)
        try:
            connection.request(
                "POST",
                "/v1/chat/completions",
                body,
                {
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
            )
            with connection.getresponse() as response:
                status = response.status
                expected = response.length
                if (expected is not None and expected > _LIMIT) or 300 <= status < 400:
                    raise EndpointError("Unsupported local response")
                raw = response.read(_LIMIT + 1)
                if len(raw) > _LIMIT or (expected is not None and len(raw) != expected):
                    raise EndpointError("Oversized or incomplete local response")
        except (OSError, HTTPException, ValueError, OverflowError):
            raise EndpointError("Local chat connection failed") from None
        finally:
            connection.close()
        return _completion(status, raw)


def draft(
    endpoint: Endpoint, request: dict, lead: str, *, slots: int = 2, budget: int = 4096
) -> dict:
    """Request only task assignments. Preserve the operator's acceptance criteria."""
    crew.validate_limits(slots=slots, budget=budget)
    prompt = brief.lead_prompt(request, slots=slots, budget=budget)
    text = endpoint.ask(_alias(lead), prompt)
    try:
        proposal = brief.parse(text)
    except (ValueError, RecursionError):
        raise ValueError("Expected a single JSON plan") from None
    return brief.with_tasks(request, proposal, slots=slots, budget=budget)


def execute(
    endpoint: Endpoint,
    spec: dict,
    worker: str,
    reviewer: str,
    *,
    slots: int = 2,
    budget: int = 4096,
) -> dict:
    """Run an accepted plan with fresh, role-specific message histories."""
    if _alias(worker).casefold() == _alias(reviewer).casefold():
        raise ValueError("Choose a separate reviewer alias")

    def work(task, inputs):
        return endpoint.ask(worker, brief.worker_prompt(spec, task, inputs))

    def review(approved, outputs):
        text = endpoint.ask(reviewer, brief.review_prompt(approved, outputs))
        try:
            return brief.parse(text)
        except (ValueError, RecursionError):
            return {}  # The runner records an invalid verdict without repeating it.

    return crew.run(spec, work, review, slots=slots, budget=budget)
