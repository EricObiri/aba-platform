"""NHIS verification on riders; rider-app sign-in codes.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("riders", sa.Column("nhis_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("riders", sa.Column("nhis_verified_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_riders_nhis_verified_by", "riders", "staff_users", ["nhis_verified_by"], ["id"])
    op.create_table(
        "rider_login_codes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("code_hash", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_rider_login_codes_phone", "rider_login_codes", ["phone"])


def downgrade() -> None:
    op.drop_index("ix_rider_login_codes_phone", table_name="rider_login_codes")
    op.drop_table("rider_login_codes")
    op.drop_constraint("fk_riders_nhis_verified_by", "riders", type_="foreignkey")
    op.drop_column("riders", "nhis_verified_by")
    op.drop_column("riders", "nhis_verified_at")
