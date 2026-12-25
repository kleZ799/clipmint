"""A run stopped for want of a key offers the box to paste one.

From a YouTube comment and issue #47 (December 2026): Claude's balance ran out,
or no Gemini key was found, and the failed run gave nowhere to put a new key.
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="clipmint-test-")
os.environ["APPDATA"] = _TMP
os.environ["XDG_CONFIG_HOME"] = _TMP

from shorts_generator import config, user_config  # noqa: E402
from webapp import server  # noqa: E402

APP_JS = Path(__file__).resolve().parent.parent / "webapp" / "static" / "app.js"

SHOWS = [
    "Claude returned an error (400): Your credit balance is too low to access the "
    "Anthropic API. Please go to Plans & Billing to upgrade or purchase credits.",
    "Error code: 402 - {'error': {'message': 'Insufficient Balance'}}",
    "Error code: 402 - {'error': {'message': 'Payment needed'}}",
    "OpenRouter failed: Insufficient credits.",
    "GEMINI_API_KEY is not set. Local mode needs a Gemini key when LLM_PROVIDER=gemini.",
    "Groq refused the API key saved for it (gsk_...abcd).",
    "Gemini's free-tier daily quota is already used up for today.",
    "429 RESOURCE_EXHAUSTED",
]
HIDDEN = [
    "The video could not be downloaded: Requested format is not available",
    "ffmpeg stopped after 1402 frames",
    "Claude (claude-opus-5-6) took too long to answer and the request timed out.",
    "No space left on device",
]


@unittest.skipUnless(shutil.which("node"), "node runs the app's own pattern")
class BoxShowsTest(unittest.TestCase):
    def test_which_errors_show_the_box(self):
        pattern = re.search(r"^const KEY_TROUBLE = (/.*/i);$",
                            APP_JS.read_text(encoding="utf-8"), re.M).group(1)
        out = subprocess.run(
            ["node", "-e", f"console.log(JSON.stringify({json.dumps(SHOWS + HIDDEN)}"
                           f".map(s => {pattern}.test(s))))"],
            capture_output=True, text=True, check=True).stdout
        for text, shown in zip(SHOWS + HIDDEN, json.loads(out)):
            self.assertEqual(shown, text in SHOWS, text)


class PastedKeyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp(prefix="clipmint-test-")
        env = {k: v for k, v in os.environ.items()
               if not k.endswith("_API_KEY") and not k.startswith("CUSTOM_")
               and k != "LLM_PROVIDER"}
        env.update(APPDATA=folder, XDG_CONFIG_HOME=folder, HOME=folder)
        for patch in ([mock.patch.dict(os.environ, env, clear=True)]
                      + [mock.patch.object(config, n, "") for n in dir(config)
                         if n.endswith("_API_KEY")]):
            patch.start()
            self.addCleanup(patch.stop)

    def paste(self, key):
        return asyncio.run(server.add_any_key(server.AnyKeyRequest(key=key)))

    def test_a_new_claude_key_replaces_the_empty_one(self):
        user_config.save({"LLM_PROVIDER": "anthropic",
                          "ANTHROPIC_API_KEY": "sk-ant-" + "a" * 30})
        new = "sk-ant-" + "b" * 30
        self.assertEqual(self.paste(new)["role"], "replaced")
        self.assertEqual(user_config.get("ANTHROPIC_API_KEY"), new)

    def test_a_first_gemini_key_becomes_the_main_one(self):
        user_config.save({"LLM_PROVIDER": "gemini"})
        self.assertEqual(self.paste("AIza" + "c" * 35)["role"], "main")
        self.assertTrue(user_config.has_llm_key())

    def _on_deepseek(self):
        user_config.save({"LLM_PROVIDER": "custom", "CUSTOM_API_KEY": "sk-" + "1" * 32,
                          "CUSTOM_BASE_URL": "https://api.deepseek.com/v1",
                          "CUSTOM_MODEL": "deepseek-chat"})

    def test_a_deepseek_key_goes_to_the_custom_provider(self):
        self._on_deepseek()
        new = "sk-" + "2" * 32
        said = self.paste(new)
        self.assertEqual((said["provider"], said["role"]), ("custom", "replaced"))
        self.assertEqual(user_config.get("CUSTOM_API_KEY"), new)
        self.assertFalse(user_config.get("OPENAI_API_KEY"))

    def test_other_services_keys_still_go_to_their_own(self):
        self._on_deepseek()
        self.assertEqual(self.paste("sk-proj-" + "d" * 40)["provider"], "openai")
        self.assertEqual(self.paste("gsk_" + "e" * 40)["provider"], "groq")
        self.assertEqual(user_config.get("CUSTOM_API_KEY"), "sk-" + "1" * 32)

    def test_a_plain_sk_key_is_openais_otherwise(self):
        user_config.save({"LLM_PROVIDER": "openai"})
        self.assertEqual(self.paste("sk-" + "3" * 40)["provider"], "openai")


if __name__ == "__main__":
    unittest.main()
