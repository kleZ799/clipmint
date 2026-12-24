"""What someone types in the app reaches the right question on the form."""
import unittest
from urllib.parse import parse_qs, urlsplit

from shorts_generator.version import APP_VERSION
from webapp import server


def answers(url):
    return parse_qs(urlsplit(url).query)


class FeedbackUrlTest(unittest.TestCase):
    def test_each_kind_fills_its_own_question(self):
        for kind, field in server.FEEDBACK_TEXT_FIELDS.items():
            got = answers(server.feedback_url(0, kind, "a & b = c?"))
            self.assertTrue(got[field][0].startswith("a & b = c?"))
            others = set(server.FEEDBACK_TEXT_FIELDS.values()) - {field}
            self.assertFalse(others & set(got))

    def test_a_problem_report_says_which_version(self):
        got = answers(server.feedback_url(0, "wrong", "it crashed"))
        self.assertIn(APP_VERSION, got[server.FEEDBACK_TEXT_FIELDS["wrong"]][0])

    def test_a_long_message_in_any_script_still_opens(self):
        for letter in ("a", "\u0915", "\U0001f600"):
            url = server.feedback_url(0, "wrong", letter * 1000)
            self.assertLessEqual(len(url), server.FEEDBACK_URL_MAX)
            text = answers(url)[server.FEEDBACK_TEXT_FIELDS["wrong"]][0]
            self.assertTrue(text.startswith(letter * 50))
            self.assertIn(APP_VERSION, text)

    def test_stars_alone_work_as_before(self):
        got = answers(server.feedback_url(4))
        self.assertEqual(got[server.FEEDBACK_RATING_FIELD], ["4"])
        self.assertFalse(set(server.FEEDBACK_TEXT_FIELDS.values()) & set(got))

    def test_an_unknown_kind_cannot_add_anything(self):
        self.assertNotIn("x", server.feedback_url(0, "nope", "xyzzy").split("?")[1].split("=")[-1])


if __name__ == "__main__":
    unittest.main()
