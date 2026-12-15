# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Add the APPLIED session status: the terminal status an apply run ends
on, closing the session to any further round. Sessions applied before it
keep their COMPLETED status.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Runs inside the migrator's single transaction (PostgreSQL 12+ allows
    # it): the value just cannot be used before that transaction commits,
    # and no migration does.
    op.execute(
        "ALTER TYPE sessionstatus ADD VALUE IF NOT EXISTS 'APPLIED' AFTER 'APPLY'"
    )


def downgrade() -> None:
    # PostgreSQL cannot drop a value from an enum; an unused APPLIED value
    # is harmless to the previous revision.
    pass
