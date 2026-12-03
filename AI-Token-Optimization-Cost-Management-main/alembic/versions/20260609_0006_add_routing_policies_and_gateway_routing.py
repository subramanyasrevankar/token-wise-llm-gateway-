"""add routing_policies table and gateway routing fields

Revision ID: 20260609_0006
Revises: 20260608_0005
Create Date: 2026-06-09 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20260609_0006"
down_revision = "20260608_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "routing_policies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("task_category", sa.String(length=64), nullable=False, server_default="*"),
        sa.Column("strategy", sa.String(length=32), nullable=False, server_default="balanced"),
        sa.Column("preferred_models", sa.JSON(), nullable=False),
        sa.Column("fallback_models", sa.JSON(), nullable=False),
        sa.Column("max_cost_per_request", sa.Numeric(12, 6), nullable=True),
        sa.Column("max_latency_ms", sa.Float(), nullable=True),
        sa.Column("min_quality_tier", sa.String(length=32), nullable=False, server_default="economy"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_routing_policies_task_category", "routing_policies", ["task_category"], unique=False)

    op.add_column("gateway_requests", sa.Column("task_category", sa.String(length=64), nullable=True))
    op.add_column("gateway_requests", sa.Column("complexity_score", sa.Float(), nullable=True))
    op.add_column("gateway_requests", sa.Column("routing_strategy", sa.String(length=32), nullable=True))
    op.add_column("gateway_requests", sa.Column("routing_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("gateway_requests", "routing_reason")
    op.drop_column("gateway_requests", "routing_strategy")
    op.drop_column("gateway_requests", "complexity_score")
    op.drop_column("gateway_requests", "task_category")

    op.drop_index("ix_routing_policies_task_category", table_name="routing_policies")
    op.drop_table("routing_policies")
