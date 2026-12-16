# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""`fit_to_limit` keeps generated text inside a git provider's length limit.

Lengths are counted in UTF-16 code units, as Azure DevOps (.NET) does, so a
character outside the Basic Multilingual Plane (an emoji) counts as two.
"""

import unittest

from src.shared.utils.text import fit_to_limit, utf16_len

MARKER = "\n\n_truncated_"


class TestUtf16Len(unittest.TestCase):
    def test_bmp_characters_count_as_one(self):
        self.assertEqual(utf16_len("Añadir ñ"), 8)

    def test_astral_characters_count_as_two(self):
        self.assertEqual(utf16_len("ok 🚀"), 5)


class TestFitToLimit(unittest.TestCase):
    def test_text_within_limit_is_returned_unchanged(self):
        text = "## Summary\nShort.\n"
        self.assertEqual(fit_to_limit(text, 100, MARKER), text)

    def test_text_exactly_at_limit_is_returned_unchanged(self):
        text = "x" * 50
        self.assertEqual(fit_to_limit(text, 50, MARKER), text)

    def test_long_text_fits_and_ends_with_marker(self):
        text = "\n".join(f"- change number {i}" for i in range(500))
        result = fit_to_limit(text, 300, MARKER)

        self.assertLessEqual(utf16_len(result), 300)
        self.assertTrue(result.endswith(MARKER))

    def test_cut_lands_on_a_line_boundary(self):
        text = "\n".join(f"- change number {i}" for i in range(500))
        body = fit_to_limit(text, 300, MARKER).removesuffix(MARKER)

        # Every kept line is a whole line of the original.
        for line in body.splitlines():
            self.assertRegex(line, r"^- change number \d+$")

    def test_open_code_fence_is_closed(self):
        text = "## Changes\n```hcl\n" + "\n".join(
            f'resource "x" "r{i}" {{}}' for i in range(200)
        )
        result = fit_to_limit(text, 250, MARKER)
        body = result.removesuffix(MARKER)

        self.assertLessEqual(utf16_len(result), 250)
        fences = [ln for ln in body.splitlines() if ln.lstrip().startswith("```")]
        self.assertEqual(len(fences) % 2, 0)

    def test_astral_characters_never_push_past_the_limit(self):
        text = "🚀" * 1000
        result = fit_to_limit(text, 101, MARKER)

        self.assertLessEqual(utf16_len(result), 101)
        # A surrogate pair is never split in half.
        result.encode("utf-8")

    def test_marker_longer_than_limit_is_dropped(self):
        result = fit_to_limit("x" * 100, 5, MARKER)

        self.assertEqual(result, "xxxxx")

    def test_single_line_text_without_marker(self):
        title = "Add " + "very " * 100 + "long title"
        result = fit_to_limit(title, 72)

        self.assertLessEqual(utf16_len(result), 72)
        self.assertTrue(title.startswith(result))


if __name__ == "__main__":
    unittest.main()
