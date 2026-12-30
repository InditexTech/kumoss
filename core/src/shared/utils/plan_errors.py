# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Deterministic reading of the errors a failed plan leaves on stderr."""

import re

# How each provider says that the object a data source looks up is gone. Only
# providers that tell a missing object from a forbidden one are listed: OCI,
# for example, answers both with "404-NotAuthorizedOrNotFound".
_NOT_FOUND: dict[str, re.Pattern[str]] = {
    "aws": re.compile(
        r"couldn't find resource|\bno matching .+ found$|\breturned no results\b"
        + r"|\bempty result$",
        re.IGNORECASE,
    ),
    "azuread": re.compile(
        r"\bnot found\b|\bno [\w ]+ found (?:with|matching)\b", re.IGNORECASE
    ),
    "azurerm": re.compile(r"\bwas not found\b|\bdoes not exist\b", re.IGNORECASE),
    "google": re.compile(r"\bError 404\b|\bnot found$", re.IGNORECASE),
}

# Wins over any match above. Google, for example, reports a denied network
# lookup as "... Network Not Found : main: googleapi: Error 403".
_NOT_CONCLUSIVE = re.compile(
    r"\b(?:401|403|408|429|5\d\d)\b|AADSTS|authoriz(?!ation rule)|authenticat"
    + r"|credential|forbidden|denied|permission|throttl|rate exceeded|quota"
    + r"|time(?:d )?\s?out|deadline exceeded|no such host"
    + r"|connection (?:refused|reset|error)",
    re.IGNORECASE,
)

_DIAGNOSTIC = re.compile(r"^(?=(?:Error|Warning): )", re.MULTILINE)
_INSTANCE_KEY = r'(?:\[(?:\d+|"(?:[^"\\]|\\.)*")\])?'
_DATA_SOURCE = re.compile(
    r"^  with (?P<address>"
    + rf"(?:module\.[\w-]+{_INSTANCE_KEY}\.)*"
    + rf"data\.(?P<provider>[a-z0-9]+)_[\w-]+\.[\w-]+{_INSTANCE_KEY}"
    + r"),\n(?:  .*\n?)*",
    re.MULTILINE,
)
# Names and ids say nothing about the kind of error: a secret may well be
# called "db-credentials". Quoted, as a path, or as in "SSM Parameter (name):".
_NAMES = re.compile(r'"[^"\s]*"|\S*/\S*|\([^()\s]*\)(?=:)')


def missing_data_sources(errors: str) -> list[str]:
    """Addresses of the data sources a plan failed on because their object is gone.

    Empty unless *every* error in ``errors`` is that one, so a caller can act
    on the answer without another failure hiding behind it. Anything that is
    not recognised counts as another failure.
    """
    addresses: list[str] = []
    for diagnostic in _DIAGNOSTIC.split(errors):
        if not diagnostic.startswith("Error: "):
            continue
        source = _DATA_SOURCE.search(diagnostic)
        if source is None:
            return []
        not_found = _NOT_FOUND.get(source["provider"])
        # The message without its location and code snippet, on one line:
        # long details are wrapped.
        message = diagnostic[: source.start()] + diagnostic[source.end() :]
        message = " ".join(_NAMES.sub("", message).split()).rstrip(".")
        if (
            not_found is None
            or not not_found.search(message)
            or _NOT_CONCLUSIVE.search(message)
        ):
            return []
        addresses.append(source["address"])
    return list(dict.fromkeys(addresses))
