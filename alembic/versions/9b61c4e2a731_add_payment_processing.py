"""Create payment and fee tables and add payment processing support.

Revision ID: 9b61c4e2a731
Revises: 73ec7029c678
"""
from alembic import op
import sqlalchemy as sa

revision = "9b61c4e2a731"
down_revision = "73ec7029c678"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("users", sa.Column("blocked_until", sa.DateTime(timezone=True), nullable=True))
    op.create_table("promotions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("biller_code", sa.String(50), nullable=False),
        sa.Column("start_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_promotions_biller_code", "promotions", ["biller_code"])
    op.create_table("payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_reference", sa.String(100), nullable=False, unique=True),
        sa.Column("idempotency_key", sa.String(100), nullable=False, unique=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("agent_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("biller_code", sa.String(50), nullable=False),
        sa.Column("service_category", sa.String(50), nullable=False),
        sa.Column("customer_data", sa.JSON(), nullable=False),
        sa.Column("bill_reference", sa.String(100), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("fee", sa.Numeric(18, 2), nullable=False),
        sa.Column("total_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("state", sa.String(30), nullable=False, server_default="Initiated"),
        sa.Column("hold_id", sa.Integer(), sa.ForeignKey("wallet_holds.id"), nullable=True),
        sa.Column("biller_transaction_id", sa.String(100), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("payment_channel", sa.String(20), nullable=False, server_default="WALLET"),
        sa.Column("fee_snapshot", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_payments_customer_id", "payments", ["customer_id"])
    op.create_index("ix_payments_customer_created", "payments", ["customer_id", "created_at"])
    op.create_table("payment_state_transitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payments.id"), nullable=False),
        sa.Column("from_state", sa.String(30), nullable=True),
        sa.Column("to_state", sa.String(30), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("transitioned_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_payment_state_transitions_payment_id", "payment_state_transitions", ["payment_id"])
    op.create_table("agent_commissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payments.id"), nullable=False),
        sa.Column("agent_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("ledger_reference", sa.String(100), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("payment_id", name="uq_agent_commission_payment"),
    )
    op.create_table("biller_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payments.id"), nullable=False),
        sa.Column("request_payload", sa.JSON(), nullable=True),
        sa.Column("response_payload", sa.JSON(), nullable=True),
        sa.Column("outcome", sa.String(30), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_biller_attempts_payment_id", "biller_attempts", ["payment_id"])

def downgrade():
    op.drop_index("ix_biller_attempts_payment_id", table_name="biller_attempts")
    op.drop_table("biller_attempts")
    op.drop_table("agent_commissions")
    op.drop_index("ix_payment_state_transitions_payment_id", table_name="payment_state_transitions")
    op.drop_table("payment_state_transitions")
    op.drop_index("ix_payments_customer_created", table_name="payments")
    op.drop_index("ix_payments_customer_id", table_name="payments")
    op.drop_table("payments")
    op.drop_index("ix_promotions_biller_code", table_name="promotions")
    op.drop_table("promotions")
    op.drop_column("users", "blocked_until")
