import os
import re
import time
from time import perf_counter

import requests

import gemini_usage


BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_ATTEMPTS = 3
MAX_RETRY_DELAY = 30


class GeminiError(RuntimeError):
    """A configuration or request failure that prompt retries cannot fix."""


class GeminiResponseError(GeminiError):
    """A successful HTTP request that returned no usable text."""


def gemini_generate(prompt, temperature=0.7, max_tokens=2048, *,
                    top_p=None, stop=None):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GeminiError("Set GEMINI_API_KEY before requesting Gemini text.")

    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL).strip()
    if model.startswith("models/"):
        model = model[len("models/"):]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", model):
        raise GeminiError("GEMINI_MODEL must contain a Gemini model ID.")

    config = {"temperature": temperature, "maxOutputTokens": max_tokens}
    if model in (DEFAULT_MODEL, "gemini-3.6-flash"):
        config["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
    if top_p is not None:
        config["topP"] = top_p
    if stop:
        config["stopSequences"] = [stop] if isinstance(stop, str) else list(stop)

    return post_gemini(model, "generateContent", api_key, {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": config,
    }, operation="generation", parse=_parse_generation)


def _parse_generation(data):
    try:
        candidate = data["candidates"][0]
        if candidate.get("finishReason") == "MAX_TOKENS":
            raise GeminiResponseError("Gemini text was truncated at its output token limit")
        parts = candidate["content"]["parts"]
        result = "".join(
            part.get("text", "") for part in parts if not part.get("thought")
        ).strip()
    except (AttributeError, IndexError, KeyError, TypeError):
        raise GeminiResponseError("Gemini returned no usable candidate.") from None
    if not result:
        raise GeminiResponseError("Gemini returned an empty text response.")
    return result


def post_gemini(model, endpoint, api_key, payload, *, operation, parse):
    url = f"{BASE_URL}/models/{model}:{endpoint}"
    usage = gemini_usage.usage
    for attempt in range(MAX_ATTEMPTS):
        try:
            usage.reserve(operation, model, retry=attempt > 0)
        except gemini_usage.UsageLimitError as exc:
            raise GeminiError(str(exc)) from None

        started = perf_counter()
        try:
            response = requests.post(
                url,
                headers={"x-goog-api-key": api_key},
                json=payload,
                timeout=(5, 30),
                allow_redirects=False,
            )
        except requests.RequestException:
            usage.record(operation, model, failures=1)
            # The server may already have processed a request that timed out.
            raise GeminiError("Gemini request failed or timed out.") from None
        finally:
            usage.record(operation, model, latency_seconds=perf_counter() - started)

        status = response.status_code
        if status == 200:
            try:
                data = response.json()
            except ValueError:
                usage.record(operation, model, failures=1)
                raise GeminiError("Gemini returned invalid JSON.") from None
            usage.record_tokens(operation, model, data)
            try:
                result = parse(data)
            except GeminiError:
                usage.record(operation, model, failures=1)
                raise
            usage.record(operation, model, successes=1)
            return result

        usage.record(operation, model, failures=1)
        if status not in (429, 500, 502, 503, 504):
            raise GeminiError(f"Gemini {operation} failed (HTTP {status}).")

        retry_after = response.headers.get("Retry-After", "").strip()
        if re.fullmatch(r"[0-9]{1,9}", retry_after):
            delay = max(2 ** attempt, int(retry_after))
        elif status == 429 or retry_after:
            # Without a usable delay, a quota failure may last until reset.
            delay = MAX_RETRY_DELAY + 1
        else:
            delay = 2 ** attempt

        if attempt + 1 == MAX_ATTEMPTS or delay > MAX_RETRY_DELAY:
            if status == 429:
                raise GeminiError(f"Gemini {operation} quota or rate limit reached (HTTP 429).")
            raise GeminiError(f"Gemini is temporarily unavailable (HTTP {status}).")
        time.sleep(delay)
