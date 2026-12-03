"""Gemini Developer API embeddings and versioned Smallville memory stores."""
import json
import math
import os
from functools import lru_cache

from gemini_client import GeminiError, post_gemini
import gemini_usage


DEFAULT_MODEL = "gemini-embedding-2"
DEFAULT_DIMENSIONS = 768
TASKS = {
    DEFAULT_MODEL: {
        "document": "title: none | text: {content}",
        "query": "task: search result | query: {content}",
    },
    "gemini-embedding-001": {
        "document": "RETRIEVAL_DOCUMENT",
        "query": "RETRIEVAL_QUERY",
    },
}
EMPTY_TEXT = "this is blank"


class EmbeddingError(GeminiError):
    """An embedding or memory store is incompatible with the active configuration."""


def embedding_config():
    model = os.environ.get("GEMINI_EMBEDDING_MODEL", DEFAULT_MODEL).strip()
    if model.startswith("models/"):
        model = model[len("models/"):]
    if model not in TASKS:
        raise EmbeddingError("GEMINI_EMBEDDING_MODEL must be gemini-embedding-2 or gemini-embedding-001.")
    try:
        dimensions = int(os.environ.get("GEMINI_EMBEDDING_DIMENSIONS", str(DEFAULT_DIMENSIONS)))
    except ValueError:
        dimensions = 0
    if not 128 <= dimensions <= 3072:
        raise EmbeddingError("GEMINI_EMBEDDING_DIMENSIONS must be an integer from 128 to 3072.")
    return {
        "provider": "google-gemini-developer-api",
        "model": model,
        "dimensions": dimensions,
        "normalization": "client-l2",
        "task": {
            "mode": "text-prefix" if model == DEFAULT_MODEL else "taskType",
            **TASKS[model],
        },
        "preprocessing": {
            "newlines": "replace CRLF, CR and LF with spaces",
            "strip": True,
            "empty_text": EMPTY_TEXT,
        },
    }


def _vector_norm(vector, dimensions):
    if not isinstance(vector, list) or len(vector) != dimensions:
        raise EmbeddingError(f"Expected a {dimensions}-dimensional embedding.")
    try:
        finite = all(type(value) in (int, float) and math.isfinite(value) for value in vector)
        norm = math.hypot(*vector) if finite else math.nan
    except OverflowError:
        norm = math.nan
    if not math.isfinite(norm) or norm == 0:
        raise EmbeddingError("Embedding must contain finite real numbers and have nonzero norm.")
    return norm


def validate_vector(vector):
    if not math.isclose(_vector_norm(vector, embedding_config()["dimensions"]), 1.0, rel_tol=1e-4):
        raise EmbeddingError("Expected a unit-length (L2-normalized) embedding.")


def _preprocess(text):
    return text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").strip() or EMPTY_TEXT


@lru_cache(maxsize=256)
def _request_vector(model, dimensions, role, text):
    gemini_usage.usage.record("embedding", model, cache_misses=1)
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise EmbeddingError("Set GEMINI_API_KEY before requesting Gemini embeddings.")

    task = TASKS[model][role]
    payload = {"model": f"models/{model}", "outputDimensionality": dimensions}
    if model == DEFAULT_MODEL:
        text = task.format(content=text)
    else:
        payload["taskType"] = task
    payload["content"] = {"parts": [{"text": text}]}
    return post_gemini(model, "embedContent", api_key, payload, operation="embedding",
                       parse=lambda result: _parse_embedding(result, dimensions))


def _parse_embedding(result, dimensions):
    try:
        vector = result["embedding"]["values"]
    except (KeyError, TypeError):
        raise EmbeddingError("Gemini returned no embedding values.") from None
    norm = _vector_norm(vector, dimensions)
    return tuple(value / norm for value in vector)


def get_embedding(text, model=None, *, role="document"):
    config = embedding_config()
    if model is not None and model not in (config["model"], f'models/{config["model"]}'):
        raise EmbeddingError("Requested model differs from GEMINI_EMBEDDING_MODEL.")
    if role not in ("document", "query"):
        raise EmbeddingError("Embedding role must be document or query.")
    misses_before = _request_vector.cache_info().misses
    vector = _request_vector(config["model"], config["dimensions"], role, _preprocess(text))
    if _request_vector.cache_info().misses == misses_before:
        gemini_usage.usage.record("embedding", config["model"], cache_hits=1)
    return list(vector)


def embed_texts(texts):
    # Migration embeds documents only and processes one text per standard request.
    unique = {_preprocess(text): None for text in texts}
    for text in unique:
        unique[text] = get_embedding(text)
    return [unique[_preprocess(text)].copy() for text in texts]


def read_store(path, *, migration=False):
    with open(path, encoding="utf-8") as infile:
        data = json.load(infile)
    if not isinstance(data, dict):
        raise EmbeddingError(f"{path}: expected an embedding object.")
    if type(data.get("format_version")) is int:
        vectors = data.get("vectors")
        if data["format_version"] != 1 or not isinstance(vectors, dict):
            raise EmbeddingError(f"{path}: unsupported embedding file format.")
        if data.get("config") != embedding_config() and not migration:
            raise EmbeddingError(f"{path}: incompatible embedding configuration. Migrate to a fresh copy.")
    else:
        vectors = data
        if vectors and not migration:
            raise EmbeddingError(f"{path}: untagged legacy embeddings. Migrate to a fresh copy.")
    if not migration:
        for key, vector in vectors.items():
            try:
                validate_vector(vector)
            except EmbeddingError as exc:
                raise EmbeddingError(f"{path}: invalid vector for {key!r}. {exc}") from exc
    return vectors


def write_store(path, vectors):
    for vector in vectors.values():
        validate_vector(vector)
    with open(path, "w", encoding="utf-8") as outfile:
        json.dump({"format_version": 1, "config": embedding_config(), "vectors": vectors},
                  outfile, allow_nan=False)
