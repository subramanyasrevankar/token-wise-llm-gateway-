"""add cache metadata and tenant_id to gateway_requests

Revision ID: 20260610_0007
Revises: 20260609_0006
Create Date: 2026-06-10 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20260610_0007"
down_revision = "20260609_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "gateway_requests",
        sa.Column("tenant_id", sa.String(length=64), nullable=False, server_default="default"),
    )
    op.add_column(
        "gateway_requests",
        sa.Column("cache_type", sa.String(length=16), nullable=False, server_default="none"),
    )
    op.add_column(
        "gateway_requests",
        sa.Column("cache_similarity_score", sa.Float(), nullable=True),
    )
    op.add_column(
        "gateway_requests",
        sa.Column("cache_latency_ms", sa.Float(), nullable=False, server_default="0"),
    )
    op.create_index("ix_gateway_requests_tenant_id", "gateway_requests", ["tenant_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_gateway_requests_tenant_id", table_name="gateway_requests")
    op.drop_column("gateway_requests", "cache_latency_ms")
    op.drop_column("gateway_requests", "cache_similarity_score")
    op.drop_column("gateway_requests", "cache_type")
    op.drop_column("gateway_requests", "tenant_id")
