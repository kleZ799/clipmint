"""The custom provider, against a local stand-in for an OpenAI-style service.

Nothing here talks to the internet and nothing touches the real settings file:
APPDATA is pointed at a temporary folder before the app is imported.
"""
import asyncio
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

_TMP = tempfile.mkdtemp(prefix="clipmint-test-")
os.environ["APPDATA"] = _TMP
os.environ["XDG_CONFIG_HOME"] = _TMP
for _k in ("CUSTOM_API_KEY", "CUSTOM_BASE_URL", "CUSTOM_MODEL", "LLM_PROVIDER"):
    os.environ.pop(_k, None)

from shorts_generator import user_config  # noqa: E402
from shorts_generator.config import current_model, misplaced_key  # noqa: E402
from shorts_generator.local import llm  # noqa: E402

# Importing the app reads the project's .env, which may name another provider
# and a real key. Pin this run to the stand-in and remove any real key, so a
# test can never reach a real service.
os.environ["LLM_PROVIDER"] = "custom"
for _k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY",
           "ANTHROPIC_API_KEY", "GEMINI_EXTRA_KEYS"):
    os.environ.pop(_k, None)

KEY = "sk-test-custom-key"
GOOD_MODEL = "good-model"


class _Stand_in(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep test output quiet
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            return self._send(401, {"error": {"message": "Invalid API key"}})
        if body.get("model") != GOOD_MODEL:
            return self._send(404, {"error": {"message": f"Model {body.get('model')} does not exist"}})
        return self._send(200, {
            "id": "x", "object": "chat.completion", "created": 0, "model": GOOD_MODEL,
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "OK"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })

    def _send(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class CustomProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Stand_in)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/v1"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        user_config.save({"CUSTOM_BASE_URL": self.base, "CUSTOM_MODEL": GOOD_MODEL,
                          "CUSTOM_API_KEY": KEY, "LLM_PROVIDER": "custom"})

    def test_saved_settings_make_it_configured(self):
        self.assertEqual(current_model("custom"), GOOD_MODEL)
        self.assertTrue(llm._custom_is_configured())

    def test_missing_address_means_not_configured(self):
        user_config.save({"CUSTOM_BASE_URL": ""})
        self.assertFalse(llm._custom_is_configured())

    def test_call_returns_the_models_text(self):
        self.assertEqual(llm.call_custom_llm("say OK"), "OK")

    def test_a_dispatch_through_the_ranker_reaches_it(self):
        self.assertEqual(llm.call_local_llm("say OK"), "OK")

    def test_a_key_that_looks_like_openais_is_not_refused(self):
        self.assertIsNone(misplaced_key("custom", "sk-deepseek-looking-key"))

    def test_probe_accepts_a_good_setup(self):
        from webapp.server import _check_custom
        _check_custom(self.base, KEY, GOOD_MODEL)  # raises if it does not work

    def test_probe_rejects_a_wrong_model(self):
        from webapp.server import _check_custom
        with self.assertRaises(Exception) as ctx:
            _check_custom(self.base, KEY, "nope")
        self.assertIn("does not exist", str(ctx.exception))

    def test_save_refuses_an_address_without_a_scheme(self):
        from fastapi import HTTPException
        from webapp.server import SettingsRequest, set_settings
        req = SettingsRequest(provider="custom", api_key=KEY, base_url="api.deepseek.com/v1",
                              model=GOOD_MODEL)
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(set_settings(req))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_save_checks_then_stores_and_never_echoes_the_key(self):
        from webapp.server import SettingsRequest, set_settings
        req = SettingsRequest(provider="custom", api_key=KEY, base_url=self.base + "/",
                              model=GOOD_MODEL)
        result = asyncio.run(set_settings(req))
        self.assertTrue(result["saved"])
        self.assertNotIn(KEY, json.dumps(result))
        stored = user_config.load()   # the file itself, not the environment
        self.assertEqual(stored.get("CUSTOM_BASE_URL"), self.base)  # trailing slash gone
        self.assertEqual(stored.get("LLM_PROVIDER"), "custom")

    def test_save_refuses_a_wrong_model_and_stores_nothing(self):
        from fastapi import HTTPException
        from webapp.server import SettingsRequest, set_settings
        req = SettingsRequest(provider="custom", api_key=KEY, base_url=self.base,
                              model="nope")
        with self.assertRaises(HTTPException):
            asyncio.run(set_settings(req))
        self.assertEqual(user_config.load().get("CUSTOM_MODEL"), GOOD_MODEL)


if __name__ == "__main__":
    unittest.main()
