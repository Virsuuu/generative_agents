import os
import unittest
from unittest.mock import Mock, patch

import gemini_client
import gemini_embeddings
import gemini_usage


class UsageTests(unittest.TestCase):
    def setUp(self):
        cache = gemini_embeddings._request_vector
        cache.cache_clear()
        self.addCleanup(cache.cache_clear)
        self.usage = gemini_usage.GeminiUsage()
        for patcher in (
            patch.object(gemini_usage, "usage", self.usage),
            patch.dict(os.environ, {"GEMINI_API_KEY": "mock"}, clear=True),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_usage_tracks_models_steps_tokens_latency_and_cache(self):
        generation = Mock(status_code=200)
        generation.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
            "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 2,
                              "thoughtsTokenCount": 3, "totalTokenCount": 9},
        }
        embedding = Mock(status_code=200)
        embedding.json.return_value = {
            "embedding": {"values": [1.0] + [0.0] * 767},
            "usageMetadata": {"promptTokenCount": 3},
        }
        with patch("gemini_client.requests.post", side_effect=[generation, embedding]) as post:
            with patch("gemini_client.perf_counter", side_effect=[1.0, 1.25, 2.0, 2.5]):
                with self.usage.step("trial", 0):
                    self.assertEqual(gemini_client.gemini_generate("prompt"), "OK")
                    first = gemini_embeddings.get_embedding("memory")
                with self.usage.step("trial", 1):
                    self.assertEqual(gemini_embeddings.get_embedding("memory"), first)
        self.assertEqual(post.call_count, 2)
        text = self.usage.session[("generation", gemini_client.DEFAULT_MODEL)]
        self.assertEqual((text["attempts"], text["successes"], text["failures"]), (1, 1, 0))
        self.assertEqual((text["input_tokens"], text["output_tokens"], text["thought_tokens"],
                          text["total_tokens"], text["latency_seconds"]), (4, 2, 3, 9, 0.25))
        key = ("embedding", gemini_embeddings.DEFAULT_MODEL)
        self.assertEqual(self.usage.session[key]["input_tokens"], 3)
        self.assertEqual(self.usage.session[key]["latency_seconds"], 0.5)
        self.assertEqual(self.usage.steps[("trial", 0)][key]["cache_misses"], 1)
        self.assertEqual(self.usage.steps[("trial", 1)][key]["cache_hits"], 1)
        self.assertEqual(self.usage.steps[("trial", 1)][key]["attempts"], 0)

    def test_retry_uses_budget_and_next_retry_is_blocked_before_http(self):
        os.environ["GEMINI_GENERATION_SESSION_REQUESTS"] = "2"
        unavailable = Mock(status_code=503, headers={})
        with patch("gemini_client.requests.post", return_value=unavailable) as post, patch(
            "gemini_client.time.sleep"
        ):
            with self.assertRaisesRegex(gemini_client.GeminiError, "SESSION_REQUESTS"):
                gemini_client.gemini_generate("prompt")
        self.assertEqual(post.call_count, 2)
        row = self.usage.session[("generation", gemini_client.DEFAULT_MODEL)]
        self.assertEqual((row["attempts"], row["failures"], row["retries"], row["blocked"]),
                         (2, 2, 1, 1))

    def test_rolling_rate_waits_and_isolated_by_model(self):
        os.environ["GEMINI_EMBEDDING_RPM"] = "1"
        with patch("gemini_usage.monotonic", side_effect=[0, 59, 59, 60]), patch(
            "gemini_usage.sleep"
        ) as wait:
            self.usage.reserve("embedding", "first-model", retry=False)
            self.usage.reserve("embedding", "second-model", retry=False)
            self.usage.reserve("embedding", "first-model", retry=True)
        wait.assert_called_once_with(1)
        row = self.usage.session[("embedding", "first-model")]
        self.assertEqual((row["attempts"], row["retries"], row["blocked"], row["rpm_waits"]),
                         (2, 1, 0, 1))

    def test_hard_budget_takes_priority_over_rpm_wait(self):
        os.environ.update(GEMINI_GENERATION_RPM="1", GEMINI_GENERATION_SESSION_REQUESTS="1")
        with patch("gemini_usage.sleep") as wait:
            self.usage.reserve("generation", "model", retry=False)
            with self.assertRaisesRegex(gemini_usage.UsageLimitError, "SESSION_REQUESTS"):
                self.usage.reserve("generation", "model", retry=True)
        wait.assert_not_called()

    def test_zero_rpm_blocks_instead_of_waiting_forever(self):
        os.environ["GEMINI_GENERATION_RPM"] = "0"
        with patch("gemini_usage.sleep") as wait, patch("gemini_client.requests.post") as post:
            with self.assertRaisesRegex(gemini_client.GeminiError, "GENERATION_RPM"):
                gemini_client.gemini_generate("prompt")
        wait.assert_not_called()
        post.assert_not_called()

    def test_invalid_budget_fails_closed_before_request(self):
        os.environ["GEMINI_GENERATION_RPM"] = "bad"
        with patch("gemini_client.requests.post") as post:
            with self.assertRaisesRegex(gemini_client.GeminiError, "nonnegative integer"):
                gemini_client.gemini_generate("prompt")
        post.assert_not_called()

    def test_invalid_payload_counts_as_failed_attempt_and_retains_tokens(self):
        response = Mock(status_code=200)
        response.json.return_value = {"usageMetadata": {"promptTokenCount": 7}}
        with patch("gemini_client.requests.post", return_value=response):
            with self.assertRaises(gemini_client.GeminiResponseError):
                gemini_client.gemini_generate("prompt")
        row = self.usage.session[("generation", gemini_client.DEFAULT_MODEL)]
        self.assertEqual((row["attempts"], row["successes"], row["failures"], row["input_tokens"]),
                         (1, 0, 1, 7))


if __name__ == "__main__":
    unittest.main()
