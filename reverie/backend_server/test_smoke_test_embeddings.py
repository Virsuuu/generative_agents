import io
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import smoke_test_embeddings as smoke


class SmokeTestTests(unittest.TestCase):
    def setUp(self):
        cache = smoke.gemini_embeddings._request_vector
        cache.cache_clear()
        self.addCleanup(cache.cache_clear)

    def run_smoke(self, response, **environment):
        env = {
            "GEMINI_API_KEY": "mock-key-must-not-be-printed",
            "GEMINI_EMBEDDING_MODEL": "gemini-embedding-2",
            "GEMINI_EMBEDDING_DIMENSIONS": "768",
        }
        env.update(environment)
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), redirect_stdout(output), patch(
            "gemini_client.requests.post", return_value=response
        ) as post, patch("gemini_client.time.sleep") as sleep:
            code = smoke.main()
            sleep.assert_not_called()
        report = output.getvalue()
        self.assertNotIn(env["GEMINI_API_KEY"] or "mock-key-must-not-be-printed", report)
        return code, report, post

    def test_success_reports_normalization_latency_and_cache_with_one_post(self):
        response = Mock(status_code=200)
        response.json.return_value = {"embedding": {"values": [2.0] + [0.0] * 767}}
        code, report, post = self.run_smoke(response)
        self.assertEqual(code, 0)
        self.assertIn("768 finite values. L2 norm: 1.000000000", report)
        self.assertRegex(report, r"HTTP latency \d+\.\d ms")
        self.assertIn("zero additional HTTP requests", report)
        post.assert_called_once()
        self.assertTrue(post.call_args.args[0].endswith("gemini-embedding-2:embedContent"))
        self.assertEqual(post.call_args.kwargs["json"]["outputDimensionality"], 768)

    def test_missing_key_exits_before_dispatch(self):
        code, report, post = self.run_smoke(None, GEMINI_API_KEY="")
        self.assertEqual(code, 1)
        self.assertIn("FAIL: GEMINI_API_KEY is missing", report)
        post.assert_not_called()

    def test_retryable_errors_stop_after_one_post(self):
        for status in (429, 503):
            with self.subTest(status=status):
                code, report, post = self.run_smoke(
                    Mock(status_code=status, headers={"Retry-After": "1"})
                )
                self.assertEqual(code, 1)
                self.assertIn(f"HTTP {status}", report)
                self.assertIn("HTTP attempts: 1", report)
                post.assert_called_once()

    def test_invalid_responses_fail_without_a_second_post(self):
        for payload in ({}, {"embedding": {"values": [1.0]}},
                        {"embedding": {"values": [float("inf")] * 768}}):
            with self.subTest(payload_size=len(payload)):
                response = Mock(status_code=200)
                response.json.return_value = payload
                code, report, post = self.run_smoke(response)
                self.assertEqual(code, 1)
                self.assertIn("FAIL:", report)
                post.assert_called_once()

    def test_cache_miss_cannot_send_a_second_post(self):
        response = Mock(status_code=200)
        response.json.return_value = {"embedding": {"values": [1.0] + [0.0] * 767}}
        get_embedding = smoke.gemini_embeddings.get_embedding

        def bypass_cache(text):
            smoke.gemini_embeddings._request_vector.cache_clear()
            return get_embedding(text)

        with patch.object(smoke.gemini_embeddings, "get_embedding", bypass_cache):
            code, report, post = self.run_smoke(response)
        self.assertEqual(code, 1)
        self.assertIn("HTTP request limit reached", report)
        post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
