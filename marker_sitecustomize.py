"""Omit PPTX pictures that Pillow cannot rasterize on Linux, and route
marker's use_llm post-processing to an env-configured OpenAI-compatible
service instead of the hardcoded Gemini default."""

import os
from collections.abc import Mapping
from importlib.metadata import version

EXPECTED_MARKER_VERSION = "2.2.1"
UNSUPPORTED_IMAGE_TYPES = {"image/x-wmf", "image/x-emf"}


def _select_default_llm_service(env: Mapping[str, str]) -> str:
    """Pure env -> LLM service selection, testable without marker installed.

    Returns "openai" | "gemini" | "unconfigured". Falsy values count as unset.
    """
    if env.get("MARKER_OPENAI_API_KEY") and env.get("MARKER_OPENAI_BASE_URL"):
        return "openai"
    if env.get("GOOGLE_API_KEY"):
        return "gemini"
    return "unconfigured"


def _apply():
    installed_version = version("marker-pdf")
    if installed_version != EXPECTED_MARKER_VERSION:
        raise SystemExit(
            f"WMF/EMF patch expects marker-pdf {EXPECTED_MARKER_VERSION}, "
            f"but {installed_version} is installed"
        )

    from marker.logger import get_logger
    from marker.providers.powerpoint import PowerPointProvider

    logger = get_logger()
    original_handle_image = PowerPointProvider._handle_image

    def handle_image(self, shape):
        content_type = shape.image.content_type
        if content_type in UNSUPPORTED_IMAGE_TYPES:
            logger.warning(f"Skipping unsupported PowerPoint image: {content_type}")
            return ""
        return original_handle_image(self, shape)

    PowerPointProvider._handle_image = handle_image

    # LLM post-processing: replace marker's hardcoded Gemini default
    # (PdfConverter.default_llm_service) per the pure selection rule.
    from marker.converters.pdf import PdfConverter
    from marker.services import BaseService
    from marker.services.openai import OpenAIService

    class EnvOpenAIService(OpenAIService):
        """OpenAIService with openai_* fields filled from MARKER_OPENAI_* env vars.

        Caller-provided config keys win; env only fills gaps.
        """

        def __init__(self, config):
            config = dict(config or {})
            for field, name in (
                ("openai_api_key", "MARKER_OPENAI_API_KEY"),
                ("openai_base_url", "MARKER_OPENAI_BASE_URL"),
                ("openai_model", "MARKER_OPENAI_MODEL"),
            ):
                value = os.environ.get(name)
                if value is not None and not config.get(field):
                    config[field] = value
            if not config.get("openai_image_format"):
                config["openai_image_format"] = os.environ.get(
                    "MARKER_OPENAI_IMAGE_FORMAT", "png"
                )
            super().__init__(config)

    class UnconfiguredLlmService(BaseService):
        """Fails loudly and specifically when use_llm is requested unconfigured."""

        def __init__(self, config):
            raise ValueError(
                "use_llm was requested but no LLM service is configured. Set "
                "MARKER_OPENAI_API_KEY and MARKER_OPENAI_BASE_URL (optionally "
                "MARKER_OPENAI_MODEL and MARKER_OPENAI_IMAGE_FORMAT) for an "
                "OpenAI-compatible endpoint, or GOOGLE_API_KEY for the stock "
                "Gemini service."
            )

    choice = _select_default_llm_service(os.environ)
    if choice == "openai":
        PdfConverter.default_llm_service = EnvOpenAIService
    elif choice == "unconfigured":
        PdfConverter.default_llm_service = UnconfiguredLlmService
    # "gemini": stock GoogleGeminiService default stays in place

    # The server passes an explicit service string from
    # ConfigParser.get_llm_service() whenever use_llm is on, which would
    # bypass the swapped default above. When no explicit llm_service option
    # was provided, defer to the swapped default instead.
    if choice != "gemini":
        from marker.config.parser import ConfigParser

        _orig_get_llm_service = ConfigParser.get_llm_service

        def get_llm_service(self):
            service = _orig_get_llm_service(self)
            if service == "marker.services.gemini.GoogleGeminiService":
                return None  # PdfConverter falls back to default_llm_service
            return service

        ConfigParser.get_llm_service = get_llm_service


if __name__ == "sitecustomize":
    _apply()
