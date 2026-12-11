"""Groq Cloud transport: send only local evidence and consume the final JSON."""

import copy
import json
import logging
import math
from collections.abc import Sequence
from time import sleep

from groq import APIConnectionError, APIStatusError, APITimeoutError, Groq
from pydantic import ValidationError

from .models import ClaimReview, ProseDraft
from .provider import (
    OutputModel, ProviderAuthenticationFailure, ProviderFailure, ProviderRateLimited,
    ProviderTimeout, StructuredAnswerProvider,
)

logger = logging.getLogger(__name__)

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
REQUEST_TIMEOUT_SECONDS = 12.0
RETRY_DELAY_SECONDS = 0.5
# Free Groq plans limit tokens per minute separately for each model. When every
# configured model is limited, wait for the shortest advertised reset, bounded
# in total so a request stays within the browser's deadline.
MAX_TOTAL_RATE_LIMIT_WAIT_SECONDS = 30
DEFAULT_RATE_LIMIT_WAIT_SECONDS = 5


def rate_limit_delay(value: str | None) -> int | None:
    try:
        delay = float(value)
    except (ValueError, TypeError):
        return None
    return math.ceil(delay) if math.isfinite(delay) and 0 <= delay <= 86_400 else None


class GroqAnswerProvider(StructuredAnswerProvider):
    indexed_evidence = True

    def __init__(self, api_key: str, models: str | Sequence[str]):
        ordered = [models] if isinstance(models, str) else list(models)
        self.models = tuple(dict.fromkeys(ordered))
        if not self.models:
            raise ValueError("At least one Groq model is required.")
        self.model = self.models[0]
        # Disable the SDK's retries so rate waits and total attempts stay bounded.
        # groq 1.7 resources include /openai/v1 in their request paths.
        self.client = Groq(api_key=api_key, base_url=GROQ_BASE_URL.removesuffix("/openai/v1"),
                           timeout=REQUEST_TIMEOUT_SECONDS, max_retries=0)

    def alternate(self) -> "GroqAnswerProvider | None":
        """Return a view that starts from the next model, sharing this client."""
        if len(self.models) < 2:
            return None
        view = copy.copy(self)
        view.models = self.models[1:] + self.models[:1]
        view.model = view.models[0]
        return view

    def _request(self, instructions: str, payload: dict, output_model: type[OutputModel]) -> OutputModel:
        waited = 0
        while True:
            delays: list[int | None] = []
            failure: ProviderFailure | None = None
            for model in self.models:
                try:
                    return self._request_model(model, instructions, payload, output_model)
                except ProviderAuthenticationFailure:
                    raise
                except ProviderRateLimited as error:
                    delays.append(error.retry_after)
                except ProviderFailure as error:
                    failure = error
                    logger.warning("Groq model %s failed: %s", model, error.diagnostic)
            if not delays:
                raise failure
            known = [delay for delay in delays if delay is not None]
            delay = max(1, min(known) if known else DEFAULT_RATE_LIMIT_WAIT_SECONDS)
            if waited + delay > MAX_TOTAL_RATE_LIMIT_WAIT_SECONDS:
                if failure is not None:
                    raise failure
                raise ProviderRateLimited("provider_rate_or_quota_limit", retry_after=min(known) if known else None)
            logger.warning("All Groq models are rate limited; waiting %s seconds.", delay)
            sleep(delay)
            waited += delay

    def _request_model(self, model: str, instructions: str, payload: dict,
                       output_model: type[OutputModel]) -> OutputModel:
        schema = output_model.model_json_schema()
        json_instructions = f"{instructions}\nReturn JSON matching this schema: {json.dumps(schema)}"
        response_format = {"type": "json_schema", "json_schema": {
            "name": output_model.__name__, "strict": False, "schema": schema,
        }}
        for attempt in range(2):
            try:
                result = self.client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": instructions},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))},
                    ],
                    response_format=response_format,
                    reasoning_effort="low",
                    include_reasoning=False,
                    temperature=0,
                    max_completion_tokens={ClaimReview: 320, ProseDraft: 1100}.get(output_model, 900),
                )
            except APITimeoutError:
                raise ProviderTimeout("provider_request_timeout") from None
            except APIConnectionError:
                if attempt:
                    raise ProviderFailure("provider_connection_error") from None
            except APIStatusError as error:
                code = error.status_code
                if code in {401, 403}:
                    raise ProviderAuthenticationFailure("provider_access_denied") from None
                if code == 429:
                    # The caller tries the next model or waits; do not wait here.
                    delay = rate_limit_delay(error.response.headers.get("retry-after"))
                    raise ProviderRateLimited("provider_rate_or_quota_limit", retry_after=delay) from None
                if code == 404:
                    raise ProviderFailure("provider_model_unavailable") from None
                detail = error.body.get("error") if isinstance(error.body, dict) else None
                if (not attempt and code == 400 and isinstance(detail, dict) and
                        detail.get("code") == "json_validate_failed"):
                    # Groq's best-effort structured decoder can reject a draft.
                    # Retry once in JSON mode; the same local validator still runs.
                    response_format = {"type": "json_object"}
                    instructions = json_instructions
                    continue
                if attempt or code not in {408, 500, 502, 503, 504}:
                    raise ProviderFailure(f"provider_http_{code}") from None
            else:
                if not result.choices or not result.choices[0].message.content:
                    raise ProviderFailure("empty_model_response")
                choice = result.choices[0]
                if choice.finish_reason != "stop" or choice.message.tool_calls:
                    raise ProviderFailure("incomplete_model_response")
                try:
                    return output_model.model_validate_json(choice.message.content)
                except ValidationError:
                    if attempt:
                        raise ProviderFailure("invalid_model_response") from None
                    response_format = {"type": "json_object"}
                    instructions = json_instructions
                    continue
            sleep(RETRY_DELAY_SECONDS)
