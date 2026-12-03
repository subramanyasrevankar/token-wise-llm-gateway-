"""create budgets and budget_events tables

Revision ID: 20260611_0008
Revises: 20260610_0007
Create Date: 2026-06-11 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20260611_0008"
down_revision = "20260610_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "budgets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False, server_default="tenant"),
        sa.Column("scope_id", sa.String(length=128), nullable=False, server_default="default"),
        sa.Column("period_type", sa.String(length=16), nullable=False, server_default="monthly"),
        sa.Column("limit_amount", sa.Numeric(12, 6), nullable=False),
        sa.Column("used_amount", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("reserved_amount", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("warning_threshold_pct", sa.Float(), nullable=False, server_default="80"),
        sa.Column("restriction_threshold_pct", sa.Float(), nullable=False, server_default="95"),
        sa.Column("hard_limit_pct", sa.Float(), nullable=False, server_default="100"),
        sa.Column("enforcement_mode", sa.String(length=32), nullable=False, server_default="hard"),
        sa.Column("restrict_expensive_models", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("restricted_tiers", sa.JSON(), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_budgets_scope", "budgets", ["scope_type", "scope_id"], unique=False)

    op.create_table(
        "budget_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("budget_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=True),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("estimated_cost", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("actual_cost", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("usage_percentage", sa.Float(), nullable=False, server_default="0"),
        sa.Column("detail", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["budget_id"], ["budgets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_budget_events_budget_id", "budget_events", ["budget_id"], unique=False)
    op.create_index("ix_budget_events_request_id", "budget_events", ["request_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_budget_events_request_id", table_name="budget_events")
    op.drop_index("ix_budget_events_budget_id", table_name="budget_events")
    op.drop_table("budget_events")
    op.drop_index("ix_budgets_scope", table_name="budgets")
    op.drop_table("budgets")
