import os
import unittest
from unittest.mock import Mock, patch

import requests

import gemini_client
from persona.prompt_template import gpt_structure as prompts


def response(status=200, parts=None, headers=None):
    reply = Mock(status_code=status, headers=headers or {})
    reply.json.return_value = {"candidates": [{"content": {"parts": parts or []}}]}
    return reply


class GeminiTests(unittest.TestCase):
    def setUp(self):
        self.enter_patch(patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True))
        self.post = self.enter_patch(patch("gemini_client.requests.post"))
        self.sleep = self.enter_patch(patch("gemini_client.time.sleep"))
        self.post.return_value = response(parts=[{"text": "OK"}])

    def enter_patch(self, patcher):
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def test_selects_model_and_extracts_only_visible_text(self):
        os.environ["GEMINI_MODEL"] = "models/gemini-3.6-flash"
        self.post.return_value = response(parts=[
            {"thought": True, "text": "internal"},
            {"text": "Hello "},
            {"text": "Smallville"},
        ])
        self.assertEqual(prompts.ChatGPT_single_request("prompt"), "Hello Smallville")
        args, kwargs = self.post.call_args
        self.assertTrue(args[0].endswith("/gemini-3.6-flash:generateContent"))
        self.assertEqual(kwargs["headers"], {"x-goog-api-key": "test-key"})
        self.assertEqual(kwargs["timeout"], (5, 30))
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["json"]["generationConfig"]["thinkingConfig"],
                         {"thinkingLevel": "MINIMAL"})

    def test_missing_gemini_key_fails_before_network(self):
        del os.environ["GEMINI_API_KEY"]
        with self.assertRaisesRegex(gemini_client.GeminiError, "GEMINI_API_KEY"):
            prompts.ChatGPT_request("prompt")
        self.post.assert_not_called()

    def test_legacy_completion_settings(self):
        settings = {"engine": "text-davinci-003", "temperature": 0.1,
                    "max_tokens": 64, "top_p": 0.9, "stop": ["\n"]}
        self.assertEqual(prompts.GPT_request("prompt", settings), "OK")
        args, kwargs = self.post.call_args
        self.assertTrue(args[0].endswith("/gemini-3.5-flash-lite:generateContent"))
        config = kwargs["json"]["generationConfig"]
        self.assertEqual(config["temperature"], 0.1)
        self.assertEqual(config["maxOutputTokens"], 64)
        self.assertEqual(config["topP"], 0.9)
        self.assertEqual(config["stopSequences"], ["\n"])

    def test_format_retry_and_cleanup(self):
        self.post.side_effect = [
            response(parts=[{"text": "invalid format"}]),
            response(parts=[{"text": '{"output": "Smallville"}'}]),
        ]
        output = prompts.GPT4_safe_generate_response(
            "prompt", "example", "Return a town.",
            func_validate=lambda value, prompt: value == "Smallville",
            func_clean_up=lambda value, prompt: value.upper(),
        )
        self.assertEqual(output, "SMALLVILLE")
        self.assertEqual(self.post.call_count, 2)

    def test_empty_response_preserves_wrapper_fallback(self):
        self.post.return_value = response()
        output = prompts.ChatGPT_safe_generate_response_OLD(
            "prompt", repeat=2, fail_safe_response="fallback",
            func_validate=lambda value, prompt: False,
        )
        self.assertEqual(output, "fallback")
        self.assertEqual(self.post.call_count, 2)

    def test_rate_limit_with_short_retry_after(self):
        self.post.side_effect = [
            response(429, headers={"Retry-After": "4"}),
            self.post.return_value,
        ]
        self.assertEqual(prompts.ChatGPT_request("prompt"), "OK")
        self.sleep.assert_called_once_with(4)

    def test_quota_failure_stops_prompt_retries(self):
        for headers in ({}, {"Retry-After": "60"}):
            with self.subTest(headers=headers):
                self.post.reset_mock()
                self.post.return_value = response(429, headers=headers)
                with self.assertRaisesRegex(gemini_client.GeminiError, "HTTP 429"):
                    prompts.ChatGPT_safe_generate_response("prompt", "example", "")
                self.post.assert_called_once()
        self.sleep.assert_not_called()

    def test_transient_errors_have_one_retry_budget(self):
        self.post.return_value = response(503)
        with self.assertRaisesRegex(gemini_client.GeminiError, "HTTP 503"):
            prompts.GPT4_safe_generate_response("prompt", "example", "", repeat=5)
        self.assertEqual(self.post.call_count, 3)
        self.assertIn(unittest.mock.call(1), self.sleep.call_args_list)
        self.assertIn(unittest.mock.call(2), self.sleep.call_args_list)

    def test_permanent_error_is_not_retried(self):
        self.post.return_value = response(403)
        with self.assertRaisesRegex(gemini_client.GeminiError, "HTTP 403"):
            prompts.ChatGPT_request("prompt")
        self.post.assert_called_once()

    def test_timeout_does_not_repeat_or_expose_error_details(self):
        self.post.side_effect = requests.ReadTimeout("test-key")
        with self.assertRaises(gemini_client.GeminiError) as error:
            prompts.ChatGPT_request("prompt")
        self.assertNotIn("test-key", str(error.exception))
        self.post.assert_called_once()

    def test_embedding_requires_same_gemini_key_on_cache_miss(self):
        del os.environ["GEMINI_API_KEY"]
        with self.assertRaisesRegex(gemini_client.GeminiError, "GEMINI_API_KEY"):
            prompts.get_embedding("distinct key test")
        self.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
