"""Run one synthetic Gemini embedding request from a confirmed Free-tier project."""
import math
import os
from time import perf_counter
from unittest.mock import patch

import gemini_client
import gemini_embeddings


SYNTHETIC_TEXT = "A fictional robot labels a cardboard box with a blue star."


def main():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        print("FAIL: GEMINI_API_KEY is missing. HTTP attempts: 0.")
        return 1

    post = gemini_client.requests.post
    attempts = 0
    latency_ms = None

    def post_once(*args, **kwargs):
        nonlocal attempts, latency_ms
        if attempts:
            raise gemini_client.GeminiError("HTTP request limit reached during cache check.")
        attempts += 1
        started = perf_counter()
        try:
            return post(*args, **kwargs)
        finally:
            latency_ms = (perf_counter() - started) * 1000

    try:
        config = gemini_embeddings.embedding_config()
        gemini_embeddings._request_vector.cache_clear()
        with patch.object(gemini_client, "MAX_ATTEMPTS", 1), patch.object(
            gemini_client.requests, "post", post_once
        ):
            vector = gemini_embeddings.get_embedding(SYNTHETIC_TEXT)
            gemini_embeddings.validate_vector(vector)
            norm = math.hypot(*vector)
            cached = gemini_embeddings.get_embedding(SYNTHETIC_TEXT)
            if attempts != 1 or cached != vector:
                raise gemini_client.GeminiError("Cache check did not reuse the embedding.")
    except gemini_client.GeminiError as exc:
        # The production client emits sanitized errors. Redact the key defensively.
        detail = str(exc).replace(key, "[redacted]")
        print(f"FAIL: {detail} HTTP attempts: {attempts}.")
        if latency_ms is not None:
            print(f"HTTP attempt latency: {latency_ms:.1f} ms.")
        return 1

    print(f"PASS: Authentication, model availability, and response parsing ({config['model']}).")
    print(f"PASS: {len(vector)} finite values. L2 norm: {norm:.9f}.")
    print(f"PASS: HTTP latency {latency_ms:.1f} ms. HTTP attempts: {attempts}.")
    print("PASS: Identical lookup hit the cache with zero additional HTTP requests.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
