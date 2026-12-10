import unittest

from marker_sitecustomize import _select_default_llm_service


class SelectDefaultLlmServiceTest(unittest.TestCase):
    def test_openai_selected_when_key_and_base_url_set(self):
        env = {
            "MARKER_OPENAI_API_KEY": "sk-x",
            "MARKER_OPENAI_BASE_URL": "http://llm:8000/v1",
        }
        self.assertEqual(_select_default_llm_service(env), "openai")

    def test_openai_needs_both_key_and_base_url(self):
        self.assertEqual(
            _select_default_llm_service({"MARKER_OPENAI_API_KEY": "sk-x"}),
            "unconfigured",
        )
        self.assertEqual(
            _select_default_llm_service({"MARKER_OPENAI_BASE_URL": "http://llm:8000/v1"}),
            "unconfigured",
        )

    def test_google_key_alone_keeps_stock_gemini(self):
        self.assertEqual(
            _select_default_llm_service({"GOOGLE_API_KEY": "g-x"}),
            "gemini",
        )

    def test_nothing_configured_is_unconfigured(self):
        self.assertEqual(_select_default_llm_service({}), "unconfigured")

    def test_openai_wins_over_google_when_both_configured(self):
        env = {
            "MARKER_OPENAI_API_KEY": "sk-x",
            "MARKER_OPENAI_BASE_URL": "http://llm:8000/v1",
            "GOOGLE_API_KEY": "g-x",
        }
        self.assertEqual(_select_default_llm_service(env), "openai")

    def test_empty_strings_count_as_unset(self):
        env = {
            "MARKER_OPENAI_API_KEY": "",
            "MARKER_OPENAI_BASE_URL": "http://llm:8000/v1",
            "GOOGLE_API_KEY": "g-x",
        }
        self.assertEqual(_select_default_llm_service(env), "gemini")


if __name__ == "__main__":
    unittest.main()
