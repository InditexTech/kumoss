# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Validation tests for the header documentation link (ui.documentation)."""

import unittest

from pydantic import ValidationError

from src.shared.config.system_config import DocumentationLinkConfig, SystemConfig


class TestDocumentationLinkConfig(unittest.TestCase):
    def test_defaults_to_the_official_docs_and_built_in_icon(self):
        cfg = DocumentationLinkConfig()
        self.assertEqual(cfg.url, "https://inditextech.github.io/kumoss/")
        self.assertEqual(cfg.icon_url, "")

    def test_system_config_carries_the_default(self):
        self.assertEqual(
            SystemConfig().ui.documentation.url,
            "https://inditextech.github.io/kumoss/",
        )

    def test_blank_url_is_allowed_to_hide_the_button(self):
        self.assertEqual(DocumentationLinkConfig(url="  ").url, "")

    def test_accepts_http_and_https_urls(self):
        for url in ("http://docs.internal/kumoss", "https://docs.example.com"):
            with self.subTest(url=url):
                self.assertEqual(DocumentationLinkConfig(url=url).url, url)

    def test_rejects_non_http_url_schemes(self):
        for url in (
            "javascript:alert(1)",
            "data:text/html,hi",
            "ftp://docs.example.com",
            "docs.example.com",
            "/docs",
        ):
            with self.subTest(url=url), self.assertRaises(ValidationError):
                DocumentationLinkConfig(url=url)

    def test_icon_accepts_http_urls_and_root_relative_paths(self):
        for icon in ("https://cdn.example.com/book.svg", "/static/docs.svg"):
            with self.subTest(icon=icon):
                self.assertEqual(DocumentationLinkConfig(icon_url=icon).icon_url, icon)

    def test_icon_rejects_scripts_data_and_protocol_relative_urls(self):
        for icon in (
            "javascript:alert(1)",
            "data:image/svg+xml,<svg/>",
            "//evil.example.com/x.svg",
            "static/docs.svg",
        ):
            with self.subTest(icon=icon), self.assertRaises(ValidationError):
                DocumentationLinkConfig(icon_url=icon)
