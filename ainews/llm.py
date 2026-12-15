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


class LLM:
    def __init__(self, model: str, effort: str, client: Any | None = None):
        self.model = model
        self.effort = effort
        self.client = client or anthropic.Anthropic()

    def create(self, *, output_format: dict | None = None, max_tokens: int = 16000, **kwargs):
        """One Messages request with the project's defaults; logs usage."""
        output_config: dict = {"effort": self.effort}
        if output_format:
            output_config["format"] = output_format
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            output_config=output_config,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            **kwargs,
        )
        usage = response.usage
        server = getattr(usage, "server_tool_use", None)
        log.info(
            "Claude %s: stop=%s in=%s cache_read=%s out=%s searches=%s fetches=%s request=%s",
            response.model,
            response.stop_reason,
            usage.input_tokens,
            getattr(usage, "cache_read_input_tokens", None),
            usage.output_tokens,
            getattr(server, "web_search_requests", 0) if server else 0,
            getattr(server, "web_fetch_requests", 0) if server else 0,
            getattr(response, "_request_id", None),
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
