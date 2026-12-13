"""The anonymous launch count: who is asked, what is sent, and when nothing is."""
import os
import re
import tempfile
import threading
import unittest
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="clipmint-ping-")
os.environ["APPDATA"] = _TMP
os.environ["XDG_CONFIG_HOME"] = _TMP
os.environ.pop("CLIPMINT_PING_URL", None)

from shorts_generator import ping, user_config  # noqa: E402

ADDRESS = "https://example.invalid/launch"   # never reached: _post is replaced


def _wait_for_launch_threads():
    for t in threading.enumerate():
        if t.name == "launch-ping":
            t.join(5)


class PingTests(unittest.TestCase):
    def setUp(self):
        user_config.save({"PING_CONSENT": "", "PING_ID": ""})
        self._url = mock.patch.object(ping, "PING_URL", ADDRESS)
        self._url.start()

    def tearDown(self):
        self._url.stop()

    def test_nothing_is_asked_until_an_address_is_set(self):
        with mock.patch.object(ping, "PING_URL", ""):
            self.assertFalse(ping.live())

    def test_unanswered_means_no_consent(self):
        self.assertIsNone(ping.consent())

    def test_the_answer_is_remembered(self):
        ping.set_consent(True)
        self.assertTrue(ping.consent())
        ping.set_consent(False)
        self.assertFalse(ping.consent())

    def test_no_send_without_consent(self):
        ping.set_consent(False)
        with mock.patch.object(ping, "_post") as post:
            ping.send_launch()
            _wait_for_launch_threads()
        post.assert_not_called()

    def test_no_send_while_unanswered(self):
        with mock.patch.object(ping, "_post") as post:
            ping.send_launch()
            _wait_for_launch_threads()
        post.assert_not_called()

    def test_no_send_without_an_address_even_with_consent(self):
        ping.set_consent(True)
        with mock.patch.object(ping, "PING_URL", ""), mock.patch.object(ping, "_post") as post:
            ping.send_launch()
            _wait_for_launch_threads()
        post.assert_not_called()

    def test_with_consent_sends_only_the_four_fields(self):
        ping.set_consent(True)
        with mock.patch.object(ping, "_post") as post:
            ping.send_launch()
            _wait_for_launch_threads()
        post.assert_called_once()
        body = post.call_args[0][0]
        self.assertEqual(set(body), {"id", "version", "os", "event"})
        self.assertRegex(body["id"], r"^[a-f0-9]{32}$")
        self.assertEqual(body["event"], "launch")

    def test_the_id_is_made_once_and_kept(self):
        first = ping.install_id()
        self.assertEqual(ping.install_id(), first)
        self.assertEqual(user_config.load().get("PING_ID"), first)

    def test_a_failed_send_is_silent(self):
        with mock.patch.object(ping.urllib.request, "urlopen", side_effect=OSError("offline")):
            ping._post({"id": "x"})   # must not raise

    def test_the_id_is_not_derived_from_the_machine(self):
        # A random ID, not the computer name or user name.
        self.assertFalse(re.search(r"(?i)parth|pc|user", ping.install_id()))


if __name__ == "__main__":
    unittest.main()
