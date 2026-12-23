import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from expenses.ai import Classifier, ModelError, validate

DATA = {"items": ["Sandwich"], "description": "Work lunch"}
ANSWER = {"kinds": ["meal"], "client_meal": False, "client_name": "", "purpose": "business"}


def ok():
    return httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(ANSWER)}]}}]}
    )


class GeminiTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.clock = 0
        self.starts = []
        self.replies = []
        client = httpx.Client(transport=httpx.MockTransport(self.respond))
        self.addCleanup(client.close)
        self.api = Classifier(client, "fake-secret", "test", 12, self.cache)
        for name, fn in [("sleep", self.sleep), ("monotonic", lambda: self.clock)]:
            timer = patch(f"expenses.ai.time.{name}", fn)
            timer.start()
            self.addCleanup(timer.stop)

    def sleep(self, duration):
        self.clock += duration

    def respond(self, request):
        self.starts.append(self.clock)
        self.assertNotIn("fake-secret", str(request.url))
        self.assertEqual(request.headers["x-goog-api-key"], "fake-secret")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def test_all_attempts_are_paced_and_retry_after_is_respected(self):
        self.replies = [
            httpx.Response(429, headers={"Retry-After": "35"}),
            httpx.Response(503),
            ok(),
            ok(),
        ]
        self.api.classify(DATA)
        self.api.classify({**DATA, "description": "Another lunch"})
        self.assertGreaterEqual(self.starts[1], 35)
        self.assertTrue(all(b - a >= 5 for a, b in zip(self.starts, self.starts[1:])))

    def test_timeout_and_invalid_response_do_not_poison_cache(self):
        self.replies = [httpx.ReadTimeout("timeout"), httpx.Response(200, json={}), ok()]
        first = self.api.classify(DATA)
        self.api.offline = True
        self.assertEqual(first, self.api.classify(DATA))
        self.assertEqual(self.api.requests, 3)
        self.assertEqual(self.api.hits, 1)
        self.assertNotIn("fake-secret", next(self.cache.glob("*.json")).read_text())
        with patch("expenses.ai.PROMPT", "changed"), self.assertRaises(ModelError):
            self.api.classify(DATA)

    def test_invalid_key_is_not_retried(self):
        self.replies = [httpx.Response(403)]
        with self.assertRaisesRegex(ModelError, "403"):
            self.api.classify(DATA)
        self.assertEqual(len(self.starts), 1)

    def test_outage_stops_after_bounded_attempts(self):
        self.replies = [httpx.Response(503) for _ in range(4)]
        with self.assertRaisesRegex(ModelError, "resume"):
            self.api.classify(DATA)
        self.assertEqual(len(self.starts), 4)
        self.assertFalse(list(self.cache.iterdir()))

    def test_client_name_must_not_be_a_fragment_of_another_word(self):
        data = DATA | {"description": "Lunch with client, Acme"}
        answer = ANSWER | {"client_meal": True, "client_name": "Ac"}
        with self.assertRaises(ValueError):
            validate(json.dumps(answer), data)
        self.assertEqual(
            validate(json.dumps(answer | {"client_name": "Acme"}), data).client_name, "Acme"
        )

    def test_reject_fabricated_or_incomplete_output(self):
        for change in [
            {"kinds": []},
            {"kinds": ["unknown"]},
            {"client_meal": True, "client_name": "Invented"},
            {"decision": "APPROVED"},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(json.dumps(ANSWER | change), DATA)
