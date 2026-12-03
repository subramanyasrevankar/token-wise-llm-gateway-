"""create gateway_requests table

Revision ID: 20260608_0005
Revises: 20260607_0004
Create Date: 2026-06-08 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20260608_0005"
down_revision = "20260607_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gateway_requests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="success"),
        sa.Column("original_prompt", sa.Text(), nullable=False),
        sa.Column("optimized_prompt", sa.Text(), nullable=False),
        sa.Column("response", sa.Text(), nullable=True),
        sa.Column("original_input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("optimized_input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_saved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("savings_percentage", sa.Numeric(6, 2), nullable=False, server_default="0"),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("served_from_cache", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("optimization_applied", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("latency_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_gateway_requests_request_id", "gateway_requests", ["request_id"], unique=True)
    op.create_index("ix_gateway_requests_provider_model", "gateway_requests", ["provider", "model"], unique=False)
    op.create_index("ix_gateway_requests_created_at", "gateway_requests", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_gateway_requests_created_at", table_name="gateway_requests")
    op.drop_index("ix_gateway_requests_provider_model", table_name="gateway_requests")
    op.drop_index("ix_gateway_requests_request_id", table_name="gateway_requests")
    op.drop_table("gateway_requests")
