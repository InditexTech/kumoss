# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Fit generated text into a length limit imposed by an external API.

Lengths are measured in UTF-16 code units, the unit .NET's `string.Length`
uses (Azure DevOps). It is never smaller than Python's `len()`, so a text
that fits by this measure also fits providers that count code points.
"""

_FENCE = "```"
_CLOSE_FENCE = "\n```"


def utf16_len(text: str) -> int:
    """Length of `text` in UTF-16 code units (astral characters count 2)."""
    return len(text.encode("utf-16-le")) // 2


def _prefix_within(text: str, units: int) -> str:
    """Longest prefix of `text` whose UTF-16 length is at most `units`."""
    used = 0
    for index, char in enumerate(text):
        used += 2 if ord(char) > 0xFFFF else 1
        if used > units:
            return text[:index]
    return text


def _has_open_fence(text: str) -> bool:
    fences = sum(1 for ln in text.splitlines() if ln.lstrip().startswith(_FENCE))
    return fences % 2 == 1


def fit_to_limit(text: str, limit: int, marker: str = "") -> str:
    """Return `text` unchanged if it fits `limit`, else a cut-down copy.

    The cut keeps whole lines when that keeps at least half the budget,
    closes a markdown code fence left open, and appends `marker` (dropped
    when it alone would not fit). The result never exceeds `limit`.
    """
    if utf16_len(text) <= limit:
        return text
    if utf16_len(marker) >= limit:
        marker = ""
    budget = limit - utf16_len(marker)

    body = _prefix_within(text, budget)
    newline = body.rfind("\n")
    if newline >= len(body) // 2:
        body = body[:newline]
    body = body.rstrip()

    if _has_open_fence(body):
        body = _prefix_within(body, budget - len(_CLOSE_FENCE)).rstrip()
        if _has_open_fence(body):
            body += _CLOSE_FENCE

    return body + marker
