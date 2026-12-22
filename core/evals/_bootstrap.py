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


def ensure_eval_env_defaults() -> None:
    """Populate placeholder env vars only when they are missing."""
    _ = os.environ.setdefault("ANTHROPIC_API_KEY", "eval-placeholder-key")
    _ = os.environ.setdefault(
        "KUMOSS_SQL_DATABASE_URL",
        "postgresql://postgres:postgres@core-db:5432/kumoss",
    )
    _ = os.environ.setdefault("KUMOSS_IAC_TOKEN", "eval-placeholder-iac-token")


ensure_eval_env_defaults()
