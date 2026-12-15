"""Thin wrapper around the Claude API."""

from __future__ import annotations

import json
import logging
from typing import Any

import anthropic

log = logging.getLogger(__name__)

# Server-side refusal fallback: if the model declines a request on policy grounds,
# the API re-runs it on Anthropic's recommended fallback model inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Errors that will not go away by skipping to the next story: abort the run.
FATAL_ERRORS = (
    anthropic.AuthenticationError,
    anthropic.PermissionDeniedError,
    anthropic.NotFoundError,
)


# USD per million tokens: base input, 5-minute cache write, cache read, output.
# Source: platform.claude.com/docs/en/about-claude/pricing (checked 2026-12-15).
PRICES = {
    "claude-opus-5-5": (4.00, 5.00, 0.20, 20.00),
    "claude-sonnet-5-5": (2.00, 2.50, 0.10, 10.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
}
# Models whose prices rise for long prompts: (threshold in tokens, prices above it).
# The prompt counts input, cache writes and cache reads. A response that ran several
# server-side tool rounds reports their tokens summed, so this tier test overestimates.
LONG_PROMPT_PRICES = {
    "claude-haiku-5-5": (100_000, (0.50, 0.625, 0.05, 2.50)),
}
SEARCH_PRICE = 10.00 / 1000  # web search, per search; web fetch costs tokens only


def estimate_cost(model: str, usage) -> float | None:
    """Estimated USD for one response, or None for a model without a known price."""
    price = next((p for name, p in PRICES.items() if model.startswith(name)), None)
    if price is None:
        return None
    prompt = (usage.input_tokens or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0) \
        + (getattr(usage, "cache_read_input_tokens", 0) or 0)
    long = next((t for name, t in LONG_PROMPT_PRICES.items() if model.startswith(name)), None)
    if long and prompt > long[0]:
        price = long[1]
    base, write, read, out = price
    server = getattr(usage, "server_tool_use", None)
    searches = (getattr(server, "web_search_requests", 0) or 0) if server else 0
    tokens = (
        base * (usage.input_tokens or 0)
        + write * (getattr(usage, "cache_creation_input_tokens", 0) or 0)
        + read * (getattr(usage, "cache_read_input_tokens", 0) or 0)
        + out * (usage.output_tokens or 0)
    )
    return tokens / 1_000_000 + searches * SEARCH_PRICE


class LLM:
    def __init__(self, model: str, effort: str, client: Any | None = None):
        self.model = model
        self.effort = effort
        self.client = client or anthropic.Anthropic()
        self.cost = 0.0  # estimated USD spent by this instance

    def create(self, *, output_format: dict | None = None, max_tokens: int = 16000, **kwargs):
        """One Messages request with the project's defaults; logs usage."""
        output_config: dict = {"effort": self.effort}
        if output_format:
            output_config["format"] = output_format
        # Streamed, then read whole: the SDK refuses non-streaming requests whose max_tokens could
        # take over 10 minutes, and long requests are safer streamed (idle connections drop).
        with self.client.beta.messages.stream(
            model=self.model,
            max_tokens=max_tokens,
            output_config=output_config,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            **kwargs,
        ) as stream:
            response = stream.get_final_message()
            request_id = getattr(stream, "request_id", None)
        usage = response.usage
        server = getattr(usage, "server_tool_use", None)
        cost = estimate_cost(response.model, usage)
        self.cost += cost or 0.0
        log.info(
            "Claude %s: stop=%s in=%s cache_write=%s cache_read=%s out=%s searches=%s fetches=%s "
            "cost=%s request=%s",
            response.model,
            response.stop_reason,
            usage.input_tokens,
            getattr(usage, "cache_creation_input_tokens", None),
            getattr(usage, "cache_read_input_tokens", None),
            usage.output_tokens,
            getattr(server, "web_search_requests", 0) if server else 0,
            getattr(server, "web_fetch_requests", 0) if server else 0,
            "?" if cost is None else f"${cost:.3f}",
            request_id or getattr(response, "_request_id", None),
        )
        return response

    def json_call(self, system: str, user: str, schema: dict, max_tokens: int = 16000) -> dict | None:
        """Send one request whose answer must match `schema`. Returns None if there is no usable answer."""
        response = self.create(
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format={"type": "json_schema", "schema": schema},
            max_tokens=max_tokens,
        )
        if not usable(response):
            return None
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            log.warning("Response had no text block")
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            log.warning("Response was not valid JSON; discarding")
            return None


def usable(response) -> bool:
    """False (and logged) when a response was declined or cut off."""
    if response.stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        log.warning("Request declined (%s)", getattr(details, "category", None))
        return False
    if response.stop_reason == "max_tokens":
        log.warning("Response truncated at max_tokens; discarding")
        return False
    return True
