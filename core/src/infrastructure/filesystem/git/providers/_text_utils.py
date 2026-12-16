# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0
def ensure_description_limit(description: str, limit: int) -> str:
    encoded = description.encode("utf-16-le")
    if len(encoded) // 2 <= limit:
        return description
    truncated_msg = "\n[TRUNCATED]"
    budget = 2 * (limit - len(truncated_msg))
    return encoded[:budget].decode("utf-16-le", errors="ignore") + truncated_msg
