# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0
def ensure_description_limit(description: str, limit: int) -> str:
    if len(description) > limit:
        truncated_msg = "\n[TRUNCATED]"
        description = description[: limit - len(truncated_msg)] + truncated_msg
    return description
