"""Thin wrapper around the Claude API for JSON-structured calls."""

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

    def json_call(self, system: str, user: str, schema: dict, max_tokens: int = 16000) -> dict | None:
        """Send one request whose answer must match `schema`. Returns None if there is no usable answer."""
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": schema},
            },
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        usage = response.usage
        log.info(
            "Claude %s: stop=%s in=%s out=%s request=%s",
            response.model,
            response.stop_reason,
            usage.input_tokens,
            usage.output_tokens,
            getattr(response, "_request_id", None),
        )
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            log.warning("Request declined (%s)", getattr(details, "category", None))
            return None
        if response.stop_reason == "max_tokens":
            log.warning("Response truncated at max_tokens; discarding")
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
