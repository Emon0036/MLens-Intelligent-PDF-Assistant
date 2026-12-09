"""Groq Cloud transport: send only local evidence and consume the final JSON."""

import json
import math
from time import sleep

from groq import APIConnectionError, APIStatusError, APITimeoutError, Groq
from pydantic import ValidationError

from .models import ClaimReview, ProseDraft
from .provider import (
    OutputModel, ProviderAuthenticationFailure, ProviderFailure, ProviderRateLimited,
    ProviderTimeout, StructuredAnswerProvider,
)

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
REQUEST_TIMEOUT_SECONDS = 12.0
RETRY_DELAY_SECONDS = 0.5
MAX_RATE_LIMIT_WAIT_SECONDS = 8


def rate_limit_delay(value: str | None) -> int | None:
    try:
        delay = float(value)
    except (ValueError, TypeError):
        return None
    return math.ceil(delay) if math.isfinite(delay) and 0 <= delay <= 86_400 else None


class GroqAnswerProvider(StructuredAnswerProvider):
    indexed_evidence = True

    def __init__(self, api_key: str, model: str):
        self.model = model
        # Disable the SDK's retries so rate waits and total attempts stay bounded.
        # groq 1.7 resources include /openai/v1 in their request paths.
        self.client = Groq(api_key=api_key, base_url=GROQ_BASE_URL.removesuffix("/openai/v1"),
                           timeout=REQUEST_TIMEOUT_SECONDS, max_retries=0)

    def _request(self, instructions: str, payload: dict, output_model: type[OutputModel]) -> OutputModel:
        schema = output_model.model_json_schema()
        json_instructions = f"{instructions}\nReturn JSON matching this schema: {json.dumps(schema)}"
        response_format = {"type": "json_schema", "json_schema": {
            "name": output_model.__name__, "strict": False, "schema": schema,
        }}
        for attempt in range(2):
            try:
                result = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": instructions},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))},
                    ],
                    response_format=response_format,
                    reasoning_effort="low",
                    include_reasoning=False,
                    temperature=0,
                    max_completion_tokens={ClaimReview: 320, ProseDraft: 750}.get(output_model, 900),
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
                    delay = rate_limit_delay(error.response.headers.get("retry-after"))
                    if not attempt and delay is not None and delay <= MAX_RATE_LIMIT_WAIT_SECONDS:
                        sleep(max(1, delay))
                        continue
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
