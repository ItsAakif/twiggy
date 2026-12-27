"""Daily model-call counter for the free-tier usage meter.

Why raw SQL: matches 0001's style, the DDL is the frozen contract and the
migration mirrors it statement by statement instead of autogenerate output.
"""

from __future__ import annotations

from alembic import op

revision = "0002_llm_daily_calls"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

TABLE_SQL = """
CREATE TABLE IF NOT EXISTS llm_daily_calls (
    day date PRIMARY KEY,
    calls integer NOT NULL DEFAULT 0
)
"""


def upgrade() -> None:
    op.execute(TABLE_SQL)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS llm_daily_calls")
