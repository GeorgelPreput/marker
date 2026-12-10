import importlib.metadata
import os
import runpy
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


PATCH_FILE = Path(__file__).resolve().parents[1] / "marker_sitecustomize.py"
EXPECTED_MARKER_VERSION = "2.2.1"


class FakeImage:
    def __init__(self, content_type):
        self.content_type = content_type


class FakeShape:
    def __init__(self, content_type):
        self.image = FakeImage(content_type)


def load_patch(installed_version):
    class FakePowerPointProvider:
        def _handle_image(self, shape):
            return f"original:{shape.image.content_type}"

    class FakePdfConverter:
        default_llm_service = None

    class FakeBaseService:
        def __init__(self, config):
            pass

    class FakeOpenAIService(FakeBaseService):
        pass

    class FakeConfigParser:
        def __init__(self, cli_options):
            self.cli_options = cli_options

        def get_llm_service(self):
            if not self.cli_options.get("use_llm", False):
                return None
            service_cls = self.cli_options.get("llm_service", None)
            if service_cls is None:
                service_cls = "marker.services.gemini.GoogleGeminiService"
            return service_cls

    class FakeLogger:
        def __init__(self):
            self.messages = []

        def warning(self, message):
            self.messages.append(message)

    logger = FakeLogger()
    modules = {
        "marker": types.ModuleType("marker"),
        "marker.logger": types.ModuleType("marker.logger"),
        "marker.providers": types.ModuleType("marker.providers"),
        "marker.providers.powerpoint": types.ModuleType("marker.providers.powerpoint"),
        "marker.converters": types.ModuleType("marker.converters"),
        "marker.converters.pdf": types.ModuleType("marker.converters.pdf"),
        "marker.config": types.ModuleType("marker.config"),
        "marker.config.parser": types.ModuleType("marker.config.parser"),
        "marker.services": types.ModuleType("marker.services"),
        "marker.services.openai": types.ModuleType("marker.services.openai"),
    }
    modules["marker.logger"].get_logger = lambda: logger
    modules["marker.providers.powerpoint"].PowerPointProvider = FakePowerPointProvider
    modules["marker.converters.pdf"].PdfConverter = FakePdfConverter
    modules["marker.config.parser"].ConfigParser = FakeConfigParser
    modules["marker.services"].BaseService = FakeBaseService
    modules["marker.services.openai"].OpenAIService = FakeOpenAIService

    with patch.object(importlib.metadata, "version", return_value=installed_version):
        with patch.dict(sys.modules, modules):
            runpy.run_path(PATCH_FILE, run_name="sitecustomize")

    return FakePowerPointProvider, logger, FakePdfConverter, FakeConfigParser


class MarkerSitecustomizeTest(unittest.TestCase):
    def test_omits_wmf_and_emf_images(self):
        provider_type, logger, _, _ = load_patch(EXPECTED_MARKER_VERSION)
        provider = provider_type()

        for content_type in ("image/x-wmf", "image/x-emf"):
            with self.subTest(content_type=content_type):
                self.assertEqual(provider._handle_image(FakeShape(content_type)), "")

        self.assertEqual(len(logger.messages), 2)

    def test_delegates_other_images(self):
        provider_type, _, _, _ = load_patch(EXPECTED_MARKER_VERSION)
        result = provider_type()._handle_image(FakeShape("image/png"))
        self.assertEqual(result, "original:image/png")

    def test_rejects_a_different_marker_version(self):
        with self.assertRaisesRegex(
            SystemExit, f"expects marker-pdf {EXPECTED_MARKER_VERSION}"
        ):
            load_patch("0.0.0")

    def test_openai_env_swaps_default_llm_service(self):
        env = {
            "MARKER_OPENAI_API_KEY": "sk-x",
            "MARKER_OPENAI_BASE_URL": "http://llm:8000/v1",
        }
        with patch.dict(os.environ, env, clear=True):
            _, _, converter_type, _ = load_patch(EXPECTED_MARKER_VERSION)
        self.assertEqual(
            converter_type.default_llm_service.__name__, "EnvOpenAIService"
        )

    def test_unconfigured_env_swaps_default_llm_service(self):
        with patch.dict(os.environ, {}, clear=True):
            _, _, converter_type, _ = load_patch(EXPECTED_MARKER_VERSION)
        self.assertEqual(
            converter_type.default_llm_service.__name__, "UnconfiguredLlmService"
        )

    def test_server_llm_service_defers_to_swapped_default(self):
        # use_llm=true with no explicit llm_service would return the stock
        # Gemini string and bypass the swapped default; it must return None.
        env = {
            "MARKER_OPENAI_API_KEY": "sk-x",
            "MARKER_OPENAI_BASE_URL": "http://llm:8000/v1",
        }
        with patch.dict(os.environ, env, clear=True):
            _, _, _, parser_type = load_patch(EXPECTED_MARKER_VERSION)
        self.assertIsNone(parser_type({"use_llm": True}).get_llm_service())

    def test_explicit_llm_service_option_is_preserved(self):
        env = {
            "MARKER_OPENAI_API_KEY": "sk-x",
            "MARKER_OPENAI_BASE_URL": "http://llm:8000/v1",
        }
        with patch.dict(os.environ, env, clear=True):
            _, _, _, parser_type = load_patch(EXPECTED_MARKER_VERSION)
        self.assertEqual(
            parser_type(
                {"use_llm": True, "llm_service": "marker.services.openai.OpenAIService"}
            ).get_llm_service(),
            "marker.services.openai.OpenAIService",
        )

    def test_gemini_env_leaves_get_llm_service_stock(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "g-x"}, clear=True):
            _, _, _, parser_type = load_patch(EXPECTED_MARKER_VERSION)
        self.assertEqual(
            parser_type({"use_llm": True}).get_llm_service(),
            "marker.services.gemini.GoogleGeminiService",
        )


if __name__ == "__main__":
    unittest.main()
