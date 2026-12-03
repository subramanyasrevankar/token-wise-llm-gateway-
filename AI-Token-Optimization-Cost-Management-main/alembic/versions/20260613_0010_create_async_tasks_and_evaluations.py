"""create async_tasks and gateway evaluation tables

Revision ID: 20260613_0010
Revises: 20260612_0009
Create Date: 2026-06-13 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20260613_0010"
down_revision = "20260612_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("async_tasks"):
        op.create_table(
            "async_tasks",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("task_id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=64), nullable=False, server_default="default"),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
            sa.Column("priority", sa.Integer(), nullable=False, server_default="5"),
            sa.Column("request_payload", sa.JSON(), nullable=False),
            sa.Column("result_payload", sa.JSON(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_retries", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("timeout_seconds", sa.Float(), nullable=False, server_default="120"),
            sa.Column("celery_task_id", sa.String(length=128), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_async_tasks_task_id", "async_tasks", ["task_id"], unique=True)
        op.create_index("ix_async_tasks_tenant_id", "async_tasks", ["tenant_id"], unique=False)
        op.create_index("ix_async_tasks_status", "async_tasks", ["status"], unique=False)

    if not inspector.has_table("gateway_evaluation_runs"):
        op.create_table(
            "gateway_evaluation_runs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("name", sa.String(length=128), nullable=False),
            sa.Column("task_category", sa.String(length=64), nullable=False, server_default="simple_qa"),
            sa.Column("judge_model", sa.String(length=128), nullable=True),
            sa.Column("quality_threshold", sa.Float(), nullable=False, server_default="0.7"),
            sa.Column("total_cases", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
            sa.Column("recommended_provider", sa.String(length=64), nullable=True),
            sa.Column("recommended_model", sa.String(length=128), nullable=True),
            sa.Column("recommendation_reason", sa.Text(), nullable=True),
            sa.Column("total_eval_cost", sa.Numeric(12, 6), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_gateway_evaluation_runs_run_id", "gateway_evaluation_runs", ["run_id"], unique=True)

    if not inspector.has_table("gateway_evaluation_results"):
        op.create_table(
            "gateway_evaluation_results",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("case_index", sa.Integer(), nullable=False),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column("model", sa.String(length=128), nullable=False),
            sa.Column("prompt", sa.Text(), nullable=False),
            sa.Column("expected_output", sa.Text(), nullable=True),
            sa.Column("actual_output", sa.Text(), nullable=False, server_default=""),
            sa.Column("quality_score", sa.Float(), nullable=False, server_default="0"),
            sa.Column("passed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("latency_ms", sa.Float(), nullable=False, server_default="0"),
            sa.Column("estimated_cost", sa.Numeric(12, 6), nullable=False, server_default="0"),
            sa.Column("scoring_method", sa.String(length=32), nullable=False, server_default="deterministic"),
            sa.Column("judge_feedback", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.ForeignKeyConstraint(["run_id"], ["gateway_evaluation_runs.run_id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_gateway_evaluation_results_run_id", "gateway_evaluation_results", ["run_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_gateway_evaluation_results_run_id", table_name="gateway_evaluation_results")
    op.drop_table("gateway_evaluation_results")
    op.drop_index("ix_gateway_evaluation_runs_run_id", table_name="gateway_evaluation_runs")
    op.drop_table("gateway_evaluation_runs")
    op.drop_index("ix_async_tasks_status", table_name="async_tasks")
    op.drop_index("ix_async_tasks_tenant_id", table_name="async_tasks")
    op.drop_index("ix_async_tasks_task_id", table_name="async_tasks")
    op.drop_table("async_tasks")
