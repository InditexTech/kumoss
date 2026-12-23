# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Import-time environment defaults for the evaluation harness.

``src.shared.config.system_config`` loads and validates ``SystemConfig`` at
import time, failing if required environment variables are unset. Importing
this module before any ``src.*`` import supplies harmless placeholder defaults
for offline unit tests and CLI inspection commands (``list``, ``doctor``)
without overriding any real credentials already present in the environment.
"""

from __future__ import annotations

import os

PLACEHOLDER_ENV_VARS: set[str] = set()

_DEFAULTS: dict[str, str] = {
    "ANTHROPIC_API_KEY": "eval-placeholder-key",
    "KUMOSS_SQL_DATABASE_URL": "postgresql://postgres:postgres@core-db:5432/kumoss",
    "KUMOSS_IAC_TOKEN": "eval-placeholder-iac-token",
}


def ensure_eval_env_defaults() -> None:
    """Populate placeholder env vars only when they are missing."""
    for key, value in _DEFAULTS.items():
        if key not in os.environ:
            os.environ[key] = value
            PLACEHOLDER_ENV_VARS.add(key)


ensure_eval_env_defaults()
