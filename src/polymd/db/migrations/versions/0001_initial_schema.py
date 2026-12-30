"""Initial PolyMD schema (quiz_submissions, drip_states, course_sync_states).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quiz_submissions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("course_slug", sa.String(length=128), nullable=False),
        sa.Column("student_name", sa.String(length=120), nullable=False),
        sa.Column("student_key", sa.String(length=120), nullable=False),
        sa.Column("quiz_id", sa.String(length=128), nullable=False),
        sa.Column("is_single_attempt", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.Column("percentage", sa.Float(), nullable=False),
        sa.Column("answers_json", sa.JSON(), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_quiz_submissions_course_slug", "quiz_submissions", ["course_slug"])
    op.create_index("ix_quiz_submissions_student_key", "quiz_submissions", ["student_key"])
    op.create_index("ix_quiz_submissions_quiz_id", "quiz_submissions", ["quiz_id"])
    op.create_index(
        "uq_quiz_submissions_single_attempt",
        "quiz_submissions",
        ["course_slug", "student_key", "quiz_id"],
        unique=True,
        sqlite_where=sa.text("is_single_attempt = 1"),
        postgresql_where=sa.text("is_single_attempt = true"),
    )

    op.create_table(
        "drip_states",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("course_slug", sa.String(length=128), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("content_type", sa.String(length=32), nullable=False),
        sa.Column("is_visible", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "course_slug",
            "session_id",
            "content_type",
            name="uq_drip_states_course_session_type",
        ),
    )
    op.create_index("ix_drip_states_course_slug", "drip_states", ["course_slug"])

    op.create_table(
        "course_sync_states",
        sa.Column("course_slug", sa.String(length=128), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("commit_sha", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("course_slug"),
    )


def downgrade() -> None:
    op.drop_table("course_sync_states")

    op.drop_index("ix_drip_states_course_slug", table_name="drip_states")
    op.drop_table("drip_states")

    op.drop_index("uq_quiz_submissions_single_attempt", table_name="quiz_submissions")
    op.drop_index("ix_quiz_submissions_quiz_id", table_name="quiz_submissions")
    op.drop_index("ix_quiz_submissions_student_key", table_name="quiz_submissions")
    op.drop_index("ix_quiz_submissions_course_slug", table_name="quiz_submissions")
    op.drop_table("quiz_submissions")
