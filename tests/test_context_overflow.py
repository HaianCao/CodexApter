"""A full context window must reach the CLI in the words that make it compact."""

import json
import unittest

from codexapter.retry_relay import _compactable_error

WORDS = "This model's maximum context length is 8192 tokens. However, you requested 9100 tokens."


def body(message, **extra):
    return json.dumps({"error": {"message": message, **extra}}).encode()


class ContextOverflowTests(unittest.TestCase):
    def test_messages_error_carries_the_token_claude_code_recognizes(self):
        error = json.loads(_compactable_error("messages", 400, body(WORDS)))["error"]
        self.assertEqual(error["message"], f"capability_rejected: prompt_too_long {WORDS}")

    def test_responses_error_carries_the_code_codex_recognizes(self):
        error = json.loads(_compactable_error("responses", 400, body(WORDS)))["error"]
        self.assertEqual((error["code"], error["message"]), ("context_length_exceeded", WORDS))

    def test_failed_stream_event_is_recognized(self):
        event = {"type": "response.failed", "response": {"error": {"code": "server_error", "message": WORDS}}}
        self.assertIsNotNone(_compactable_error("responses", None, json.dumps(event)))

    def test_other_failures_are_left_alone(self):
        for status, payload in (
            (429, body("too many tokens per minute")),
            (400, body("max_tokens 64000 exceeds the context window")),
            (400, body("temperature must be a number")),
            (400, body("prompt is too long: 9100 tokens > 8192 maximum")),
        ):
            self.assertIsNone(_compactable_error("messages", status, payload), payload)


if __name__ == "__main__":
    unittest.main()
