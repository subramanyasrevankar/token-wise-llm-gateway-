"""add reliability and observability fields to gateway_requests

Revision ID: 20260612_0009
Revises: 20260611_0008
Create Date: 2026-06-12 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20260612_0009"
down_revision = "20260611_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("gateway_requests", sa.Column("user_id", sa.String(length=128), nullable=True))
    op.add_column("gateway_requests", sa.Column("project_id", sa.String(length=128), nullable=True))
    op.add_column(
        "gateway_requests",
        sa.Column("gateway_latency_ms", sa.Float(), nullable=False, server_default="0"),
    )
    op.add_column(
        "gateway_requests",
        sa.Column("provider_latency_ms", sa.Float(), nullable=False, server_default="0"),
    )
    op.add_column(
        "gateway_requests",
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "gateway_requests",
        sa.Column("fallback_used", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("gateway_requests", sa.Column("fallback_reason", sa.Text(), nullable=True))
    op.add_column(
        "gateway_requests",
        sa.Column("quality_degraded", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_index("ix_gateway_requests_user_id", "gateway_requests", ["user_id"], unique=False)
    op.create_index("ix_gateway_requests_project_id", "gateway_requests", ["project_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_gateway_requests_project_id", table_name="gateway_requests")
    op.drop_index("ix_gateway_requests_user_id", table_name="gateway_requests")
    op.drop_column("gateway_requests", "quality_degraded")
    op.drop_column("gateway_requests", "fallback_reason")
    op.drop_column("gateway_requests", "fallback_used")
    op.drop_column("gateway_requests", "retry_count")
    op.drop_column("gateway_requests", "provider_latency_ms")
    op.drop_column("gateway_requests", "gateway_latency_ms")
    op.drop_column("gateway_requests", "project_id")
    op.drop_column("gateway_requests", "user_id")
