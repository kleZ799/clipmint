"""A new key has to be used, and a queued run has to run once.

From tester feedback (2026-12-19): a second Gemini key was added, the app went on
using Groq even after a restart, and carrying a run on left it in the queue.

No network, and no real settings: APPDATA is a temporary folder and every
provider call is replaced.
"""
import asyncio
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="clipmint-test-")
os.environ["APPDATA"] = _TMP
os.environ["XDG_CONFIG_HOME"] = _TMP

from shorts_generator import config, usage, user_config  # noqa: E402
from shorts_generator.local import llm  # noqa: E402
from shorts_generator.layout_spec import LayoutSpec  # noqa: E402
from webapp import jobs, server  # noqa: E402

GROQ = "gsk_" + "a" * 40
GEMINI_OLD = "AIza" + "b" * 35
GEMINI_NEW = "AIza" + "c" * 35
_NAMES = [n for n in dir(config) if n.endswith("_API_KEY")]


class _Isolated(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp(prefix="clipmint-test-")
        env = {k: v for k, v in os.environ.items()
               if not k.endswith("_API_KEY")
               and k not in ("LLM_PROVIDER", "GEMINI_EXTRA_KEYS", "OLLAMA_MODEL")}
        env.update(APPDATA=folder, XDG_CONFIG_HOME=folder, HOME=folder)
        for patch in ([mock.patch.dict(os.environ, env, clear=True)]
                      + [mock.patch.object(config, n, "") for n in _NAMES]
                      + [mock.patch.object(config, "GEMINI_EXTRA_KEYS", ""),
                         mock.patch.object(config, "OLLAMA_MODEL", "")]):
            patch.start()
            self.addCleanup(patch.stop)
        user_config.save({"OUTPUT_ROOT": folder})
        llm.reset_fallback()
        self.addCleanup(llm.reset_fallback)


class NewKeyTest(_Isolated):
    def setUp(self):
        super().setUp()
        self.calls = []

        def groq(prompt):
            self.calls.append("groq")
            raise RuntimeError("429 rate limit reached: tokens per day")

        def gemini(prompt, contents=None):
            self.calls.append("gemini")
            return "{}"

        for name, fn in (("call_groq_llm", groq), ("call_gemini_llm", gemini)):
            patch = mock.patch.object(llm, name, fn)
            patch.start()
            self.addCleanup(patch.stop)

    def test_gemini_key_added_while_on_groq_is_used(self):
        user_config.save({"LLM_PROVIDER": "groq", "GROQ_API_KEY": GROQ})
        said = asyncio.run(server.add_any_key(server.AnyKeyRequest(key=GEMINI_NEW)))
        self.assertEqual(said["role"], "fallback")
        self.assertEqual(llm.call_local_llm("x"), "{}")
        self.assertEqual(self.calls, ["groq", "gemini"])

    def test_replacing_a_spent_gemini_key_starts_fresh(self):
        user_config.save({"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": GEMINI_OLD,
                          "GROQ_API_KEY": GROQ})
        usage.mark_exhausted("gemini", config.current_model("gemini"))
        asyncio.run(server.set_settings(
            server.SettingsRequest(provider="gemini", api_key=GEMINI_NEW)))
        self.assertEqual(llm.call_local_llm("x"), "{}")
        self.assertEqual(self.calls, ["gemini"])

    def test_saving_the_same_spent_key_again_changes_nothing(self):
        user_config.save({"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": GEMINI_OLD})
        model = config.current_model("gemini")
        usage.mark_exhausted("gemini", model)
        asyncio.run(server.set_settings(
            server.SettingsRequest(provider="gemini", api_key=GEMINI_OLD)))
        self.assertTrue(usage.is_exhausted("gemini", model))

    def test_gemini_is_not_retried_as_its_own_fallback(self):
        user_config.save({"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": GEMINI_OLD})

        def refuse(prompt, contents=None):
            self.calls.append("gemini")
            raise RuntimeError("503 busy")

        with mock.patch.object(llm, "call_gemini_llm", refuse):
            with self.assertRaises(RuntimeError):
                llm.call_local_llm("x")
        self.assertEqual(self.calls, ["gemini"])


class QueueTest(_Isolated):
    def _store(self):
        self.ran, self.gate = [], threading.Event()
        self.addCleanup(self.gate.set)

        def execute(store, job):
            job.status = "running"
            self.ran.append(job.source)
            if job.source == "first":
                self.gate.wait(10)
            job.status = "done"

        for patch in (mock.patch.object(jobs.JobStore, "_execute", execute),
                      mock.patch.object(jobs.notify, "send_if_away", lambda *a: False)):
            patch.start()
            self.addCleanup(patch.stop)
        store = jobs.JobStore()
        store.create("first", LayoutSpec())
        self._until(lambda: self.ran == ["first"])
        return store

    def _until(self, true):
        end = time.time() + 5
        while not true() and time.time() < end:
            time.sleep(0.01)
        self.assertTrue(true())

    def test_stopped_in_line_then_carried_on_runs_once(self):
        store = self._store()
        job = store.create("second", LayoutSpec())
        store.stop(job)
        store.carry_on(job)
        self.gate.set()
        self._until(lambda: store._queue.unfinished_tasks == 0)
        self.assertEqual(self.ran, ["first", "second"])

    def test_a_run_stopped_in_line_does_not_hold_the_queue_open(self):
        store = self._store()
        store.stop(store.create("second", LayoutSpec()))
        self.gate.set()
        self._until(lambda: store._queue.unfinished_tasks == 0)
        self.assertEqual(self.ran, ["first"])


if __name__ == "__main__":
    unittest.main()
