"""Centralized account invitations, verification tracking, token revocation, and query indexes."""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "9e5f6a7b8c9d"
down_revision: Union[str, Sequence[str], None] = "9d4e5f6a7b9c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("email_verified", sa.Boolean(), server_default=sa.text("true"), nullable=False))
        batch_op.add_column(sa.Column("last_login_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("tokens_valid_after", sa.DateTime(), nullable=True))

    op.create_table(
        "account_invitations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("token_jti", sa.String(length=64), nullable=False),
        sa.Column("purpose", sa.String(length=32), server_default="INVITE", nullable=False),
        sa.Column("invited_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_account_invitations_id", "account_invitations", ["id"])
    op.create_index("ix_account_invitations_user_id", "account_invitations", ["user_id"])
    op.create_index("ix_account_invitations_email", "account_invitations", ["email"])
    op.create_index("ix_account_invitations_token_jti", "account_invitations", ["token_jti"], unique=True)

    op.create_index("ix_branches_org_district_city", "branches", ["organization_id", "district", "city"])
    op.create_index("ix_vehicles_org_branch_status", "vehicles", ["organization_id", "branch_id", "status"])
    op.create_index("ix_users_org_branch_role", "users", ["organization_id", "branch_id", "role"])


def downgrade() -> None:
    op.drop_index("ix_users_org_branch_role", table_name="users")
    op.drop_index("ix_vehicles_org_branch_status", table_name="vehicles")
    op.drop_index("ix_branches_org_district_city", table_name="branches")

    op.drop_index("ix_account_invitations_token_jti", table_name="account_invitations")
    op.drop_index("ix_account_invitations_email", table_name="account_invitations")
    op.drop_index("ix_account_invitations_user_id", table_name="account_invitations")
    op.drop_index("ix_account_invitations_id", table_name="account_invitations")
    op.drop_table("account_invitations")

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("tokens_valid_after")
        batch_op.drop_column("last_login_at")
        batch_op.drop_column("email_verified")
